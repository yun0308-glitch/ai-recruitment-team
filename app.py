"""AI Recruitment Team 網頁介面：python main.py web（或 streamlit run app.py）"""
from __future__ import annotations

import os
import time
import uuid
from dataclasses import replace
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
from ui import theme
from ui.gates import GATES, NEXT, comp_names, fill_examples, form_key, save_upload, scores_hidden, show_evaluation, show_jd, stage_of

st.set_page_config(page_title="AI Recruitment Team", page_icon=":material/groups:", layout="wide")
ui.use_style()


@st.cache_resource
def get_system() -> RecruitmentSystem:
    return RecruitmentSystem(Settings())


@st.cache_resource
def get_demo_system() -> RecruitmentSystem:
    """示範模式：同一份案件資料，改用離線規則代替真的 AI，現場網路或額度出問題時切換過來。"""
    return RecruitmentSystem(replace(Settings(), llm_provider="mock", llm_model="", tool_backend="local", agent_backend="local"))


DEMO_FLAG = Settings().var_dir / "demo_mode"  # 存成檔案：重新整理、換電腦或重開程式都維持示範模式
DEMO_ONLY = os.getenv("DEMO_ONLY") == "1"  # 雲端示範站：固定示範模式、不連 AI，也不顯示開關
REAL_AI = not DEMO_ONLY and get_system().settings.llm_provider != "mock"
DEMO = DEMO_ONLY or (REAL_AI and DEMO_FLAG.exists())
system = get_demo_system() if DEMO else get_system()


@st.cache_resource
def seed_demo_cases() -> None:
    """雲端示範站（DEMO_ONLY=1）每次重開資料都會清空：還沒有任何案件時，自動準備兩個停在「檢查 AI 的評分」的示範案件。本機不會動作。"""
    if not DEMO_ONLY or list_cases():
        return
    for name in ("engineer", "advisor"):
        sample, reviewer = SAMPLES[name], SimulatedReviewer(sample=name)
        case_id = f"{sample.prefix}{uuid.uuid4().hex[:8]}"
        gate = system.start(case_id, *sample_case(name))
        while gate and gate["gate"] not in ("gate_evaluation", "escalation"):
            gate = system.resume(case_id, reviewer.respond(gate))


seed_demo_cases()


def replay(case_id: str, after: int, title: str = "AI Agent 處理中…") -> None:
    """示範模式下離線規則一瞬間就算完：照稽核日誌逐一播放各 Agent 的工作，畫面跟使用真的 AI 時一樣看得到進度。"""
    if not DEMO:
        return
    steps = [(r, t) for r in read_audit(case_id) if r["seq"] > after and r["event"] != "human_decision" and (t := ui.event_text(r))]
    if not steps:
        return
    pause = min(0.9, 8 / len(steps))
    with st.container(key="agent-run"), st.status(title, expanded=True) as box:
        for r, (_, text) in steps:
            box.update(label=f"{text.split('（')[0]}…", expanded=True)
            time.sleep(pause)
            st.write(f":material/check_circle: {text}")
        box.update(label="AI 處理完成", state="complete")
    time.sleep(0.5)


def last_seq(case_id: str) -> int:
    rows = read_audit(case_id)
    return rows[-1]["seq"] if rows else 0


@st.cache_data(ttl=15, show_spinner=False)
def agent_cards(url: str) -> dict[str, Any]:
    return fetch_cards(url)


def nav(page: str, case_id: str | None = None) -> None:
    """頁面記在網址上，重新整理後仍停在原處。當按鈕的 on_click 用：點一下只重跑一次，雲端示範站反應較快。"""
    st.query_params.from_dict({"page": page, **({"case": case_id} if case_id else {})})


def go(page: str, case_id: str | None = None) -> None:
    nav(page, case_id)
    st.rerun()


def busy(case_id: str) -> bool:
    """AI 正在處理：還沒停在任何關卡，流程也還沒走到終點。

    這段時間 pending() 會是 None，不能當成「已結束」。程式中途當掉時也會一直是 True，畫面會請使用者重新整理或回報。
    """
    snap = system.graph.get_state(system._config(case_id))
    return not snap.interrupts and bool(snap.next)


def busy_stage(state: dict[str, Any]) -> int:
    """處理中的案件在第幾步：最後一個人工決定的下一步（補充職缺資訊仍在第 1 步）。"""
    last = next((d["gate"] for d in reversed(state.get("decisions", [])) if d["gate"] in GATES), None)
    if last is None or last == "clarify_jd" or GATES[last].stage is None:
        return 0
    return min(GATES[last].stage + 1, len(ui.STAGES) - 1)


def busy_notice(state: dict[str, Any]) -> None:
    step = busy_stage(state)
    st.info(
        f"AI 正在處理第 {step + 1} 步「{ui.STAGES[step][0]}」，完成後會停在下一個需要你決定的地方。"
        "使用真正的 AI 通常要一到兩分鐘；如果超過五分鐘都沒有變化，可能是中途出錯，請重新啟動網頁。",
        icon=":material/hourglass_top:",
    )
    if st.button("重新整理", icon=":material/refresh:", key="busy-refresh"):
        st.rerun()


def case_name(c: dict[str, Any], state: dict[str, Any]) -> str:
    return (state.get("artifacts", {}).get(JD) or {}).get("title") or c["title"]


# ── 總覽 ──────────────────────────────────────────────────────────────
def page_home() -> None:
    cases = []
    for c in list_cases():
        state, gate = system.state(c["case_id"]), system.pending(c["case_id"])
        cases.append({**c, "state": state, "gate": gate, "name": case_name(c, state), "busy": gate is None and busy(c["case_id"])})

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
            if st.button("跳到重點", icon=":material/bolt:"):
                fast_demo("advisor")
        return

    waiting = [c for c in cases if c["gate"]]
    running = [c for c in cases if c["busy"]]
    closed = [c for c in cases if not c["gate"] and not c["busy"]]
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
            button.button("前往回覆", key=f"ask-{r['id']}", width="stretch", on_click=nav, args=("case", r["case_id"]))
    if notes := [n for n in list_notifications() if n["case_id"] in names]:
        with st.expander(f"系統通知（最近 {len(notes)} 則）"):
            ui.show(ui.table(["時間", "案件", "內容"], [[ui.when(n["created_at"]), ui.esc(names[n["case_id"]]), ui.esc(n["message"])] for n in notes]))
    if waiting:
        st.subheader("等你處理")
    for c in waiting:
        heading = GATES[c["gate"]["gate"]].title
        case_row(c, f"{ui.tag(heading, 'man')} {ui.tag(c['gate']['role'])}", "繼續處理")
    if running:
        st.subheader("AI 處理中")
    for c in running:
        case_row(c, ui.tag("AI 處理中", "ai"), "查看進度")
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
        info, progress, button, remove = st.columns([5, 3, 1.7, 1.1], vertical_alignment="center")
        n = len(c["state"].get("resumes", {}))
        with info:
            ui.show(
                f'<b style="font-size:17px">{ui.esc(c["name"])}</b><div class="mute">{ui.when(c["created_at"])} 建立，{n} 位候選人，{ui.esc(c["case_id"])}</div>'
            )
        with progress:
            done = busy_stage(c["state"]) if c.get("busy") else stage_of(c["gate"])
            ui.show(f'<div class="tags">{tags}</div>{ui.mini_steps(done)}<div class="mute">已完成 {done} / {len(ui.STAGES)} 個階段</div>')
        # 已結束的案件先看摘要
        button.button(action, key=f"open-{c['case_id']}", width="stretch", on_click=nav, args=("case" if c["gate"] or c.get("busy") else "summary", c["case_id"]))
        with remove:
            if c.get("busy"):  # AI 還在處理時刪除，背景的流程會寫到已刪除的案件
                st.button("刪除", icon=":material/delete:", disabled=True, key=f"del-busy-{c['case_id']}", help="AI 處理完才能刪除")
            else:
                delete_control(c["case_id"], where="home", name=c["name"])


# ── 建立案件 ──────────────────────────────────────────────────────────
def start_case(case_id: str, request: str, resumes: dict[str, Any]) -> None:
    with st.spinner("Job Requirement Agent 正在分析需求…"):
        system.start(case_id, request, resumes)
    replay(case_id, 0)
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
    replay(case_id, 0, "AI Agent 正在走完前五步…")
    go("case" if gate and gate["gate"] == "escalation" else "summary", case_id)


def demo_button() -> None:
    if st.button("查看示範資料", icon=":material/visibility:"):
        go("demo")


@st.cache_data(show_spinner=False)
def resume_pages(path: str) -> list[bytes]:
    """把 PDF 每一頁畫成圖片，看到的就是 HR 打開檔案的樣子。"""
    import pymupdf

    with pymupdf.open(path) as doc:
        return [page.get_pixmap(dpi=130).tobytes("png") for page in doc]


def page_demo() -> None:
    st.title("示範資料")
    with st.container(key="dmpage-head"):
        left, right = st.columns([3, 1], vertical_alignment="center")
        with left:
            name = st.radio("選一個職缺", list(SAMPLES), format_func=lambda n: SAMPLES[n].title, horizontal=True, key="sample")
            st.caption("這是一個虛構的招募案，人物和公司都不是真的。先看看內容，準備好再開始。")
        sample, (request, resumes) = SAMPLES[name], sample_case(name)
        with right:
            if st.button("用這份資料開始", type="primary", icon=":material/play_arrow:", width="stretch"):
                start_case(f"{sample.prefix}{uuid.uuid4().hex[:8]}", request, resumes)
            if st.button("跳到重點", icon=":material/bolt:", width="stretch"):
                fast_demo(name)

    with st.container(key="dmpage-sec1"):
        ui.show('<h4 class="sec"><i>1</i>HR 寫的徵才需求</h4>')
        a, b = st.columns([3, 2], gap="medium")
        lines = "".join(f"<p>{ui.esc(x)}</p>" for x in request.strip().splitlines() if x.strip())
        a.html(f'<div class="ui"><div class="req">{lines}</div></div>')
        b.html(
            f'<div class="ui"><div class="tip"><b>裡面故意放了 {len(sample.planted)} 個問題</b><ul>'
            + "".join(f"<li>{ui.esc(p)}</li>" for p in sample.planted) + "</ul></div></div>"
        )

    with st.container(key="dmpage-sec2"):
        ui.show('<h4 class="sec"><i>2</i>三份履歷</h4>')
        for tab, (cid, r) in zip(st.tabs([f"{c} {sample.people[c][0]}" for c in resumes]), resumes.items()):
            with tab:
                a, b = st.columns([3, 2], gap="medium")
                with a, st.container(border=True):
                    if r["path"].endswith(".pdf"):
                        for page in resume_pages(r["path"]):
                            st.image(page, width="stretch")
                    else:
                        with open(r["path"], encoding="utf-8") as f:
                            st.text(f.read())
                b.html(f'<div class="ui"><div class="tip"><b>可以觀察什麼</b><p>{sample.people[cid][1]}</p></div></div>')

    with st.container(key="dmpage-sec3"):
        ui.show('<h4 class="sec"><i>3</i>三份面試逐字稿</h4>')
        st.caption("到第 4 步時，會自動帶入你邀請的候選人的逐字稿，不用自己輸入。" + sample.interview_note)
        for cid, text in sample.transcripts().items():
            with st.expander(f"{cid} 的逐字稿"):
                st.text(text)


def page_new() -> None:
    st.title("建立招募案")
    left, right = st.columns([3, 2], gap="large")
    with left:
        if system.settings.llm_provider == "mock" and not DEMO:
            st.warning("目前是離線模擬，只認得軟體工程與理財專員的常見條件。看不懂的條件會列出來，而且不計算適配度。其他職缺請接上真正的 AI。")
        with st.form("new"):
            request = st.text_area(
                "徵才需求", height=200,
                placeholder="例如：我們想找一位資深後端工程師，需要熟悉 Python 和 SQL，有 4 年以上經驗，會 Kubernetes 加分。",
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
    with right, st.container(key="side-card"):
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
@st.dialog("刪除案件")
def confirm_delete(targets: dict[str, str], key: str) -> None:
    """跳出確認視窗：列出要刪的案件，勾選確認後才能永久刪除。targets 是 {案件編號: 顯示名稱}。"""
    one = len(targets) == 1
    what = "這個案件" if one else f"這 {len(targets)} 個案件"
    ui.show(
        f'<p class="dnote">{what}的進度、履歷、逐字稿和上傳的檔案都會一併刪除，<b>刪除後無法復原</b>。去識別化的稽核日誌會保留。</p>'
        + '<div class="dcase">'
        + "".join(f"<div><b>{ui.esc(name)}</b><span>{ui.esc(cid)}</span></div>" for cid, name in targets.items())
        + "</div>"
    )
    sure = st.checkbox("我確定要刪除這個案件" if one else f"我確定要永久刪除這 {len(targets)} 個案件", key=key)
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("取消", key=f"{key}-cancel"):
            st.rerun()
        if st.button("永久刪除", type="primary", disabled=not sure, icon=":material/delete:", key=f"{key}-go"):
            delete_cases(list(targets))
            go("home")


def delete_control(case_id: str, where: str = "case", name: str = "") -> None:
    k = f"del-{case_id}" if where == "case" else f"del-{where}-{case_id}"
    if st.button("刪除", icon=":material/delete:", key=f"{k}-open", width="stretch" if where != "case" else "content"):
        confirm_delete({case_id: name or case_id}, k)


def delete_cases(case_ids: list[str]) -> None:
    for case_id in case_ids:
        system.delete(case_id)
        write_audit(case_id, "HR", "case_deleted", "case", {})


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
    with st.container(key="side-people"):
        ui.show('<h4 class="side-h">候選人</h4>')
        ui.show(
            '<div class="people">'
            + "".join(f"<div><b>{c}</b>{ui.tag(*candidate_status(state, c))}</div>" for c in sorted(state.get("resumes", {})))
            + "</div>"
        )
        with st.expander("編號對應的履歷檔案"):
            st.caption("檔名可能含有姓名，建議做完決定再查看。")
            for c, r in sorted(state.get("resumes", {}).items()):
                st.text(f"{c}　{r.get('filename', '')}")
    with st.container(key="side-log"):
        shown = [r for r in rows if ui.event_text(r)][-8:]
        ui.show(
            '<h4 class="side-h">最近動態</h4>' + ui.timeline(shown[::-1])
            + '<div class="legend"><span><i></i>AI</span><span class="man"><i></i>人</span><span class="bad"><i></i>退回或例外</span></div>'
        )


def show_audit(rows: list[dict[str, Any]]) -> None:
    check = verify_audit()
    count = lambda e: sum(r["event"] == e for r in rows)  # noqa: E731
    spent = sum(r["payload"].get("seconds", 0) for r in rows if r["event"] == "agent_run")
    seal = (f'<span class="tag ok">✓ 雜湊鏈驗證通過・全系統 {check["count"]} 筆</span>' if check["ok"]
            else f'<span class="tag bad">! 第 {check["broken_at"]} 筆紀錄遭到更動</span>')
    ui.show(
        f'<div class="audit-head">{seal}</div><div class="kpis">'
        f'<div><b>{count("agent_run")}</b><span>Agent 執行・共 {spent:.0f} 秒</span></div>'
        f'<div><b>{count("returned_for_rework")}</b><span>退回重做</span></div>'
        f'<div><b>{count("escalated_to_hr")}</b><span>轉交 HR</span></div>'
        f'<div class="man"><b>{count("human_decision")}</b><span>人工決策</span></div></div>'
    )
    with st.container(border=True, key="audit-log"):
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


def stage_view(stage: int, state: dict[str, Any], key: str) -> None:
    """某個階段 AI 產出的內容；「所有資料與紀錄」與步驟回顧共用。key 用來區分同一頁上的兩份（圖表需要不同的 key）。"""
    art = state.get("artifacts", {})
    jd = art.get(JD)
    by = lambda kind: {u.split(":")[1]: d for u, d in sorted(art.items()) if u.startswith(kind + ":")}  # noqa: E731
    if stage == 0:
        show_jd(jd)
    elif stage == 1:
        reports = by("screening")
        ui.show(ui.skill_matrix(reports))
        for c, r in reports.items():
            with st.expander(f"{c} 的分析與履歷原句"):
                ui.show(ui.screening(r) + ui.skill_evidence(r))
    elif stage == 2:
        names = comp_names(state)
        for tab, d in zip(st.tabs(list(by("plan"))), by("plan").values()):
            with tab:
                ui.show("".join(ui.question(q, names) for q in d["questions"]))
    elif stage == 3:
        ui.show('<p class="ov-empty">這一步由真人面試，AI 不參與。面試後提供的逐字稿，在下一步「面試紀錄」由 AI 整理。</p>')
    elif stage == 4:
        for tab, d in zip(st.tabs(list(by("record"))), by("record").values()):
            with tab:
                ui.show(ui.chat(d, confirmed=f"record:{d['candidate_id']}" in state.get("approved", {})))
    elif stage == 5:
        evs = by("evaluation")
        ui.show(ui.score_matrix(evs, jd))
        for c, ev in evs.items():
            with st.expander(f"{c} 的證據與評分"):
                show_evaluation(ev, jd, f"{key}-{c}", art.get(f"record:{c}"))
    elif stage == 6 and art.get("final:case"):
        ui.show(ui.result_cards(art["final:case"], final_decisions(state)))
        st.caption(art["final:case"]["disclaimer"])


ACTION = {
    "approve": "核准", "edit": "修改後核准", "reject": "退回重做", "adjust": "調整分數", "confirm": "內容正確", "correct": "更正內容",
    "unusable": "不採用", "continue": "照目前內容繼續", "add": "補問", "retry": "再試一次", "withdraw": "退出流程", "accept": "採用草稿",
}


def decision_lines(gate: str, resp: dict[str, Any]) -> list[tuple[str, str, str]]:
    """把一次人工決定整理成（對象、選擇、理由）的列表。"""
    resp = {k: v for k, v in resp.items() if not k.startswith("_")}
    if gate == "clarify_jd":
        return [("回答", "；".join(resp.get("answers", [])), "")]
    if gate == "gate_jd":
        return [("職缺", ACTION.get(resp.get("action"), resp.get("action") or ""), resp.get("reason", ""))]
    out = []
    for who, r in resp.items():
        if not isinstance(r, dict):
            continue
        if gate == "gate_screening":
            out.append((who, "邀請面試" if r.get("interview") else "不邀請", r.get("reason", "")))
        elif gate == "interview":
            out.append((who, "未參加或退出" if r.get("withdraw") else "已面試，同意錄音與整理" if r.get("consent") else "已面試", r.get("reason", "")))
        elif gate == "gate_record":
            acts = [ACTION.get(v.get("action"), "") for k, v in r.items() if k.startswith("T") and isinstance(v, dict)]
            cov = r.get("coverage", {}).get("action")
            picks = [f"{len(acts)} 段疑點：" + "、".join(sorted(set(a for a in acts if a)))] if acts else []
            picks += [f"沒問到的職能：{ACTION.get(cov, cov)}"] if cov else []
            out.append((who, "；".join(picks) or "已確認", ""))
        elif gate == "gate_evaluation":
            cs = [ui.CONCERN.get(c.get("status"), "") for c in r.get("concerns", [])]
            tally = "、".join(f"{c} {cs.count(c)} 項" for c in dict.fromkeys(cs))
            pick = ACTION.get(r.get("action"), r.get("action") or "") + (f"；合規疑慮：{tally}" if cs else "")
            out.append((who, pick, r.get("reason", "")))
        elif gate == "gate_final":
            out.append((who, ui.DECISION.get(r.get("decision"), r.get("decision") or ""), r.get("reason", "")))
        else:
            out.append((who, ACTION.get(r.get("action"), r.get("action") or ""), r.get("reason", "")))
    return out


@st.dialog("回顧這一步", width="large")
def review_step(stage: int, state: dict[str, Any]) -> None:
    name, agent, _ = ui.STAGES[stage]
    ui.show(f'<h3 class="rv-title">{stage + 1}. {name}</h3>')
    with st.container(key="rv-ai"):
        ui.show(f'<h4 class="rv-h ai">{"✦ " + agent + " Agent 做了什麼" if agent else "AI 的部分"}</h4>')
        stage_view(stage, state, "review")
    gates = [g for g, info in GATES.items() if info.stage == stage]
    made = [d for d in state.get("decisions", []) if d["gate"] in gates]
    with st.container(key="rv-man"):
        ui.show('<h4 class="rv-h man">人決定了什麼</h4>')
        if not made:
            ui.show('<p class="ov-empty">這一步沒有人工決定。</p>')
        decided(made)


def decided(made: list[dict[str, Any]]) -> None:
    for d in made:
        rows = "".join(
            f"<tr><td><b>{ui.esc(w)}</b></td><td>{ui.esc(p)}</td><td class='mute'>{ui.esc(r)}</td></tr>" for w, p, r in decision_lines(d["gate"], d["response"])
        )
        ui.show(
            f'<div class="rv-dec"><p><b>{ui.esc(GATES[d["gate"]].title)}</b>　<span class="mute">{ui.esc(d.get("reviewer") or "")}（{ui.esc(d.get("role") or "")}）</span></p>'
            f'<div class="scroll"><table class="t"><thead><tr><th>對象</th><th>決定</th><th>理由</th></tr></thead><tbody>{rows}</tbody></table></div></div>'
        )


def step_bar(current: int, state: dict[str, Any]) -> None:
    """可以點的步驟列：已完成的步驟點下去，回顧 AI 做了什麼、人決定了什麼。進行中與之後的步驟不能點（避免獨立評分時先看到 AI 的分數）。"""
    with st.container(key="stepbar", horizontal=True, gap="small"):
        for i, (name, _, _) in enumerate(ui.STAGES):
            kind = "done" if i < current else "now" if i == current else "todo"
            sub = {"done": "已完成・點此回顧", "now": "進行中", "todo": "尚未開始"}[kind]
            if st.button(f"**{i + 1}. {name}**  \n:small[{sub}]", key=f"stepbtn-{kind}-{i}", disabled=kind != "done", width="stretch", type="tertiary"):
                review_step(i, state)


def show_results(state: dict[str, Any], rows: list[dict[str, Any]], finished: bool) -> None:
    art = state.get("artifacts", {})
    jd = art.get(JD)

    def by(kind: str) -> dict[str, Any]:
        return {u.split(":")[1]: d for u, d in sorted(art.items()) if u.startswith(kind + ":")}

    def jd_tab() -> None:
        stage_view(0, state, "tab")

    def screening_tab() -> None:
        stage_view(1, state, "tab")

    def plan_tab() -> None:
        stage_view(2, state, "tab")

    def record_tab() -> None:
        stage_view(4, state, "tab")

    def evaluation_tab() -> None:
        if (system.pending(state["case_id"]) or {}).get("gate") == "gate_evaluation" and scores_hidden(state):
            st.info("你正在獨立評分，鎖定之後才會顯示 AI 的評估。")
            return
        stage_view(5, state, "tab")

    def report_tab() -> None:
        done = final_decisions(state)
        ui.show(ui.result_cards(art["final:case"], done))
        st.caption(art["final:case"]["disclaimer"])
        st.markdown("**職能評分比較**")
        ui.show(ui.score_matrix({r["candidate_id"]: art[f"evaluation:{r['candidate_id']}"] for r in art["final:case"]["ranking"]}, jd))
        if done:
            with st.container(horizontal=True):
                st.download_button(
                    "下載報告", docs.report(state["case_id"], state, done, system.settings.model_label),
                    f"{state['case_id']}-report.html", "text/html", icon=":material/download:", on_click="ignore",
                )
                st.download_button(
                    "匯出表格（CSV）", docs.export_csv(state, done), f"{state['case_id']}-result.csv", "text/csv",
                    icon=":material/table:", on_click="ignore",
                )
            st.markdown("**給候選人的說明**")
            st.caption("說明 AI 做了什麼、參考了他說過的哪些話、決定由誰做。不含分數、合規疑慮與其他人的資料。")
            with st.container(horizontal=True, vertical_alignment="bottom"):
                who = st.selectbox("候選人", list(done), key=f"explain-{state['case_id']}", label_visibility="collapsed")
                st.download_button(
                    f"下載 {who} 的說明", docs.candidate_summary(who, state, done[who]), f"{state['case_id']}-{who}-explanation.html", "text/html",
                    icon=":material/person:", on_click="ignore",
                )

    def group(items: list[tuple[str, Any, Any]], prefix: str) -> Any:
        """把同類的內容收成一個分頁，裡面再用小分頁切換。"""
        items = [x for x in items if x[1]]  # 只列出已有內容的項目

        def render() -> None:
            for i, (sub, (_, _, draw)) in enumerate(zip(st.tabs([x[0] for x in items]), items)):
                with sub, st.container(key=f"pane-{prefix}-{i}"):  # 白色卡片，跟灰色頁面背景分開
                    draw()
        return items, render

    steps, show_steps = group([
        ("職缺", jd, jd_tab), ("履歷分析", by("screening"), screening_tab), ("題庫", by("plan"), plan_tab),
        ("面試紀錄", by("record"), record_tab), ("評估", by("evaluation"), evaluation_tab),
    ], "steps")
    audit, show_audits = group([
        ("稽核用統計", finished and not state.get("aborted"), lambda: show_demographics(state)),
        ("協定紀錄", any(r["event"] == "agent_run" for r in rows), lambda: show_protocols(rows)),
        ("稽核日誌", rows, lambda: show_audit(rows)),
    ], "audit")
    # 分頁超過 4–6 個就難掃讀：主分頁只留四個，細項收進「各步驟資料」與「稽核紀錄」
    tabs = [
        ("報告", art.get("final:case", {}).get("ranking"), report_tab),
        ("各步驟資料", steps, show_steps),
        ("候選人意見", finished and not state.get("aborted"), lambda: show_reviews(state)),
        ("稽核紀錄", audit, show_audits),
    ]
    if not finished:  # 還在進行中：先看各步驟資料
        tabs = [tabs[1], tabs[0], *tabs[2:]]
    tabs = [t for t in tabs if t[1]]
    for i, (tab, (_, _, render)) in enumerate(zip(st.tabs([t[0] for t in tabs]), tabs)):
        with tab:
            if render in (show_steps, show_audits):  # 裡面還有小分頁，卡片加在小分頁的內容上
                render()
            else:
                with st.container(key=f"pane-top-{i}"):
                    render()


def page_case(case_id: str) -> None:
    state, gate = system.state(case_id), system.pending(case_id)
    rows = read_audit(case_id)
    with st.container(key="fit-case"):
        left, right = st.columns([3, 2], vertical_alignment="bottom")
    left.title(state.get("artifacts", {}).get(JD, {}).get("title") or "招募案")
    with right, st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("案件摘要", icon=":material/summarize:"):
            go("summary", case_id)
        delete_control(case_id, name=state.get("artifacts", {}).get(JD, {}).get("title") or case_id)
    created = next((c["created_at"] for c in list_cases() if c["case_id"] == case_id), rows[0]["ts"])
    st.caption(f"{ui.when(created)} 建立，{len(state.get('resumes', {}))} 位候選人，{case_id}")
    running = gate is None and busy(case_id)
    step_bar(busy_stage(state) if running else stage_of(gate), state)
    if running:
        busy_notice(state)
        return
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
        main, side = st.columns([2.7, 1], gap="medium")
    with main:
        show_results(state, rows, finished)
    with side:
        show_side(state, rows)


def show_task(case_id: str, gate: dict[str, Any], state: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    g = GATES[gate["gate"]]
    # 第幾步已經顯示在上方的步驟列，這裡只放步驟列沒有的資訊
    where = [*([f"人工關卡 {g.number}"] if g.number else []), f"你的角色：{gate['role']}"]
    ui.show(ui.guide("｜".join(where), g.title, g.look, g.do, g.after))
    if (sample := demo_of(case_id)) and (tip := sample.tips.get(gate["gate"])):
        st.caption(f":material/lightbulb: 示範提示：{tip}")
    if system.settings.llm_provider == "mock" and not DEMO and gate["gate"] in ("gate_evaluation", "gate_final"):
        st.warning("這些分數來自離線規則，只看關鍵字、數字和回答長度，看不懂回答的意思；合規疑慮也只認得少數寫死的說法。請以你讀到的原句為準。")

    left, right = st.columns([5, 3], gap="medium")
    with left:  # 左右分工一眼看懂：左邊是 AI 的產出（白卡），右邊是人的決定
        work = st.container(border=True, key="work")
    work.html(f'<div class="ui"><div class="colhead"><b>AI 整理的內容</b>{ui.tag("✦ 請先檢查這裡", "ai")}</div></div>')
    with right:
        panel = st.container(border=True, key="decide")
    panel.markdown("#### 你的決定")
    who_key = f"who-{case_id}-{gate['gate']}"
    st.session_state.setdefault(who_key, st.session_state.get("who", ""))
    st.session_state["_fill"] = {}  # 這一步有哪些欄位可以快填，由下面的表單登記
    who = panel.text_input(
        "你的代號（必填）", key=who_key, max_chars=40, placeholder="例如：HR-01",
    ).strip()
    st.session_state.who = who
    if demo_of(case_id):
        panel.button(
            "填入示範內容", icon=":material/edit_note:", on_click=fill_examples, args=({who_key: "HR-01"},), key=f"fill-{who_key}",
        )
    for e in gate["errors"]:
        panel.error(e)

    def submit(response: dict[str, Any]) -> None:
        if not who:
            st.error("請先在上方填寫你的代號。")
            return
        response = {**response, "_reviewer": who}
        before = last_seq(case_id)
        with st.spinner(NEXT.get(gate["gate"], "AI 正在處理") + "，可能需要一分鐘，請不要關閉頁面…"):
            following = system.resume(case_id, response)
        replay(case_id, before, NEXT.get(gate["gate"], "AI Agent 處理中…"))
        if not (following and following["errors"]):
            st.session_state.done_note = f"已送出「{g.title}」。{new_work(case_id, rows)}"
        if following is None:  # 流程走完，先看整個案件的摘要
            go("summary", case_id)
        st.rerun()

    g.form(gate["view"], form_key(case_id, gate["gate"], state), state, submit, work, panel)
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
    if gate is None and busy(case_id):
        busy_notice(state)
    elif gate is None and not state.get("aborted") and not interviewees(state):
        st.warning("流程已結束，但沒有候選人完成評估。原因請看「完整資料與報告」裡的稽核日誌。")
    elif gate is None and not state.get("aborted"):
        st.success("流程已完成。下面是這個案件從頭到尾發生的事；報告下載在「完整資料與報告」。")
    else:
        st.caption(f"一頁看完這個案件：AI 做了什麼、擋下了什麼、人決定了什麼。全部取自案件資料與稽核日誌。{case_id}")
    s = story.build(state, rows, verify_audit()["ok"])
    ui.show(sv.relay(s["relay"]))
    if jd:
        shown = [1, *([2] if s["screening"] else []), *([3] if s["interviews"] else []), *([4] if s["compare"] else []), 5]
        ui.show(sv.toc(shown))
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
            states[case] = None if system.pending(case) or busy(case) else system.state(case)
        if state := states[case]:
            done = final_decisions(state).get(d["candidate_id"], {})
            out.append({**d, "invited": d["candidate_id"] in state.get("selected", []), "hired": done.get("decision") == "hire"})
    return out


def page_oversight() -> None:
    s, check = summarize(read_all_audit()), verify_audit()
    st.title("監督紀錄")
    st.caption("這一頁檢查兩件事：人有沒有認真覆核 AI，以及系統擋下了哪些問題。")
    rate = f"{s['rate']:.0%}" if s["rate"] is not None else None
    blocked = sum(b["count"] for b in s["blocked"])

    def fig(label: str, value: str | None, note: str, kind: str = "") -> str:
        shown = f"<b>{value}</b>" if value is not None else '<b class="txt">尚無資料</b>'
        return f'<div class="{kind}"><span>{label}</span>{shown}<small>{note}</small></div>'

    ui.show('<div class="figs ov">' + "".join([
        fig("人工決定次數", str(s["decisions"]), "不含程式模擬的決定", "man"),
        fig("人工修正率", rate, "修改或退回 AI 產出的比例"),
        fig("系統擋下的問題", str(blocked), "退回重做、標為不確定、轉交 HR"),
        fig("稽核日誌", "正常" if check["ok"] else "異常", "雜湊鏈驗證，紀錄沒有被竄改" if check["ok"] else f"第 {check['broken_at']} 筆紀錄遭到更動", "ok" if check["ok"] else "bad"),
    ]) + "</div>")
    if s["simulated_cases"]:
        st.caption(f"另有 {s['simulated_cases']} 個示範案件含有程式模擬的決定，那些決定不列入人工決定與修正率。")
    if not check["ok"]:
        st.error(f"第 {check['broken_at']} 筆紀錄遭到更動")

    def empty(text: str) -> None:
        ui.show(f'<p class="ov-empty">{ui.esc(text)}</p>')

    with st.container(border=True, key="ov-kinds"):
        st.subheader("人怎麼處理 AI 的產出")
        ui.show(ui.table(["AI 的產出", "覆核份數", "直接採用", "修改後採用", "退回重做", "修正率"], [
            [ui.esc(x["label"]), str(x["total"]), str(x["used"]), str(x["changed"]), str(x["redo"]), ui.bar(round(x["rate"] * 100)) if x["total"] else '<span class="mute">尚無資料</span>']
            for x in s["kinds"]
        ]))
        if s["total"] < 20:
            st.caption(f"目前只有 {s['total']} 份，數量太少，還不能用來下結論。")
        st.caption("修正率接近 0 不一定是好事：可能是 AI 做得好，也可能是沒有仔細看就同意。")

    left, right = st.columns(2, gap="medium")
    with left, st.container(border=True, key="ov-blind"):
        st.subheader("先自己評分，再看 AI")
        b = s["blind"]
        if b["n"]:
            ui.show(ui.table(["你和 AI 的差距", "項目數"], [["相同", str(b["same"])], ["差 1 分", str(b["near"])], ["差 2 分以上", str(b["far"])]]))
            st.caption(f"共 {b['n']} 項，平均差 {b['mean']:.1f} 分。這反映的是看法差異，不代表誰對誰錯。")
        else:
            empty("還沒有資料。在「檢查 AI 的評分」先填好自己的評分並鎖定，就會開始記錄。")
    with right, st.container(border=True, key="ov-concerns"):
        st.subheader("合規疑慮的處理結果")
        ui.show(ui.table(["結果", "件數"], [[label, str(s["concerns"][key])] for key, label in ui.CONCERN.items()]))

    left, right = st.columns(2, gap="medium")
    with left, st.container(border=True, key="ov-blocked"):
        st.subheader("系統擋下了什麼")
        ui.show(ui.table(["情況", "次數"], [[b["label"], str(b["count"])] for b in s["blocked"]]))
    with right, st.container(border=True, key="ov-reviews"):
        st.subheader("候選人意見")
        r = s["reviews"]
        ui.show(ui.table(["項目", "件數"], [["收到", str(r["opened"])], ["已回覆", str(r["closed"])], ["回覆後更改決定", str(r["changed"])]]))

    with st.container(border=True, key="ov-time"):
        st.subheader("處理時間")
        secs = lambda x: "尚無資料" if x is None else f"{x:.1f} 秒" if x < 10 else f"{x:.0f} 秒" if x < 120 else f"{x / 60:.1f} 分鐘"  # noqa: E731
        t, a = s["review_time"], s["ai_seconds"]
        ui.show(ui.table(["項目", "數值"], [
            [f"AI 處理一個案件（{a['cases']} 個案件的平均）", secs(a["mean"])],
            [f"人送出一次決定（{t['n']} 次的中位數）", secs(t["median"])],
            [f"不到 {QUICK} 秒就送出的決定", str(t["quick"])],
        ]))
        st.caption("人的時間從上一步完成算到送出，包含離開座位的時間。要知道省下多少工時，需另外計時人工處理同一批履歷再比較。")

    with st.container(border=True, key="ov-groups"):
        st.subheader("各族群的通過率")
        groups = selection_rates(demographic_outcomes())
        if not groups:
            empty("還沒有資料。案件結束後，可在案件的「稽核用統計」分頁登記候選人自願提供的性別與年齡層。")
        pct = lambda x: f"{x:.0%}"  # noqa: E731

        def ratio(x: float | None, small: bool) -> str:
            if x is None:
                return '<span class="mute">不適用</span>'
            return ui.tag(f"{x:.2f}", "man") if x < 0.8 and not small else f"{x:.2f}"  # 人數太少時不標示，避免把巧合當成警訊

        for g in groups:
            ui.show(f'<h4 class="ov-group">{ui.esc(g["label"])}</h4>')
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

# 頂部列：品牌、目前位置、模型模式
_crumb = {"new": "建立招募案", "demo": "示範資料", "oversight": "監督紀錄", "drills": "控制測試"}.get(page, "人才招募工作區")
if page in ("case", "summary") and case_id:
    _info = next((c for c in list_cases() if c["case_id"] == case_id), None)
    if _info:
        _step = system.pending(case_id)
        # 案件頁的步驟與標題已在頁面上，頂部列只放案件名稱；處理中或已結束仍標示狀態
        _crumb = case_name(_info, system.state(case_id)) + ("" if _step else "・AI 處理中" if busy(case_id) else "・已結束")
_mode = ui.tag("示範模式", "man") if DEMO else ui.tag("離線模擬", "man") if system.settings.llm_provider == "mock" else ui.tag(f"✦ {system.settings.model_label}", "ai")
ui.show(theme.topbar(_crumb, _mode))

with st.sidebar:
    with st.container(key="side-nav"):
        ui.show('<p class="nav-h">工作區</p>')
        st.button("招募案總覽", icon=":material/dashboard:", width="stretch", type="secondary" if page == "home" else "tertiary", on_click=nav, args=("home",))
        st.button("建立招募案", icon=":material/add:", width="stretch", type="secondary" if page in ("new", "demo") else "tertiary", on_click=nav, args=("new",))
        st.button("監督紀錄", icon=":material/fact_check:", width="stretch", type="secondary" if page == "oversight" else "tertiary", on_click=nav, args=("oversight",))
        st.button("控制測試", icon=":material/science:", width="stretch", type="secondary" if page == "drills" else "tertiary", on_click=nav, args=("drills",))
    recent = list_cases()[:6]
    if recent:
        with st.container(key="side-recent"):
            ui.show('<p class="nav-h">最近的案件</p>')
            for c in recent:
                current = page in ("case", "summary") and c["case_id"] == case_id
                step = system.pending(c["case_id"])
                working = step is None and busy(c["case_id"])
                name = case_name(c, system.state(c["case_id"]))
                name = name if len(name) <= 9 else name[:8] + "…"
                kind = "wait" if step else "busy" if working else "done"  # 圖示顏色：待處理黃、處理中藍、已結束綠
                # 兩行固定格式：職缺名稱／灰色小字的建立時間與編號末四碼
                st.button(
                    f"{name}  \n:gray[:small[{ui.when(c['created_at'])}・{c['case_id'][-4:]}]]", key=f"nav-{kind}-{c['case_id']}",
                    icon=":material/pending_actions:" if step else ":material/hourglass_top:" if working else ":material/check_circle:",
                    width="stretch", type="secondary" if current else "tertiary", on_click=nav, args=("case", c["case_id"]),
                )
    with st.container(key="side-foot"):
        s = system.settings
        online = len(agent_cards(s.a2a_base_url)) if s.agent_backend == "a2a" else 0
        if s.agent_backend == "a2a" and online < len(SPECIALISTS):
            st.error("有 Agent 沒有連線，請重新執行 main.py web。")
        if REAL_AI:
            # 現場備案：網路、AI 額度或 Agent 連線出問題時，切到示範模式，畫面與流程都不變
            with st.container(key="sidemode"):
                if (on := st.toggle("示範模式", value=DEMO)) != DEMO:
                    DEMO_FLAG.touch() if on else DEMO_FLAG.unlink(missing_ok=True)
                    st.rerun()
        elif s.llm_provider == "mock" and not DEMO_ONLY:
            st.caption("目前是離線模擬，不是真正的 AI")
        with st.expander("系統狀態"):
            st.caption(f"模型　{s.model_label}")
            st.caption("工具　" + ("MCP（4 個 Server）" if s.tool_backend == "mcp" else "程式直接呼叫，未使用 MCP"))
            st.caption(f"Agent　A2A（{online} / {len(SPECIALISTS)} 已連線）" if s.agent_backend == "a2a" else "Agent　同一程式內執行，未使用 A2A")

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
