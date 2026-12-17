"""AI Recruitment Team 網頁介面：streamlit run app.py"""
from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from recruitment.config import Settings
from recruitment.coordinator import JD, interviewees
from recruitment.demo import SAMPLES, sample_case
from recruitment.graph import RecruitmentSystem
from recruitment.tools.checks import build_radar
from recruitment.tools.store import list_cases, read_audit, verify_audit, write_audit

st.set_page_config(page_title="AI Recruitment Team", page_icon=":material/groups:", layout="wide")

STAGES = ["職缺定義", "履歷篩選", "面試規劃", "真人面試", "面試紀錄", "綜合評估", "最終決策"]
GATE_STAGE = {
    "clarify_jd": 0, "gate_jd": 0, "gate_screening": 1, "gate_plan": 2, "interview": 3,
    "gate_record": 4, "gate_evaluation": 5, "gate_final": 6,
}
UNIT_STAGE = {"jd": 0, "screening": 1, "plan": 2, "record": 4, "evaluation": 5}
STATUS = {"matched": "履歷有佐證", "partial": "部分佐證", "not_mentioned": "履歷未提及"}
Q_TYPE = {"technical": "技術題", "situational": "情境題", "clarification": "釐清題"}
SPEAKER = {"interviewer": "面試官", "candidate": "候選人", "unknown": "未辨識"}
DECISION = {"hire": "錄用", "hold": "保留", "reject": "不錄用"}
BLUE = "#257de0"


@st.cache_resource
def get_system() -> RecruitmentSystem:
    return RecruitmentSystem(Settings())


system = get_system()


# ── 顯示元件 ──────────────────────────────────────────────────────────
def submit(response: dict) -> None:
    with st.spinner("Agents 處理中…"):
        system.resume(st.session_state.case_id, response)
    st.rerun()


def show_jd(jd: dict) -> None:
    st.subheader(jd["title"])
    st.write(jd["summary"])
    for w in jd["warnings"]:
        st.warning(w)
    years = f"{jd['min_years']:g} 年以上" if jd["min_years"] is not None else "未指定"
    st.markdown(f"**最低年資**　{years}")
    skills = [
        {"條件": label, "技能": s["name"], "HR 原句": s["source_quote"]}
        for label, key in (("必要", "required_skills"), ("加分", "preferred_skills"))
        for s in jd[key]
    ]
    st.dataframe(pd.DataFrame(skills), hide_index=True, width="stretch")
    st.markdown("**核心職能與評分標準**")
    for c in jd["competencies"]:
        with st.expander(f"{c['id']} {c['name']}（權重 {c['weight']:.0%}）"):
            st.write(c["description"])
            for r in c["rubric"]:
                st.markdown(f"- **{r['score']} 分**　{r['description']}")


def show_screening(r: dict) -> None:
    for f in r["security_flags"]:
        st.error(f"安全標記：{f}", icon=":material/shield:")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "技能": m["skill"], "條件": "必要" if m["required"] else "加分",
                    "狀態": STATUS[m["status"]], "履歷原句": m["evidence_quote"],
                }
                for m in r["skill_matches"]
            ]
        ),
        hide_index=True, width="stretch",
    )
    left, right = st.columns(2)
    with left:
        st.markdown("**優勢**")
        for s in r["strengths"]:
            st.markdown(f"- {s['text']}：「{s['evidence_quote']}」")
        if not r["strengths"]:
            st.caption("沒有可佐證的項目")
    with right:
        st.markdown("**缺口與待確認**")
        for g in r["gaps"] + r["missing_info"]:
            st.markdown(f"- {g}")
    st.caption(f"適配度 {r['fit_score']}：必要技能占 80%、加分技能占 20%，只反映履歷寫到多少，不代表實際能力。")


def show_plan(plan: dict, names: dict[str, str]) -> None:
    for q in plan["questions"]:
        comps = "、".join(names.get(k, k) for k in q["competency_ids"])
        st.markdown(f"**{q['id']}｜{Q_TYPE[q['type']]}｜{comps}**")
        st.write(q["question"])
        st.caption(f"目的：{q['purpose']}\n\n追問：{'／'.join(q['follow_ups'])}\n\n評分：{q['scoring_guide']}")


def show_record(rec: dict) -> None:
    doubts: dict[str, list[str]] = {}
    for d in rec["doubts"]:
        doubts.setdefault(d["turn_id"], []).append(d["reason"])
    where = {t: p["question_id"] or "臨場提問" for p in rec["pairs"] for t in p["question_turn_ids"] + p["answer_turn_ids"]}
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "編號": t["id"], "發言者": SPEAKER[t["speaker"]], "內容": t["text"],
                    "對應題目": where.get(t["id"], ""),
                    "疑慮": "不採用" if t["id"] in rec["unusable_turn_ids"] else "、".join(doubts.get(t["id"], [])),
                }
                for t in rec["turns"]
            ]
        ),
        hide_index=True, width="stretch",
    )


def radar(jd: dict, ev: dict, key: str) -> None:
    data = build_radar(jd, ev)
    labels = [a if v is not None else f"{a}（證據不足）" for a, v in zip(data["axes"], data["values"])]
    if sum(v is not None for v in data["values"]) < 3:
        st.caption("可評分的職能少於三項，不繪製雷達圖。")
        return
    fig = go.Figure(
        go.Scatterpolar(
            r=data["values"] + data["values"][:1], theta=labels + labels[:1], mode="lines+markers",
            line={"color": BLUE, "width": 2}, marker={"size": 8},
            fill="none" if None in data["values"] else "toself",  # 有缺項時填色會畫出誤導的形狀
            fillcolor="rgba(37,125,224,0.15)", hovertemplate="%{theta}：%{r} 分<extra></extra>",
        )
    )
    fig.update_layout(
        height=340, margin={"l": 70, "r": 70, "t": 30, "b": 30}, showlegend=False,
        polar={"radialaxis": {"range": [0, 5], "tickvals": [1, 2, 3, 4, 5], "gridwidth": 1}},
    )
    st.plotly_chart(fig, key=key, width="stretch")


def show_evaluation(ev: dict, jd: dict, key: str) -> None:
    """先呈現證據、再呈現分數，降低只看分數下判斷的風險。"""
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    for s in ev["scores"]:
        st.markdown(f"**{names[s['competency_id']]}**")
        for e in s["evidence"]:
            st.markdown(f"> {e['quote']}\n>\n> :gray[{'面試 ' + e['turn_id'] if e['turn_id'] else '履歷'}]")
        notes = [f"優勢：{s['strengths']}" if s["strengths"] else "", f"缺口：{s['gaps']}" if s["gaps"] else ""]
        if any(notes):
            st.caption("　".join(filter(None, notes)))
        if s["uncertainty"]:
            st.caption(f":material/help: 不確定處：{s['uncertainty']}")
        st.markdown(f"評分：**{s['score']} / 5**" if s["score"] else "評分：**證據不足，不評分**")
    radar(jd, ev, key)


# ── 各關卡的表單 ───────────────────────────────────────────────────────
def reason_input(label: str, key: str) -> str:
    return st.text_input(f"{label}（必填）", key=key, placeholder="簡述判斷依據")


def form_clarify_jd(v: dict, k: str) -> None:
    st.write("Job Requirement Agent 需要補充以下資訊：")
    with st.form(k):
        answers = [st.text_input(q, key=f"{k}-{i}") for i, q in enumerate(v["questions"])]
        if st.form_submit_button("送出回覆", type="primary"):
            submit({"answers": answers})


def form_gate_jd(v: dict, k: str) -> None:
    jd = v["jd"]
    show_jd(jd)
    st.divider()
    action = st.radio(
        "決定", ["approve", "edit", "reject"], horizontal=True, key=f"{k}-a",
        format_func={"approve": "核准", "edit": "修改後核准", "reject": "退回重做"}.get,
    )
    edited = jd
    if action == "edit":
        left, right = st.columns(2)
        title = left.text_input("職稱", jd["title"], key=f"{k}-t")
        years = right.number_input("最低年資（0 代表不限）", 0.0, 40.0, float(jd["min_years"] or 0), 1.0, key=f"{k}-y")
        skills = [{"技能": s["name"], "必要": True} for s in jd["required_skills"]]
        skills += [{"技能": s["name"], "必要": False} for s in jd["preferred_skills"]]
        table = st.data_editor(pd.DataFrame(skills, columns=["技能", "必要"]), num_rows="dynamic", key=f"{k}-s", width="stretch")
        comps = st.data_editor(
            pd.DataFrame([{"編號": c["id"], "職能": c["name"], "權重": c["weight"]} for c in jd["competencies"]]),
            disabled=["編號"], hide_index=True, key=f"{k}-c", width="stretch",
        )
        quotes = {s["name"]: s["source_quote"] for s in jd["required_skills"] + jd["preferred_skills"]}
        rows = [(str(n).strip(), bool(q)) for n, q in zip(table["技能"], table["必要"]) if n and str(n).strip() != "nan"]

        def pick(required: bool) -> list[dict]:
            return [{"name": n, "source_quote": quotes.get(n, "HR 於核准時新增")} for n, q in rows if q is required]

        edited = {
            **jd, "title": title, "min_years": years or None,
            "required_skills": pick(True), "preferred_skills": pick(False),
            "competencies": [
                {**c, "name": r["職能"], "weight": float(r["權重"])}
                for c, r in zip(jd["competencies"], comps.to_dict("records"))
            ],
        }
    reason = reason_input("理由", f"{k}-r")
    if st.button("送出決定", type="primary", key=f"{k}-go"):
        submit({"action": action, "reason": reason, **({"jd": edited} if action == "edit" else {})})


def form_gate_screening(v: dict, k: str) -> None:
    st.info("AI 只整理資料，不會自動淘汰任何人。請檢視每份分析後決定面試名單。")
    out = {}
    for cid, r in v["reports"].items():
        with st.container(border=True):
            st.markdown(f"#### {cid}")
            show_screening(r)
            left, right = st.columns([1, 2])
            choice = left.radio("是否邀請面試", ["邀請面試", "不邀請"], index=None, horizontal=True, key=f"{k}-{cid}")
            with right:
                reason = reason_input("理由", f"{k}-{cid}-r")
            out[cid] = {"interview": None if choice is None else choice == "邀請面試", "reason": reason}
    if st.button("送出面試名單", type="primary", key=f"{k}-go"):
        submit(out)


def form_gate_plan(v: dict, k: str) -> None:
    names = {c["id"]: c["name"] for c in state["artifacts"][JD]["competencies"]}
    out = {}
    for tab, (cid, plan) in zip(st.tabs(list(v["plans"])), v["plans"].items()):
        with tab:
            show_plan(plan, names)
            action = st.radio(
                "決定", ["approve", "edit", "reject"], horizontal=True, key=f"{k}-{cid}-a",
                format_func={"approve": "確認題庫", "edit": "修改題目", "reject": "退回重做"}.get,
            )
            out[cid] = {"action": action}
            if action == "edit":
                qs = []
                for q in plan["questions"]:
                    if st.checkbox(f"保留 {q['id']}", True, key=f"{k}-{cid}-{q['id']}-keep"):
                        text = st.text_area(q["id"], q["question"], key=f"{k}-{cid}-{q['id']}", label_visibility="collapsed")
                        qs.append({**q, "question": text})
                out[cid]["plan"] = {**plan, "questions": qs}
            out[cid]["reason"] = reason_input("理由", f"{k}-{cid}-r")
    if st.button("送出題庫確認", type="primary", key=f"{k}-go"):
        submit(out)


def form_interview(v: dict, k: str) -> None:
    st.info("請由真人面試官進行面試，完成後在此提供逐字稿或錄音檔。")
    demo = st.session_state.get("demo_case") == st.session_state.case_id
    out = {}
    for tab, cid in zip(st.tabs(list(v["plans"])), v["plans"]):
        with tab:
            sample = SAMPLES / "transcripts" / f"{cid}.txt"
            default = sample.read_text(encoding="utf-8") if demo and sample.exists() else ""
            absent = st.checkbox("候選人未參加或退出", key=f"{k}-{cid}-w")
            if absent:
                out[cid] = {"withdraw": True, "reason": reason_input("原因", f"{k}-{cid}-r")}
                continue
            consent = st.checkbox("已告知 AI 使用範圍，且候選人同意錄音與整理", key=f"{k}-{cid}-c")
            text = st.text_area(
                "逐字稿", default, height=260, key=f"{k}-{cid}-t",
                help="每行以「面試官：」或「候選人：」開頭；可用「候選人（信心0.5）：」標示轉錄信心。",
            )
            audio = st.file_uploader("或上傳錄音檔（需安裝 faster-whisper）", ["wav", "mp3", "m4a"], key=f"{k}-{cid}-f")
            out[cid] = {"consent": consent, "transcript": text}
            if audio:
                out[cid]["_audio"] = audio
    if st.button("送出面試內容", type="primary", key=f"{k}-go"):
        for cid, r in out.items():
            if (f := r.pop("_audio", None)) and r["consent"]:  # 沒有同意就不落地儲存
                r["audio_path"] = save_upload(st.session_state.case_id, f"{cid}_interview", f)
        submit(out)


def form_gate_record(v: dict, k: str) -> None:
    st.write("以下段落的轉錄內容有疑慮，確認後才會用於評估。")
    options = {"confirm": "內容正確", "correct": "更正內容", "unusable": "不採用"}
    out: dict = {}
    for cid, rec in v["records"].items():
        st.markdown(f"#### {cid}")
        reasons: dict[str, list[str]] = {}
        for d in rec["doubts"]:
            reasons.setdefault(d["turn_id"], []).append(d["reason"])
        out[cid] = {}
        for i, t in enumerate(rec["turns"]):
            if t["id"] not in reasons:
                continue
            with st.container(border=True):
                st.caption(f"{t['id']}｜{SPEAKER[t['speaker']]}｜{'、'.join(reasons[t['id']])}")
                if i:
                    st.caption(f"前一句：{rec['turns'][i - 1]['text']}")
                action = st.radio("處理方式", list(options), format_func=options.get, index=None, horizontal=True, key=f"{k}-{cid}-{t['id']}-a")
                text = st.text_area("內容", t["text"], disabled=action != "correct", key=f"{k}-{cid}-{t['id']}-t")
                a = {"action": action, "text": text if action == "correct" else None}
                if t["speaker"] == "unknown":
                    a["speaker"] = st.radio("發言者", ["interviewer", "candidate"], format_func=SPEAKER.get, index=None, horizontal=True, key=f"{k}-{cid}-{t['id']}-s")
                out[cid][t["id"]] = a
    if st.button("送出確認結果", type="primary", key=f"{k}-go"):
        submit(out)


def form_gate_evaluation(v: dict, k: str) -> None:
    jd = state["artifacts"][JD]
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    out = {}
    for tab, (cid, ev) in zip(st.tabs(list(v["evaluations"])), v["evaluations"].items()):
        with tab:
            show_evaluation(ev, jd, f"{k}-{cid}-radar")
            with st.expander("對照完整逐字稿"):
                show_record(v["records"][cid])
            action = st.radio(
                "決定", ["approve", "adjust", "reject"], horizontal=True, key=f"{k}-{cid}-a",
                format_func={"approve": "同意評估", "adjust": "調整分數", "reject": "退回重做"}.get,
            )
            out[cid] = {"action": action}
            if action == "adjust":
                out[cid]["adjustments"] = []
                for s in ev["scores"]:
                    a, b = st.columns([1, 2])
                    score = a.selectbox(
                        names[s["competency_id"]], [None, 1, 2, 3, 4, 5], index=s["score"] or 0,
                        format_func=lambda x: "不評分" if x is None else f"{x} 分", key=f"{k}-{cid}-{s['competency_id']}",
                    )
                    if score != s["score"]:
                        with b:
                            why = reason_input("調整理由", f"{k}-{cid}-{s['competency_id']}-r")
                        out[cid]["adjustments"].append({"competency_id": s["competency_id"], "score": score, "reason": why})
            out[cid]["reason"] = reason_input("理由", f"{k}-{cid}-r")
    if st.button("送出覆核", type="primary", key=f"{k}-go"):
        submit(out)


def show_report(report: dict) -> None:
    st.info(report["disclaimer"])
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "候選人": r["candidate_id"], "證據涵蓋率": f"{r['evidence_coverage']:.0%}", "提醒": "；".join(r["notes"]),
                    "履歷適配度": r["fit_score"], "加權分數（1-5）": r["weighted_score"], "建議順序": r["suggested_order"],
                }
                for r in report["ranking"]
            ]
        ),
        hide_index=True, width="stretch",
    )


def form_gate_final(v: dict, k: str) -> None:
    jd = state["artifacts"][JD]
    for cid, ev in v["evaluations"].items():
        with st.expander(f"{cid} 的職能證據與評分", expanded=True):
            show_evaluation(ev, jd, f"{k}-{cid}-radar")
    show_report(v["report"])
    out = {}
    for cid in v["evaluations"]:
        left, right = st.columns([1, 2])
        d = left.radio(f"{cid} 的決定", list(DECISION), format_func=DECISION.get, index=None, horizontal=True, key=f"{k}-{cid}")
        with right:
            out[cid] = {"decision": d, "reason": reason_input("理由", f"{k}-{cid}-r")}
    if st.button("送出最終決策", type="primary", key=f"{k}-go"):
        submit(out)


def form_escalation(v: dict, k: str) -> None:
    out = {}
    for unit, info in v.items():
        kind, cid = unit.split(":")
        with st.container(border=True):
            st.markdown(f"#### {STAGES[UNIT_STAGE[kind]]}{'' if kind == 'jd' else '｜' + cid}")
            st.write(f"已嘗試 {info['attempts']} 次，仍有以下問題：")
            for i in info["issues"]:
                st.markdown(f"- {i}")
            options = {"retry": "再試一次", "withdraw": "終止案件" if kind == "jd" else "候選人退出流程"}
            if info["draft"]:
                options["accept"] = "採用目前草稿"
                with st.expander("目前草稿"):
                    st.json(info["draft"])
            action = st.radio("處理方式", list(options), format_func=options.get, index=None, key=f"{k}-{unit}")
            out[unit] = {"action": action, "reason": reason_input("理由或給 Agent 的補充說明", f"{k}-{unit}-r")}
    if st.button("送出處理方式", type="primary", key=f"{k}-go"):
        submit(out)


GATES = {
    "clarify_jd": ("補充職缺資訊", form_clarify_jd), "gate_jd": ("關卡 1：核准 JD 與評估標準", form_gate_jd),
    "gate_screening": ("關卡 2：決定面試名單", form_gate_screening), "gate_plan": ("關卡 3：確認題庫", form_gate_plan),
    "interview": ("進行真人面試", form_interview), "gate_record": ("關卡 4：確認轉錄疑慮", form_gate_record),
    "gate_evaluation": ("關卡 5：覆核評估結果", form_gate_evaluation), "gate_final": ("最終錄用決策", form_gate_final),
    "escalation": ("例外處理：需要 HR 介入", form_escalation),
}


# ── 建立案件 ──────────────────────────────────────────────────────────
def save_upload(case_id: str, stem: str, file) -> str:
    folder = system.settings.var_dir / "uploads" / case_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}{Path(file.name).suffix.lower()}"  # 不使用原檔名，避免路徑問題與姓名外洩
    path.write_bytes(file.getbuffer())
    return str(path)


def start_case(case_id: str, request: str, resumes: dict) -> None:
    with st.spinner("Job Requirement Agent 分析中…"):
        system.start(case_id, request, resumes)
    st.session_state.case_id = case_id
    st.rerun()


def page_new() -> None:
    st.title("建立招募案")
    if deleted := st.session_state.pop("deleted", None):
        st.success(f"已刪除案件 {deleted}")
    with st.form("new"):
        request = st.text_area("徵才需求", height=160, placeholder="用平常的說法描述職缺、必要技能、加分條件與年資")
        files = st.file_uploader("履歷（PDF、TXT、MD，可多選）", ["pdf", "txt", "md"], accept_multiple_files=True)
        go_ = st.form_submit_button("開始", type="primary")
    if go_:
        if not request.strip() or not files:
            st.error("請填寫徵才需求並上傳至少一份履歷。")
        else:
            case_id = f"case-{uuid.uuid4().hex[:8]}"
            resumes = {
                f"C{i:02d}": {"path": save_upload(case_id, f"C{i:02d}", f), "filename": f.name}
                for i, f in enumerate(files, 1)
            }
            start_case(case_id, request, resumes)
    if st.button("使用示範資料"):
        case_id = f"demo-{uuid.uuid4().hex[:8]}"
        st.session_state.demo_case = case_id
        start_case(case_id, *sample_case())


# ── 案件頁 ────────────────────────────────────────────────────────────
def show_progress(gate: dict | None) -> None:
    if gate is None:
        current = len(STAGES)
    elif gate["gate"] == "escalation":
        current = min(UNIT_STAGE[u.split(":")[0]] for u in gate["view"])
    else:
        current = GATE_STAGE[gate["gate"]]
    marks = [
        f":green[:material/check_circle: {s}]" if i < current else f"**:blue[:material/radio_button_checked: {s}]**" if i == current
        else f":gray[:material/radio_button_unchecked: {s}]"
        for i, s in enumerate(STAGES)
    ]
    for col, m in zip(st.columns(len(STAGES)), marks):
        col.markdown(m)


def show_audit(case_id: str) -> None:
    check = verify_audit()
    if check["ok"]:
        st.success(f"雜湊鏈驗證通過（全系統共 {check['count']} 筆）", icon=":material/verified:")
    else:
        st.error(f"第 {check['broken_at']} 筆紀錄遭到更動")
    rows = read_audit(case_id)
    events = sorted({r["event"] for r in rows})
    chosen = st.multiselect("事件類型", events, placeholder="全部")
    rows = [r for r in rows if not chosen or r["event"] in chosen]
    st.dataframe(
        pd.DataFrame([{"序號": r["seq"], "時間": r["ts"], "執行者": r["actor"], "事件": r["event"], "單位": r["unit"]} for r in rows]),
        hide_index=True, width="stretch",
    )
    if rows and (seq := st.selectbox("檢視單筆內容", [r["seq"] for r in rows], index=None, placeholder="選擇序號")):
        st.json(next(r["payload"] for r in rows if r["seq"] == seq))


def delete_control(case_id: str) -> None:
    with st.popover("刪除案件", icon=":material/delete:"):
        st.warning("刪除後無法復原。")
        st.write(f"將刪除 {case_id} 的進度、履歷與逐字稿內容，以及上傳的檔案。去識別化的稽核日誌會保留。")
        sure = st.checkbox("我確定要刪除這個案件", key=f"del-{case_id}")
        if st.button("永久刪除", type="primary", disabled=not sure, key=f"del-{case_id}-go"):
            system.delete(case_id)
            write_audit(case_id, "HR", "case_deleted", "case", {})
            st.session_state.pop("case_id", None)
            st.session_state.deleted = case_id
            st.rerun()


def show_results(case_id: str) -> None:
    art = state.get("artifacts", {})
    tabs = st.tabs(["職缺", "履歷分析", "題庫", "面試紀錄", "評估", "報告", "稽核日誌"])
    jd = art.get(JD)
    by = lambda kind: {u.split(":")[1]: d for u, d in art.items() if u.startswith(kind + ":")}  # noqa: E731
    with tabs[0]:
        show_jd(jd) if jd else st.caption("尚未產生")
    for tab, kind, render in (
        (tabs[1], "screening", lambda c, d: show_screening(d)),
        (tabs[2], "plan", lambda c, d: show_plan(d, {x["id"]: x["name"] for x in jd["competencies"]})),
        (tabs[3], "record", lambda c, d: show_record(d)),
        (tabs[4], "evaluation", lambda c, d: show_evaluation(d, jd, f"result-{c}")),
    ):
        with tab:
            items = by(kind)
            if not items:
                st.caption("尚未產生")
            for c, d in sorted(items.items()):
                with st.expander(f"{c}　{state['resumes'][c]['filename']}"):
                    render(c, d)
    with tabs[5]:
        if report := art.get("final:case"):
            show_report(report)
            final = next((d["response"] for d in reversed(state["decisions"]) if d["gate"] == "gate_final"), {})
            for c, d in final.items():
                st.markdown(f"- **{c}**：{DECISION[d['decision']]}，{d['reason']}")
        else:
            st.caption("尚未產生")
    with tabs[6]:
        show_audit(case_id)


with st.sidebar:
    st.markdown("### AI Recruitment Team")
    st.caption(f"模型：{system.settings.model_label}\n\n工具：{system.settings.tool_backend}｜Agent：{system.settings.agent_backend}")
    if st.button("建立招募案", width="stretch", icon=":material/add:"):
        st.session_state.pop("case_id", None)
        st.rerun()
    st.markdown("**既有案件**")
    for case in list_cases()[:20]:
        when = datetime.fromisoformat(case["created_at"]).astimezone().strftime("%m/%d %H:%M")
        if st.button(f"{when}　{case['case_id']}", help=case["title"], key=f"open-{case['case_id']}", width="stretch", type="tertiary"):
            st.session_state.case_id = case["case_id"]
            st.rerun()

case_id = st.session_state.get("case_id")
if not case_id:
    page_new()
else:
    state = system.state(case_id)
    gate = system.pending(case_id)
    st.title(state.get("artifacts", {}).get(JD, {}).get("title") or "招募案")
    info, tools = st.columns([4, 1])
    info.caption(case_id)
    with tools:
        delete_control(case_id)
    show_progress(gate)
    if state.get("aborted"):
        st.error(f"案件已由 HR 終止：{state['aborted']}")
    elif gate is None:
        st.success("流程已完成" if interviewees(state) else "流程已結束：沒有候選人進入面試")
    else:
        heading, form = GATES[gate["gate"]]
        st.header(heading)
        for e in gate["errors"]:
            st.error(e)
        # 以決策數當作 key，避免同一關卡重複出現時帶入上次的輸入
        form(gate["view"], f"{case_id}-{gate['gate']}-{len(state.get('decisions', []))}")
        st.divider()
    show_results(case_id)
