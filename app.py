"""AI Recruitment Team 網頁介面：python main.py web（或 streamlit run app.py）"""
from __future__ import annotations

import uuid
from typing import Any

import streamlit as st

from recruitment.a2a_layer.client import fetch_cards
from recruitment.agents import SPECIALISTS
from recruitment.config import Settings
from recruitment.coordinator import JD, interviewees
from recruitment import drills, story
from recruitment.demo import SAMPLES, SimulatedReviewer, demo_of, sample_case
from recruitment.graph import RecruitmentSystem
from recruitment.oversight import AGE_BANDS, GENDERS, MIN_GROUP, QUICK, selection_rates, summarize
from recruitment.reviews import close_review, final_decisions, has_confirmed_concern, open_review
from recruitment.tools.store import (
    list_cases, list_demographics, list_notifications, list_reviews, read_all_audit, read_audit, set_demographics, verify_audit,
    write_audit,
)
from ui import components as ui
from ui import documents as docs
from ui import story as sv
from ui.gates import GATES, NEXT, comp_names, fill_examples, form_key, save_upload, scores_hidden, show_evaluation, show_jd, stage_of

st.set_page_config(page_title="AI Recruitment Team", page_icon=":material/groups:", layout="wide")
ui.use_style()


@st.cache_resource
def get_system() -> RecruitmentSystem:
    return RecruitmentSystem(Settings())


system = get_system()


@st.cache_data(ttl=15, show_spinner=False)
def agent_cards(url: str) -> dict[str, Any]:
    return fetch_cards(url)


def go(page: str, case_id: str | None = None) -> None:
    """頁面記在網址上，重新整理後仍停在原處。"""
    st.query_params.from_dict({"page": page, **({"case": case_id} if case_id else {})})
    st.rerun()


def case_name(c: dict[str, Any], state: dict[str, Any]) -> str:
    return (state.get("artifacts", {}).get(JD) or {}).get("title") or c["title"]


# ── 總覽 ──────────────────────────────────────────────────────────────
def page_home() -> None:
    cases = []
    for c in list_cases():
        state, gate = system.state(c["case_id"]), system.pending(c["case_id"])
        cases.append({**c, "state": state, "gate": gate, "name": case_name(c, state)})

    with st.container(key="fit-home"):  # fit-*：按鈕那一欄不會被擠到比文字還窄（見 APP_CSS）
        left, right = st.columns([3, 1], vertical_alignment="bottom")
    left.title("招募案總覽")
    if right.button("建立招募案", type="primary", icon=":material/add:", width="stretch", key="home-new"):
        go("new")

    if not cases:
        st.write("從一段徵才需求和幾份履歷開始。AI 負責整理證據，每個關鍵決定都由你確認。")
        ui.show(ui.flow())
        st.write("")
        with st.container(horizontal=True):
            demo_button()
            if st.button("跳到重點", icon=":material/bolt:", help="用理財專員的示範案件，由程式先走完前五步，停在合規疑慮的覆核"):
                fast_demo("advisor")
        return

    waiting = [c for c in cases if c["gate"]]
    closed = [c for c in cases if not c["gate"]]
    trouble = sum(c["gate"]["gate"] == "escalation" for c in waiting)
    people = sum(len(c["state"].get("resumes", {})) for c in cases)
    ui.show(
        f'<div class="figs"><div class="man"><b>{len(waiting)}</b>等你處理</div><div><b>{trouble}</b>其中需排除例外</div>'
        f"<div><b>{len(closed)}</b>已結束</div><div><b>{people}</b>候選人總數</div></div>"
    )
    names = {c["case_id"]: c["name"] for c in cases}
    if asks := [r for r in list_reviews() if not r["replied_at"] and r["case_id"] in names]:
        st.subheader("候選人意見待回覆")
    for r in asks:
        with st.container(border=True, key=f"fit-ask-{r['id']}"):
            info, button = st.columns([8, 2], vertical_alignment="center")
            with info:
                ui.show(f'<b>{ui.esc(names[r["case_id"]])}　{ui.esc(r["candidate_id"])}</b><div class="mute">{ui.when(r["created_at"])} 收到，{ui.esc(r["case_id"])}</div>')
            if button.button("前往回覆", key=f"ask-{r['id']}", width="stretch"):
                go("case", r["case_id"])
    if notes := [n for n in list_notifications() if n["case_id"] in names]:
        with st.expander(f"系統通知（最近 {len(notes)} 則）"):
            ui.show(ui.table(["時間", "案件", "內容"], [[ui.when(n["created_at"]), ui.esc(names[n["case_id"]]), ui.esc(n["message"])] for n in notes]))
    if waiting:
        st.subheader("等你處理")
    for c in waiting:
        heading = GATES[c["gate"]["gate"]].title
        case_row(c, f"{ui.tag(heading, 'man')} {ui.tag(c['gate']['role'])}", "繼續處理")
    if closed:
        st.subheader("已結束")
    for c in closed:
        done = final_decisions(c["state"])
        tags = [ui.tag(f"{p} {ui.DECISION[d['decision']]}", {"hire": "ok", "hold": "man"}.get(d["decision"], "")) for p, d in done.items()]
        note = "案件已終止" if c["state"].get("aborted") else "沒有候選人進入面試"
        case_row(c, " ".join(tags) or ui.tag(note), "查看結果")
    st.subheader("AI 和人怎麼分工")
    ui.show(ui.flow())


def case_row(c: dict[str, Any], tags: str, action: str) -> None:
    with st.container(border=True, key=f"fit-row-{c['case_id']}"):
        info, progress, button = st.columns([5, 3, 2], vertical_alignment="center")
        n = len(c["state"].get("resumes", {}))
        with info:
            ui.show(
                f'<b style="font-size:17px">{ui.esc(c["name"])}</b><div class="mute">{ui.when(c["created_at"])} 建立，{n} 位候選人，{ui.esc(c["case_id"])}</div>'
            )
        with progress:
            ui.show(f'<div class="tags">{tags}</div>{ui.mini_steps(stage_of(c["gate"]))}<div class="mute">已完成 {stage_of(c["gate"])} / {len(ui.STAGES)} 個階段</div>')
        if button.button(action, key=f"open-{c['case_id']}", width="stretch"):
            go("case" if c["gate"] else "summary", c["case_id"])  # 已結束的案件先看摘要


# ── 建立案件 ──────────────────────────────────────────────────────────
def start_case(case_id: str, request: str, resumes: dict[str, Any]) -> None:
    with st.spinner("Job Requirement Agent 正在分析需求…"):
        system.start(case_id, request, resumes)
    go("case", case_id)


def fast_demo(name: str) -> None:
    """示範捷徑：前面的步驟由程式模擬的審核者走完，停在最值得看的地方，再交還給真人。"""
    sample, reviewer = SAMPLES[name], SimulatedReviewer(sample=name)
    case_id = f"{sample.prefix}{uuid.uuid4().hex[:8]}"
    wait = "" if system.settings.llm_provider == "mock" else "使用真正的 AI 約需一分多鐘，請不要關閉頁面。"
    with st.spinner(f"正在準備示範案件：由程式先走完前五步，停在「檢查 AI 的評分」。{wait}"):
        gate = system.start(case_id, *sample_case(name))
        # 例外（例如 AI 額度用完）不能由程式代答：模擬審核者會讓候選人退出，看起來卻像流程正常走完
        while gate and gate["gate"] not in ("gate_evaluation", "escalation"):
            gate = system.resume(case_id, reviewer.respond(gate))
    go("case" if gate and gate["gate"] == "escalation" else "summary", case_id)


def demo_button() -> None:
    if st.button("查看示範資料", icon=":material/visibility:", help="先看內容，再決定要不要開始"):
        go("demo")


@st.cache_data(show_spinner=False)
def resume_pages(path: str) -> list[bytes]:
    """把 PDF 每一頁畫成圖片，看到的就是 HR 打開檔案的樣子。"""
    import pymupdf

    with pymupdf.open(path) as doc:
        return [page.get_pixmap(dpi=130).tobytes("png") for page in doc]


def page_demo() -> None:
    st.title("示範資料")
    name = st.radio("選一個職缺", list(SAMPLES), format_func=lambda n: SAMPLES[n].title, horizontal=True, key="sample")
    sample, (request, resumes) = SAMPLES[name], sample_case(name)
    with st.container(key="fit-demo"):
        left, right = st.columns([3, 1], vertical_alignment="center")
    left.write("這是一個虛構的招募案，人物和公司都不是真的。先看看內容，準備好再開始。")
    if right.button("用這份資料開始", type="primary", icon=":material/play_arrow:", width="stretch"):
        start_case(f"{sample.prefix}{uuid.uuid4().hex[:8]}", request, resumes)
    if right.button("跳到重點", icon=":material/bolt:", width="stretch", help="由程式先走完前五步（紀錄會標明是模擬），停在「檢查 AI 的評分」"):
        fast_demo(name)

    st.subheader("1. HR 寫的徵才需求")
    a, b = st.columns([3, 2], gap="large")
    with a:
        ui.show(f'<blockquote class="q" style="white-space:pre-line">{ui.esc(request.strip())}</blockquote>')
    with b:
        ui.show(
            f"<h4>裡面故意放了 {len(sample.planted)} 個問題</h4><ul>" + "".join(f"<li>{ui.esc(p)}</li>" for p in sample.planted) + "</ul>"
        )

    st.subheader("2. 三份履歷")
    for tab, (cid, r) in zip(st.tabs([f"{c} {sample.people[c][0]}" for c in resumes]), resumes.items()):
        with tab:
            a, b = st.columns([3, 2], gap="large")
            with a, st.container(border=True):
                if r["path"].endswith(".pdf"):
                    for page in resume_pages(r["path"]):
                        st.image(page, width="stretch")
                else:
                    with open(r["path"], encoding="utf-8") as f:
                        st.text(f.read())
            with b:
                ui.show(f"<h4>可以觀察什麼</h4><p>{sample.people[cid][1]}</p>")

    st.subheader("3. 三份面試逐字稿")
    st.write("到第 4 步時，會自動帶入你邀請的候選人的逐字稿，不用自己輸入。" + sample.interview_note)
    for cid, text in sample.transcripts().items():
        with st.expander(f"{cid} 的逐字稿"):
            st.text(text)


def page_new() -> None:
    st.title("建立招募案")
    left, right = st.columns([3, 2], gap="large")
    with left:
        if system.settings.llm_provider == "mock":
            st.warning("目前是離線模擬，只認得軟體工程與理財專員的常見條件。看不懂的條件會列出來，而且不計算適配度。其他職缺請接上真正的 AI。")
        with st.form("new"):
            request = st.text_area(
                "徵才需求", height=200,
                placeholder="例如：我們想找一位資深後端工程師，需要熟悉 Python 和 SQL，有 4 年以上經驗，會 Kubernetes 加分。",
                help="用平常的說法描述工作內容、必要技能、加分條件與年資",
            )
            files = st.file_uploader("履歷（PDF、TXT、MD，可多選）", ["pdf", "txt", "md"], accept_multiple_files=True)
            sent = st.form_submit_button("開始", type="primary")
        if sent:
            if not request.strip() or not files:
                st.error("請填寫徵才需求並上傳至少一份履歷。")
            else:
                case_id = f"case-{uuid.uuid4().hex[:8]}"
                resumes = {
                    f"C{i:02d}": {"path": save_upload(case_id, f"C{i:02d}", f), "filename": f.name}
                    for i, f in enumerate(files, 1)
                }
                start_case(case_id, request, resumes)
    with right:
        st.subheader("送出後會發生什麼")
        ui.show(
            "<ul><li>AI 把需求整理成職缺與評分標準，缺資訊時會先問你。</li>"
            "<li>年齡、性別等與職務無關的條件會被排除。</li>"
            "<li>履歷中的姓名、聯絡方式、學校等個資，會先遮蔽再交給 AI。</li>"
            "<li>流程會停在七個需要你決定的地方，隨時可以離開再回來。</li></ul>"
        )
        st.subheader("先試用看看")
        st.caption("用虛構的職缺與履歷走一遍完整流程。可以先看過內容再開始。")
        demo_button()


# ── 案件頁 ────────────────────────────────────────────────────────────
def delete_control(case_id: str) -> None:
    with st.popover("刪除", icon=":material/delete:", help="刪除這個案件"):
        st.warning("刪除後無法復原。")
        st.write(f"將刪除 {case_id} 的進度、履歷與逐字稿內容，以及上傳的檔案。去識別化的稽核日誌會保留。")
        sure = st.checkbox("我確定要刪除這個案件", key=f"del-{case_id}")
        if st.button("永久刪除", type="primary", disabled=not sure, key=f"del-{case_id}-go"):
            system.delete(case_id)
            write_audit(case_id, "HR", "case_deleted", "case", {})
            st.session_state.deleted = case_id
            go("home")


def candidate_status(state: dict[str, Any], cid: str) -> tuple[str, str]:
    art, done = state.get("artifacts", {}), final_decisions(state)
    if cid in state.get("withdrawn", {}):
        return "已退出", ""
    if cid in done:
        d = done[cid]["decision"]
        return ui.DECISION[d], {"hire": "ok", "hold": "man"}.get(d, "")
    if "selected" in state and cid not in state["selected"]:
        return "未邀請面試", ""
    for kind, label in (("evaluation", "已評估"), ("record", "已面試"), ("plan", "題目已備妥"), ("screening", "履歷已分析")):
        if f"{kind}:{cid}" in art:
            return label, "ai"
    return "等待分析", ""


def show_reviews(state: dict[str, Any]) -> None:
    """候選人提出意見後，必須由人回覆；可以維持或更改原決定。"""
    case_id, done = state["case_id"], final_decisions(state)
    st.write("候選人對結果有疑問時，在這裡登記並由人重新審查。系統不會自動回覆。")
    for r in list_reviews(case_id):
        k, cid = f"review-{r['id']}", r["candidate_id"]
        with st.container(border=True):
            state_tag = ui.tag("已回覆", "ok") if r["replied_at"] else ui.tag("待回覆", "man")
            ui.show(f'<div class="tags"><b>{ui.esc(cid)}</b>{state_tag}<span class="mute">{ui.when(r["created_at"])}</span></div><p style="margin-top:6px;white-space:pre-line">{ui.esc(r["request"])}</p>')
            if r["replied_at"]:
                result = f"改為{ui.DECISION[r['decision']]}" if r["decision"] else "維持原決定"
                ui.show(f'<p class="mute" style="margin-top:6px"><b>{result}</b>　{ui.esc(r["reply"])}</p>')
                continue
            decision, known = None, False
            if cid in done:
                now = done[cid]["decision"]
                options = ["keep", *(d for d in ui.DECISION if d != now)]
                pick = st.radio(
                    "重新審查的結果", options, horizontal=True, key=f"{k}-d",
                    format_func=lambda d, now=now: f"維持「{ui.DECISION[now]}」" if d == "keep" else f"改為{ui.DECISION[d]}",
                )
                decision = None if pick == "keep" else pick
                if decision == "hire" and has_confirmed_concern(state, cid):
                    known = st.checkbox(f"我知道 {cid} 有已確認的合規疑慮，仍決定錄用", key=f"{k}-ack")
            reply = st.text_area("回覆與理由（必填）", key=f"{k}-t", height=90)
            if st.button("送出回覆", type="primary", key=f"{k}-go"):
                try:
                    close_review(state, r["id"], reply, decision, known, st.session_state.get("who", ""))
                except ValueError as e:
                    st.error(str(e))
                else:
                    st.rerun()
    with st.form(f"review-new-{case_id}", clear_on_submit=True):
        st.markdown("**登記新的意見**")
        who = st.selectbox("候選人", sorted(state.get("resumes", {})))
        text = st.text_area("候選人的意見", height=90, help="請不要填寫姓名或聯絡方式", placeholder="例如：第三題我有補充說明，但紀錄中沒有看到，希望重新審查。")
        if st.form_submit_button("登記"):
            try:
                open_review(state, who, text, st.session_state.get("who", ""))
            except ValueError as e:
                st.error(str(e))
            else:
                st.rerun()


def show_side(state: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    st.subheader("候選人")
    ui.show(
        '<div class="people">'
        + "".join(f"<div><b>{c}</b>{ui.tag(*candidate_status(state, c))}</div>" for c in sorted(state.get("resumes", {})))
        + "</div>"
    )
    with st.expander("編號對應的履歷檔案"):
        st.caption("檔名可能含有姓名，建議做完決定再查看。")
        for c, r in sorted(state.get("resumes", {}).items()):
            st.text(f"{c}　{r.get('filename', '')}")
    st.subheader("最近動態")
    shown = [r for r in rows if ui.event_text(r)][-8:]
    ui.show(ui.timeline(shown[::-1]))
    st.caption("藍色是 AI、橘色是人、紅色是退回或例外")


def show_audit(rows: list[dict[str, Any]]) -> None:
    check = verify_audit()
    if check["ok"]:
        st.success(f"雜湊鏈驗證通過（全系統共 {check['count']} 筆）", icon=":material/verified:")
    else:
        st.error(f"第 {check['broken_at']} 筆紀錄遭到更動")
    count = lambda e: sum(r["event"] == e for r in rows)  # noqa: E731
    spent = sum(r["payload"].get("seconds", 0) for r in rows if r["event"] == "agent_run")
    ui.show(
        f'<div class="figs"><div><b>{count("agent_run")}</b>Agent 執行次數，共 {spent:.0f} 秒</div><div><b>{count("returned_for_rework")}</b>退回重做</div>'
        f'<div><b>{count("escalated_to_hr")}</b>轉交 HR</div><div class="man"><b>{count("human_decision")}</b>人工決策</div></div>'
    )
    ui.show(ui.timeline(rows))
    with st.expander("檢視單筆原始紀錄"):
        label = {r["seq"]: f"{r['seq']}　{r['actor']}　{r['event']}　{r['unit']}" for r in rows}
        if seq := st.selectbox("紀錄", list(label), index=None, format_func=label.get, placeholder="選擇一筆"):
            st.json(next(r["payload"] for r in rows if r["seq"] == seq))


def show_protocols(rows: list[dict[str, Any]]) -> None:
    results = [r["payload"].get("result", {}) for r in rows if r["event"] == "agent_run"]
    tasks = {r["a2a"]["task_id"] for r in results if "a2a" in r}
    tools = [t for r in results for t in r.get("tools", []) if t["via"] == "mcp"]
    ui.show(
        f'<div class="figs"><div><b>{len(tasks)}</b>A2A Task</div><div><b>{len(tools)}</b>Agent 呼叫 MCP 工具</div>'
        f"<div><b>{len({t['server'] for t in tools})}</b>用到的 MCP Server</div></div>"
    )
    st.caption("A2A 是 Coordinator 把任務交給其他 Agent；MCP 是 Agent 使用工具與資料。Coordinator 自己的工具呼叫不列在這裡。")
    if not tasks and not tools:
        st.info("這個案件沒有使用 MCP 或 A2A 的紀錄。用 `python main.py web` 啟動網頁後建立的案件才會有。")
    ui.show(ui.protocol_log(rows))
    if system.settings.agent_backend == "a2a" and (cards := agent_cards(system.settings.a2a_base_url)):
        with st.expander("查看 Agent Card"):
            name = st.selectbox("Agent", list(cards), format_func=lambda n: ui.AGENT[n], key="card")
            st.json(cards[name], expanded=2)


def show_demographics(state: dict[str, Any]) -> None:
    """案件結束後才登記，而且只進統計：做決定的人和 AI 都看不到。"""
    case_id = state["case_id"]
    st.write("候選人自願提供的性別與年齡層，只用來檢查各族群的通過率有沒有明顯落差，結果在「監督紀錄」頁。")
    st.caption("這些資料不會交給 AI，不會出現在評估畫面，也不寫入稽核日誌；刪除案件時一併刪除。候選人沒有提供就留白。")
    saved = {d["candidate_id"]: d for d in list_demographics(case_id)}
    pick = lambda x: x or "未提供"  # noqa: E731
    with st.form(f"demo-{case_id}"):
        answers = {}
        for cid in sorted(state.get("resumes", {})):
            name, a, b = st.columns([1, 2, 2], vertical_alignment="bottom")
            name.markdown(f"**{cid}**")
            old = saved.get(cid, {})
            answers[cid] = (
                a.selectbox("性別", ["", *GENDERS], ["", *GENDERS].index(old.get("gender", "")), format_func=pick, key=f"sex-{case_id}-{cid}"),
                b.selectbox("年齡層", ["", *AGE_BANDS], ["", *AGE_BANDS].index(old.get("age_band", "")), format_func=pick, key=f"age-{case_id}-{cid}"),
            )
        if st.form_submit_button("儲存"):
            for cid, (gender, age) in answers.items():
                set_demographics(case_id, cid, gender, age)
            st.success("已儲存")


def show_results(state: dict[str, Any], rows: list[dict[str, Any]], finished: bool) -> None:
    art = state.get("artifacts", {})
    jd = art.get(JD)

    def by(kind: str) -> dict[str, Any]:
        return {u.split(":")[1]: d for u, d in sorted(art.items()) if u.startswith(kind + ":")}

    def jd_tab() -> None:
        show_jd(jd)

    def screening_tab() -> None:
        reports = by("screening")
        ui.show(ui.skill_matrix(reports))
        for c, r in reports.items():
            with st.expander(f"{c} 的分析與履歷原句"):
                ui.show(ui.screening(r) + ui.skill_evidence(r))

    def plan_tab() -> None:
        names = comp_names(state)
        for tab, d in zip(st.tabs(list(by("plan"))), by("plan").values()):
            with tab:
                ui.show("".join(ui.question(q, names) for q in d["questions"]))

    def record_tab() -> None:
        for tab, d in zip(st.tabs(list(by("record"))), by("record").values()):
            with tab:
                ui.show(ui.chat(d, confirmed=f"record:{d['candidate_id']}" in state.get("approved", {})))

    def evaluation_tab() -> None:
        if scores_hidden(state):
            st.info("你正在獨立評分，鎖定之後才會顯示 AI 的評估。")
            return
        evs = by("evaluation")
        ui.show(ui.score_matrix(evs, jd))
        for c, ev in evs.items():
            with st.expander(f"{c} 的證據與評分"):
                show_evaluation(ev, jd, f"result-{c}", art.get(f"record:{c}"))

    def report_tab() -> None:
        done = final_decisions(state)
        ui.show(ui.ranking(art["final:case"], done))
        st.caption(art["final:case"]["disclaimer"])
        st.markdown("**職能評分比較**")
        ui.show(ui.score_matrix({r["candidate_id"]: art[f"evaluation:{r['candidate_id']}"] for r in art["final:case"]["ranking"]}, jd))
        if done:
            with st.container(horizontal=True):
                st.download_button(
                    "下載報告", docs.report(state["case_id"], state, done, system.settings.model_label),
                    f"{state['case_id']}-report.html", "text/html", icon=":material/download:", on_click="ignore",
                    help="以瀏覽器開啟後可列印或另存 PDF；候選人以編號呈現",
                )
                st.download_button(
                    "匯出表格（CSV）", docs.export_csv(state, done), f"{state['case_id']}-result.csv", "text/csv",
                    icon=":material/table:", on_click="ignore", help="供 Excel 或人資系統匯入；含履歷檔名，請留意個資",
                )
            st.markdown("**給候選人的說明**")
            st.caption("說明 AI 做了什麼、參考了他說過的哪些話、決定由誰做。不含分數、合規疑慮與其他人的資料。")
            with st.container(horizontal=True, vertical_alignment="bottom"):
                who = st.selectbox("候選人", list(done), key=f"explain-{state['case_id']}", label_visibility="collapsed")
                st.download_button(
                    f"下載 {who} 的說明", docs.candidate_summary(who, state, done[who]), f"{state['case_id']}-{who}-explanation.html", "text/html",
                    icon=":material/person:", on_click="ignore",
                )

    tabs = [
        ("職缺", jd, jd_tab), ("履歷分析", by("screening"), screening_tab), ("題庫", by("plan"), plan_tab),
        ("面試紀錄", by("record"), record_tab), ("評估", by("evaluation"), evaluation_tab),
        ("候選人意見", finished and not state.get("aborted"), lambda: show_reviews(state)),
        ("稽核用統計", finished and not state.get("aborted"), lambda: show_demographics(state)),
        ("協定紀錄", any(r["event"] == "agent_run" for r in rows), lambda: show_protocols(rows)),
        ("稽核日誌", rows, lambda: show_audit(rows)),
    ]
    if art.get("final:case", {}).get("ranking"):
        tabs.insert(0 if finished else 5, ("報告", True, report_tab))
    tabs = [t for t in tabs if t[1]]  # 只列出已有內容的項目
    for tab, (_, _, render) in zip(st.tabs([t[0] for t in tabs]), tabs):
        with tab:
            render()


def page_case(case_id: str) -> None:
    state, gate = system.state(case_id), system.pending(case_id)
    rows = read_audit(case_id)
    with st.container(key="fit-case"):
        left, right = st.columns([3, 2], vertical_alignment="bottom")
    left.title(state.get("artifacts", {}).get(JD, {}).get("title") or "招募案")
    with right, st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("案件摘要", icon=":material/summarize:", help="一頁看完：AI 做了什麼、擋下什麼、人決定了什麼"):
            go("summary", case_id)
        delete_control(case_id)
    created = next((c["created_at"] for c in list_cases() if c["case_id"] == case_id), rows[0]["ts"])
    st.caption(f"{ui.when(created)} 建立，{len(state.get('resumes', {}))} 位候選人，{case_id}")
    ui.show(ui.steps(stage_of(gate)))
    if note := st.session_state.pop("done_note", None):
        ui.show(ui.done_note(note))
        # 上一步是在頁面下方送出的，換到新的一步時回到最上面
        st.html('<script>document.querySelector("[data-testid=stMain]")?.scrollTo(0, 0)</script>', unsafe_allow_javascript=True)

    if gate is None:
        if state.get("aborted"):
            ui.show(ui.turn("已結束", "案件已終止", state["aborted"], "ok"))
        else:
            st.success("流程已完成，下方可以查看與下載報告" if interviewees(state) else "流程已結束：沒有候選人進入面試")
        if any(not r["replied_at"] for r in list_reviews(case_id)):
            st.warning("有候選人意見還沒回覆，請到「候選人意見」分頁處理。")
        show_data(state, rows, finished=True)
        return
    now, data = st.tabs(["現在要做的事", "所有資料與紀錄"])
    with now:
        show_task(case_id, gate, state, rows)
    with data:
        show_data(state, rows, finished=False)


def show_data(state: dict[str, Any], rows: list[dict[str, Any]], finished: bool) -> None:
    with st.container(key="casedata"):  # 視窗較窄時，側欄改排到下方（見 APP_CSS）
        main, side = st.columns([3, 1], gap="large")
    with main:
        show_results(state, rows, finished)
    with side:
        show_side(state, rows)


def show_task(case_id: str, gate: dict[str, Any], state: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    g = GATES[gate["gate"]]
    where = [f"第 {stage_of(gate) + 1} 步，共 {len(ui.STAGES)} 步", *([f"人工關卡 {g.number}"] if g.number else []), f"你的角色：{gate['role']}"]
    ui.show(ui.guide("｜".join(where), g.title, g.look, g.do, g.after))
    if (sample := demo_of(case_id)) and (tip := sample.tips.get(gate["gate"])):
        st.caption(f":material/lightbulb: 示範提示：{tip}")
    if system.settings.llm_provider == "mock" and gate["gate"] in ("gate_evaluation", "gate_final"):
        st.warning("這些分數來自離線規則，只看關鍵字、數字和回答長度，看不懂回答的意思；合規疑慮也只認得少數寫死的說法。請以你讀到的原句為準。")

    left, right = st.columns([5, 3], gap="large")
    with right:
        panel = st.container(border=True, key="decide")
    panel.markdown("#### 你的決定")
    who_key = f"who-{case_id}-{gate['gate']}"
    st.session_state.setdefault(who_key, st.session_state.get("who", ""))
    st.session_state["_fill"] = {}  # 這一步有哪些欄位可以快填，由下面的表單登記
    who = panel.text_input(
        "你的代號（必填）", key=who_key, max_chars=40, placeholder="例如：HR-01",
        help="會寫進稽核日誌，日後才查得到這個決定是誰做的。請用代號或員工編號，不要填身分證字號等個資。",
    ).strip()
    st.session_state.who = who
    if demo_of(case_id):
        panel.button(
            "填入示範內容", icon=":material/edit_note:", on_click=fill_examples, args=({who_key: "HR-01"},), key=f"fill-{who_key}",
            help="只有示範案件有這個按鈕：把代號和理由欄填上範例文字。要選哪個決定，仍由你自己判斷。",
        )
    for e in gate["errors"]:
        panel.error(e)

    def submit(response: dict[str, Any]) -> None:
        if not who:
            st.error("請先在上方填寫你的代號。")
            return
        response = {**response, "_reviewer": who}
        with st.spinner(NEXT.get(gate["gate"], "AI 正在處理") + "，可能需要一分鐘，請不要關閉頁面…"):
            following = system.resume(case_id, response)
        if not (following and following["errors"]):
            st.session_state.done_note = f"已送出「{g.title}」。{new_work(case_id, rows)}"
        if following is None:  # 流程走完，先看整個案件的摘要
            go("summary", case_id)
        st.rerun()

    g.form(gate["view"], form_key(case_id, gate["gate"], state), state, submit, left, panel)
    st.session_state["_fill_now"] = False


def new_work(case_id: str, before: list[dict[str, Any]]) -> str:
    """送出後 AI 完成了哪些工作。"""
    last = before[-1]["seq"] if before else 0
    done: dict[str, int] = {}
    for r in read_audit(case_id):
        if r["seq"] > last and r["event"] == "accepted":
            kind = r["unit"].split(":")[0]
            done[kind] = done.get(kind, 0) + 1
    return "AI 剛完成：" + "、".join(f"{ui.UNIT[k]} {n} 份" for k, n in done.items()) + "。" if done else ""


# ── 案件摘要 ──────────────────────────────────────────────────────────
def page_summary(case_id: str) -> None:
    state, gate, rows = system.state(case_id), system.pending(case_id), read_audit(case_id)
    jd = state.get("artifacts", {}).get(JD)
    with st.container(key="fit-summary"):
        left, right = st.columns([3, 2], vertical_alignment="bottom")
    left.title(f"{jd['title']}：案件摘要" if jd else "案件摘要")
    with right, st.container(horizontal=True, horizontal_alignment="right"):
        if gate and st.button(f"前往處理：{GATES[gate['gate']].title}", type="primary", icon=":material/arrow_forward:", key="sum-go"):
            go("case", case_id)
        if st.button("完整資料與報告" if gate is None else "完整流程", icon=":material/folder_open:", key="sum-all"):
            go("case", case_id)
    st.session_state.pop("done_note", None)
    if gate is None and not state.get("aborted") and not interviewees(state):
        st.warning("流程已結束，但沒有候選人完成評估。原因請看「完整資料與報告」裡的稽核日誌。")
    elif gate is None and not state.get("aborted"):
        st.success("流程已完成。下面是這個案件從頭到尾發生的事；報告下載在「完整資料與報告」。")
    else:
        st.caption(f"一頁看完這個案件：AI 做了什麼、擋下了什麼、人決定了什麼。全部取自案件資料與稽核日誌。{case_id}")
    s = story.build(state, rows, verify_audit()["ok"])
    ui.show(sv.relay(s["relay"]))
    if not jd:
        st.info("職缺還在整理中，核准後這裡才會有內容。")
        return
    ui.show(sv.request(s))
    if s["screening"]:
        ui.show(sv.resumes(s))
    if s["interviews"]:
        ui.show(sv.interviews(s))
    if s["compare"]:
        ui.show(sv.verdict(s, final_decisions(state)))
        if gate and gate["gate"] == "gate_evaluation" and s["compare"]["flagged"]:
            if st.button("前往覆核這些疑慮", type="primary", icon=":material/gavel:", key="sum-review"):
                go("case", case_id)
    ui.show(sv.defenses(s))
    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption("想看這些檢查在 AI 出錯時真的擋得下來：")
        if st.button("到控制測試現場演練", icon=":material/science:", key="sum-drill"):
            go("drills")


# ── 控制測試 ──────────────────────────────────────────────────────────
def page_drills() -> None:
    st.title("控制測試")
    st.write("故意讓 AI 出錯、送進有問題的資料，現場確認每一道檢查真的擋得下來。")
    st.caption(
        "演練固定使用離線規則加上錯誤注入：要測的是檢查機制，不是模型的能力，所以不花錢，也不受接了哪一家 AI 影響。"
        "每次演練都完整跑一遍示範案件，紀錄寫入稽核日誌，但不列入案件清單與監督統計。"
    )
    if st.button("開始演練", type="primary", icon=":material/play_arrow:"):
        with st.spinner("正在製造 7 種狀況，並完整跑 5 次招募流程…"):
            st.session_state.drills = drills.run_all(system.settings)
    if run := st.session_state.get("drills"):
        total = len(run["results"])
        chain = verify_audit()
        ui.show(
            f'<div class="figs"><div class="{"" if run["passed"] == total else "man"}"><b>{run["passed"]} / {total}</b>擋下的狀況</div>'
            f'<div><b>{run["seconds"]:g} 秒</b>演練耗時</div><div><b>{chain["count"]}</b>稽核紀錄筆數</div>'
            f'<div><b>{"完整" if chain["ok"] else "異常"}</b>稽核雜湊鏈</div></div>'
        )
        ui.show(sv.drills(run))
        st.caption("右欄的文字直接取自稽核日誌，不是預先寫好的說明。同一套演練也在自動化測試裡，每次改程式都會重跑。")


# ── 監督紀錄 ──────────────────────────────────────────────────────────
def demographic_outcomes() -> list[dict[str, Any]]:
    """把自願提供的統計資料和已結束案件的結果配在一起。"""
    out, states = [], {}
    for d in list_demographics():
        case = d["case_id"]
        if case not in states:
            states[case] = None if system.pending(case) else system.state(case)
        if state := states[case]:
            done = final_decisions(state).get(d["candidate_id"], {})
            out.append({**d, "invited": d["candidate_id"] in state.get("selected", []), "hired": done.get("decision") == "hire"})
    return out


def page_oversight() -> None:
    s, check = summarize(read_all_audit()), verify_audit()
    st.title("監督紀錄")
    st.write("這一頁檢查兩件事：人有沒有認真覆核 AI，以及系統擋下了哪些問題。")
    rate = f"{s['rate']:.0%}" if s["rate"] is not None else "尚無資料"
    ui.show(
        f'<div class="figs"><div class="man"><b>{s["decisions"]}</b>人工決定次數</div><div><b>{rate}</b>人工修正率</div>'
        f'<div><b>{sum(b["count"] for b in s["blocked"])}</b>系統擋下的問題</div><div><b>{"正常" if check["ok"] else "異常"}</b>稽核日誌</div></div>'
    )
    if s["simulated_cases"]:
        st.caption(f"另有 {s['simulated_cases']} 個示範案件含有程式模擬的決定，那些決定不列入人工決定與修正率。")
    if not check["ok"]:
        st.error(f"第 {check['broken_at']} 筆紀錄遭到更動")

    st.subheader("人怎麼處理 AI 的產出")
    ui.show(ui.table(["AI 的產出", "覆核份數", "直接採用", "修改後採用", "退回重做", "修正率"], [
        [ui.esc(x["label"]), str(x["total"]), str(x["used"]), str(x["changed"]), str(x["redo"]), ui.bar(round(x["rate"] * 100)) if x["total"] else '<span class="mute">尚無資料</span>']
        for x in s["kinds"]
    ]))
    if s["total"] < 20:
        st.caption(f"目前只有 {s['total']} 份，數量太少，還不能用來下結論。")
    st.caption("修正率以百分比表示。接近 0 不一定是好事：可能是 AI 做得好，也可能是沒有仔細看就同意。")

    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("先自己評分，再看 AI")
        b = s["blind"]
        if b["n"]:
            ui.show(ui.table(["你和 AI 的差距", "項目數"], [["相同", str(b["same"])], ["差 1 分", str(b["near"])], ["差 2 分以上", str(b["far"])]]))
            st.caption(f"共 {b['n']} 項，平均差 {b['mean']:.1f} 分。這反映的是看法差異，不代表誰對誰錯。")
        else:
            st.write("還沒有資料。在「檢查 AI 的評分」先填好自己的評分並鎖定，就會開始記錄。")
        st.subheader("合規疑慮的處理結果")
        ui.show(ui.table(["結果", "件數"], [[label, str(s["concerns"][key])] for key, label in ui.CONCERN.items()]))
    with right:
        st.subheader("系統擋下了什麼")
        ui.show(ui.table(["情況", "次數"], [[b["label"], str(b["count"])] for b in s["blocked"]]))
        st.subheader("候選人意見")
        r = s["reviews"]
        ui.show(ui.table(["項目", "件數"], [["收到", str(r["opened"])], ["已回覆", str(r["closed"])], ["回覆後更改決定", str(r["changed"])]]))
    st.subheader("處理時間")
    secs = lambda x: "尚無資料" if x is None else f"{x:.1f} 秒" if x < 10 else f"{x:.0f} 秒" if x < 120 else f"{x / 60:.1f} 分鐘"  # noqa: E731
    t, a = s["review_time"], s["ai_seconds"]
    ui.show(ui.table(["項目", "數值"], [
        [f"AI 處理一個案件（{a['cases']} 個案件的平均）", secs(a["mean"])],
        [f"人送出一次決定（{t['n']} 次的中位數）", secs(t["median"])],
        [f"不到 {QUICK} 秒就送出的決定", str(t["quick"])],
    ]))
    st.caption("人的時間從上一步完成算到送出，包含離開座位的時間。要知道省下多少工時，需另外計時人工處理同一批履歷再比較。")

    st.subheader("各族群的通過率")
    groups = selection_rates(demographic_outcomes())
    if not groups:
        st.write("還沒有資料。案件結束後，可在案件的「稽核用統計」分頁登記候選人自願提供的性別與年齡層。")
    pct = lambda x: f"{x:.0%}"  # noqa: E731


    def ratio(x: float | None, small: bool) -> str:
        if x is None:
            return '<span class="mute">不適用</span>'
        return ui.tag(f"{x:.2f}", "man") if x < 0.8 and not small else f"{x:.2f}"  # 人數太少時不標示，避免把巧合當成警訊

    for g in groups:
        st.markdown(f"**{g['label']}**")
        ui.show(ui.table(["族群", "人數", "邀請面試", "比值", "錄用", "比值"], [
            [ui.esc(r["group"]), str(r["n"]), pct(r["invited"]), ratio(r["invited_ratio"], g["small"]), pct(r["hired"]), ratio(r["hired_ratio"], g["small"])]
            for r in g["rows"]
        ]))
        if g["small"]:
            st.caption(f"有族群不到 {MIN_GROUP} 人，差異可能只是巧合，還不能用來下結論。")
    if groups:
        st.caption("比值是和通過率最高的族群相比；低於 0.80 時值得回頭檢查，但不代表一定有歧視。只統計已結束、且候選人自願提供資料的案件。")
    st.caption("除了族群通過率，其餘統計來自稽核日誌，已刪除的案件仍會計入。")


# ── 導覽 ──────────────────────────────────────────────────────────────
page, case_id = st.query_params.get("page", "home"), st.query_params.get("case")
if page in ("case", "summary") and not (case_id and system.state(case_id)):
    st.warning("找不到這個案件，可能已被刪除。")
    page, case_id = "home", None

with st.sidebar:
    st.markdown("### AI Recruitment Team")
    st.caption("AI 整理證據，人做決定")
    if st.button("招募案總覽", icon=":material/dashboard:", width="stretch", type="secondary" if page == "home" else "tertiary"):
        go("home")
    if st.button("建立招募案", icon=":material/add:", width="stretch", type="secondary" if page in ("new", "demo") else "tertiary"):
        go("new")
    if st.button("監督紀錄", icon=":material/fact_check:", width="stretch", type="secondary" if page == "oversight" else "tertiary"):
        go("oversight")
    if st.button("控制測試", icon=":material/science:", width="stretch", type="secondary" if page == "drills" else "tertiary"):
        go("drills")
    recent = list_cases()[:8]
    if recent:
        st.markdown("**最近的案件**")
    for c in recent:
        current = page in ("case", "summary") and c["case_id"] == case_id
        step = system.pending(c["case_id"])
        if st.button(
            f"{case_name(c, system.state(c['case_id']))}　{ui.when(c['created_at'])}　{c['case_id'][-4:]}", key=f"nav-{c['case_id']}",
            icon=":material/pending_actions:" if step else ":material/check_circle:",
            help=f"{GATES[step['gate']].title if step else '已結束'}（{c['case_id']}）",
            width="stretch", type="secondary" if current else "tertiary",
        ):
            go("case", c["case_id"])
    st.divider()
    s = system.settings
    online = len(agent_cards(s.a2a_base_url)) if s.agent_backend == "a2a" else 0
    if s.agent_backend == "a2a" and online < len(SPECIALISTS):
        st.error("有 Agent 沒有連線，請重新執行 main.py web。")
    if s.llm_provider == "mock":
        st.caption("目前是離線模擬，不是真正的 AI")
    with st.expander("系統狀態"):
        st.caption(f"模型　{s.model_label}")
        st.caption("工具　" + ("MCP（4 個 Server）" if s.tool_backend == "mcp" else "程式直接呼叫，未使用 MCP"))
        st.caption(f"Agent　A2A（{online} / {len(SPECIALISTS)} 已連線）" if s.agent_backend == "a2a" else "Agent　同一程式內執行，未使用 A2A")

if deleted := st.session_state.pop("deleted", None):
    st.success(f"已刪除案件 {deleted}")
if page == "new":
    page_new()
elif page == "demo":
    page_demo()
elif page == "oversight":
    page_oversight()
elif page == "drills":
    page_drills()
elif page == "summary":
    page_summary(case_id)
elif page == "case":
    page_case(case_id)
else:
    page_home()
