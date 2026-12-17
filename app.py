"""AI Recruitment Team 網頁介面：streamlit run app.py"""
from __future__ import annotations

import uuid
from typing import Any

import streamlit as st

from recruitment.config import Settings
from recruitment.coordinator import JD, interviewees
from recruitment.demo import sample_case
from recruitment.graph import RecruitmentSystem
from recruitment.tools.store import list_cases, read_audit, verify_audit, write_audit
from ui import components as ui
from ui.gates import GATES, NEXT, comp_names, save_upload, show_evaluation, show_jd, stage_of

st.set_page_config(page_title="AI Recruitment Team", page_icon=":material/groups:", layout="wide")
ui.use_style()


@st.cache_resource
def get_system() -> RecruitmentSystem:
    return RecruitmentSystem(Settings())


system = get_system()


def go(page: str, case_id: str | None = None) -> None:
    """頁面記在網址上，重新整理後仍停在原處。"""
    st.query_params.from_dict({"page": page, **({"case": case_id} if case_id else {})})
    st.rerun()


def final_decisions(state: dict[str, Any]) -> dict[str, Any]:
    return next((d["response"] for d in reversed(state.get("decisions", [])) if d["gate"] == "gate_final"), {})


# ── 總覽 ──────────────────────────────────────────────────────────────
def page_home() -> None:
    cases = []
    for c in list_cases():
        state, gate = system.state(c["case_id"]), system.pending(c["case_id"])
        jd = state.get("artifacts", {}).get(JD)
        cases.append({**c, "state": state, "gate": gate, "name": jd["title"] if jd else c["title"]})

    left, right = st.columns([4, 1], vertical_alignment="bottom")
    left.title("招募案總覽")
    if right.button("建立招募案", type="primary", icon=":material/add:", width="stretch", key="home-new"):
        go("new")

    if not cases:
        st.write("從一段徵才需求和幾份履歷開始。AI 負責整理證據，每個關鍵決定都由你確認。")
        ui.show(ui.flow())
        st.write("")
        demo_button()
        return

    waiting = [c for c in cases if c["gate"]]
    closed = [c for c in cases if not c["gate"]]
    trouble = sum(c["gate"]["gate"] == "escalation" for c in waiting)
    people = sum(len(c["state"].get("resumes", {})) for c in cases)
    ui.show(
        f'<div class="figs"><div class="man"><b>{len(waiting)}</b>等你處理</div><div><b>{trouble}</b>其中需排除例外</div>'
        f"<div><b>{len(closed)}</b>已結束</div><div><b>{people}</b>候選人總數</div></div>"
    )
    if waiting:
        st.subheader("等你處理")
    for c in waiting:
        heading = GATES[c["gate"]["gate"]][1]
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
    with st.container(border=True):
        info, progress, button = st.columns([5, 3, 2], vertical_alignment="center")
        n = len(c["state"].get("resumes", {}))
        with info:
            ui.show(
                f'<b style="font-size:17px">{ui.esc(c["name"])}</b><div class="mute">{ui.when(c["created_at"])} 建立，{n} 位候選人，{ui.esc(c["case_id"])}</div>'
            )
        with progress:
            ui.show(f'<div class="tags">{tags}</div><div class="mute">已完成 {stage_of(c["gate"])} / {len(ui.STAGES)} 個階段</div>')
        if button.button(action, key=f"open-{c['case_id']}", width="stretch"):
            go("case", c["case_id"])


# ── 建立案件 ──────────────────────────────────────────────────────────
def start_case(case_id: str, request: str, resumes: dict[str, Any]) -> None:
    with st.spinner("Job Requirement Agent 正在分析需求…"):
        system.start(case_id, request, resumes)
    go("case", case_id)


def demo_button() -> None:
    if st.button("使用示範資料", icon=":material/play_arrow:", help="一個虛構職缺、三份虛構履歷與兩份逐字稿"):
        start_case(f"demo-{uuid.uuid4().hex[:8]}", *sample_case())


def page_new() -> None:
    st.title("建立招募案")
    left, right = st.columns([3, 2], gap="large")
    with left:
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
        st.caption("使用虛構的職缺與履歷，走一遍完整流程。")
        demo_button()


# ── 案件頁 ────────────────────────────────────────────────────────────
def delete_control(case_id: str) -> None:
    with st.popover("刪除案件", icon=":material/delete:", width="stretch"):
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


def show_side(state: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    st.subheader("候選人")
    ui.show(
        '<div class="people">'
        + "".join(f"<div><b>{c}</b>{ui.tag(*candidate_status(state, c))}</div>" for c in sorted(state.get("resumes", {})))
        + "</div>"
    )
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
    ui.show(
        f'<div class="figs"><div><b>{count("agent_run")}</b>Agent 執行次數</div><div><b>{count("returned_for_rework")}</b>退回重做</div>'
        f'<div><b>{count("escalated_to_hr")}</b>轉交 HR</div><div class="man"><b>{count("human_decision")}</b>人工決策</div></div>'
    )
    ui.show(ui.timeline(rows))
    with st.expander("檢視單筆原始紀錄"):
        label = {r["seq"]: f"{r['seq']}　{r['actor']}　{r['event']}　{r['unit']}" for r in rows}
        if seq := st.selectbox("紀錄", list(label), index=None, format_func=label.get, placeholder="選擇一筆"):
            st.json(next(r["payload"] for r in rows if r["seq"] == seq))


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
        evs = by("evaluation")
        ui.show(ui.score_matrix(evs, jd))
        for c, ev in evs.items():
            with st.expander(f"{c} 的證據與評分"):
                show_evaluation(ev, jd, f"result-{c}")

    def report_tab() -> None:
        done = final_decisions(state)
        ui.show(ui.ranking(art["final:case"], done))
        st.caption(art["final:case"]["disclaimer"])
        st.markdown("**職能評分比較**")
        ui.show(ui.score_matrix({r["candidate_id"]: art[f"evaluation:{r['candidate_id']}"] for r in art["final:case"]["ranking"]}, jd))
        if done:
            st.download_button(
                "下載報告", ui.report_html(state["case_id"], state, done, system.settings.model_label),
                f"{state['case_id']}-report.html", "text/html", icon=":material/download:",
                help="以瀏覽器開啟後可列印或另存 PDF；候選人以編號呈現",
            )

    tabs = [
        ("職缺", jd, jd_tab), ("履歷分析", by("screening"), screening_tab), ("題庫", by("plan"), plan_tab),
        ("面試紀錄", by("record"), record_tab), ("評估", by("evaluation"), evaluation_tab),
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
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    left.title(state.get("artifacts", {}).get(JD, {}).get("title") or "招募案")
    with right:
        delete_control(case_id)
    created = next((c["created_at"] for c in list_cases() if c["case_id"] == case_id), rows[0]["ts"])
    st.caption(f"{ui.when(created)} 建立，{len(state.get('resumes', {}))} 位候選人，{case_id}")
    ui.show(ui.steps(stage_of(gate)))

    main, side = st.columns([3, 1], gap="large")
    with side:
        show_side(state, rows)
    with main:
        if state.get("aborted"):
            ui.show(ui.turn("已結束", "案件已終止", state["aborted"], "ok"))
        elif gate is None:
            people = interviewees(state)
            st.success("流程已完成" if people else "流程已結束：沒有候選人進入面試")
        else:
            _, heading, text, form = GATES[gate["gate"]]
            ui.show(ui.turn(f"輪到你了：{gate['role']}", heading, text))
            for e in gate["errors"]:
                st.error(e)

            def submit(response: dict[str, Any]) -> None:
                with st.spinner(NEXT.get(gate["gate"], "AI 正在處理") + "，可能需要一分鐘…"):
                    system.resume(case_id, response)
                st.rerun()

            # 以決策數當作 key，避免同一關卡重複出現時帶入上次的輸入
            form(gate["view"], f"{case_id}-{gate['gate']}-{len(state.get('decisions', []))}", state, submit)
            st.subheader("目前的產出", divider="gray")
        show_results(state, rows, finished=gate is None)


# ── 導覽 ──────────────────────────────────────────────────────────────
page, case_id = st.query_params.get("page", "home"), st.query_params.get("case")
if page == "case" and not (case_id and system.state(case_id)):
    st.warning("找不到這個案件，可能已被刪除。")
    page, case_id = "home", None

with st.sidebar:
    st.markdown("### AI Recruitment Team")
    st.caption("AI 整理證據，人做決定")
    if st.button("招募案總覽", icon=":material/dashboard:", width="stretch", type="secondary" if page == "home" else "tertiary"):
        go("home")
    if st.button("建立招募案", icon=":material/add:", width="stretch", type="secondary" if page == "new" else "tertiary"):
        go("new")
    recent = list_cases()[:8]
    if recent:
        st.markdown("**最近的案件**")
    for c in recent:
        current = page == "case" and c["case_id"] == case_id
        if st.button(
            f"{ui.when(c['created_at'])}　{c['case_id']}", key=f"nav-{c['case_id']}", help=c["title"],
            width="stretch", type="secondary" if current else "tertiary",
        ):
            go("case", c["case_id"])
    st.divider()
    s = system.settings
    st.caption(f"模型　{s.model_label}\n\n工具　{s.tool_backend}\n\nAgent　{s.agent_backend}")

if deleted := st.session_state.pop("deleted", None):
    st.success(f"已刪除案件 {deleted}")
if page == "new":
    page_new()
elif page == "case":
    page_case(case_id)
else:
    page_home()
