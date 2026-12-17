"""各人工關卡的表單。每個函式收 (view, key 前綴, state, submit)。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from recruitment.config import Settings
from recruitment.coordinator import JD
from recruitment.demo import SAMPLES
from recruitment.tools.checks import build_radar

from . import components as ui

Submit = Callable[[dict[str, Any]], None]


def radar(jd: dict, ev: dict, key: str) -> None:
    data = build_radar(jd, ev)
    labels = [a if v is not None else f"{a}（證據不足）" for a, v in zip(data["axes"], data["values"])]
    if sum(v is not None for v in data["values"]) < 3:
        st.caption("可評分的職能少於三項，不繪製雷達圖。")
        return
    fig = go.Figure(
        go.Scatterpolar(
            r=data["values"] + data["values"][:1], theta=labels + labels[:1], mode="lines+markers",
            line={"color": "#1f4fd1", "width": 2}, marker={"size": 8},
            fill="none" if None in data["values"] else "toself",  # 有缺項時填色會畫出誤導的形狀
            fillcolor="rgba(31,79,209,0.14)", hovertemplate="%{theta}：%{r} 分<extra></extra>",
        )
    )
    fig.update_layout(
        font={"family": "PingFang TC, Microsoft JhengHei, Noto Sans TC, sans-serif", "size": 13}, height=320, margin={"l": 70, "r": 70, "t": 30, "b": 30}, showlegend=False,
        polar={"radialaxis": {"range": [0, 5], "tickvals": [1, 2, 3, 4, 5], "gridwidth": 1}},
    )
    st.plotly_chart(fig, key=key, width="stretch")


def reason_input(label: str, key: str) -> str:
    return st.text_input(f"{label}（必填）", key=key, placeholder="簡述判斷依據")


def comp_names(state: dict[str, Any]) -> dict[str, str]:
    return {c["id"]: c["name"] for c in state["artifacts"][JD]["competencies"]}


def show_jd(jd: dict[str, Any]) -> None:
    ui.show(ui.jd_summary(jd))
    st.markdown("**核心職能與評分標準**")
    for c in jd["competencies"]:
        with st.expander(f"{c['name']}　權重 {c['weight']:.0%}"):
            ui.show(ui.rubric(c))


def show_evaluation(ev: dict[str, Any], jd: dict[str, Any], key: str) -> None:
    ui.show(ui.evaluation(ev, jd))
    radar(jd, ev, key)


def form_clarify_jd(v: dict, k: str, state: dict, submit: Submit) -> None:
    with st.form(k):
        answers = [st.text_input(q, key=f"{k}-{i}") for i, q in enumerate(v["questions"])]
        if st.form_submit_button("送出回覆", type="primary"):
            submit({"answers": answers})


def form_gate_jd(v: dict, k: str, state: dict, submit: Submit) -> None:
    jd = v["jd"]
    show_jd(jd)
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


def form_gate_screening(v: dict, k: str, state: dict, submit: Submit) -> None:
    st.markdown("**候選人比較**")
    ui.show(ui.skill_matrix(v["reports"]))
    st.caption("適配度中必要技能占 80%、加分技能占 20%，只反映履歷寫到多少，不代表實際能力。AI 不會自動淘汰任何人。")
    out = {}
    for cid, r in v["reports"].items():
        with st.container(border=True):
            st.subheader(cid)
            ui.show(ui.screening(r))
            with st.expander("每項技能的履歷原句"):
                ui.show(ui.skill_evidence(r))
            left, right = st.columns([1, 2])
            choice = left.radio("是否邀請面試", ["邀請面試", "不邀請"], index=None, horizontal=True, key=f"{k}-{cid}")
            with right:
                reason = reason_input("理由", f"{k}-{cid}-r")
            out[cid] = {"interview": None if choice is None else choice == "邀請面試", "reason": reason}
    if st.button("送出面試名單", type="primary", key=f"{k}-go"):
        submit(out)


def form_gate_plan(v: dict, k: str, state: dict, submit: Submit) -> None:
    names = comp_names(state)
    out = {}
    for tab, (cid, plan) in zip(st.tabs(list(v["plans"])), v["plans"].items()):
        with tab:
            ui.show("".join(ui.question(q, names) for q in plan["questions"]))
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


def form_interview(v: dict, k: str, state: dict, submit: Submit) -> None:
    demo = state["case_id"].startswith("demo-")
    names = comp_names(state)
    out = {}
    for tab, (cid, plan) in zip(st.tabs(list(v["plans"])), v["plans"].items()):
        with tab:
            with st.expander("面試題目（可供面試官對照）"):
                ui.show("".join(ui.question(q, names) for q in plan["questions"]))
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
                r["audio_path"] = save_upload(state["case_id"], f"{cid}_interview", f)
        submit(out)


def form_gate_record(v: dict, k: str, state: dict, submit: Submit) -> None:
    options = {"confirm": "內容正確", "correct": "更正內容", "unusable": "不採用"}
    out: dict = {}
    for cid, rec in v["records"].items():
        st.subheader(cid)
        reasons: dict[str, list[str]] = {}
        for d in rec["doubts"]:
            reasons.setdefault(d["turn_id"], []).append(d["reason"])
        out[cid] = {}
        for i, t in enumerate(rec["turns"]):
            if t["id"] not in reasons:
                continue
            with st.container(border=True):
                st.caption(f"{t['id']}｜{ui.SPEAKER[t['speaker']]}｜{'、'.join(reasons[t['id']])}")
                if i:
                    st.caption(f"前一句：{rec['turns'][i - 1]['text']}")
                action = st.radio("處理方式", list(options), format_func=options.get, index=None, horizontal=True, key=f"{k}-{cid}-{t['id']}-a")
                text = st.text_area("內容", t["text"], disabled=action != "correct", key=f"{k}-{cid}-{t['id']}-t")
                a = {"action": action, "text": text if action == "correct" else None}
                if t["speaker"] == "unknown":
                    a["speaker"] = st.radio("發言者", ["interviewer", "candidate"], format_func=ui.SPEAKER.get, index=None, horizontal=True, key=f"{k}-{cid}-{t['id']}-s")
                out[cid][t["id"]] = a
    if st.button("送出確認結果", type="primary", key=f"{k}-go"):
        submit(out)


def form_gate_evaluation(v: dict, k: str, state: dict, submit: Submit) -> None:
    jd = state["artifacts"][JD]
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    out = {}
    for tab, (cid, ev) in zip(st.tabs(list(v["evaluations"])), v["evaluations"].items()):
        with tab:
            show_evaluation(ev, jd, f"{k}-{cid}-radar")
            with st.expander("對照完整逐字稿"):
                ui.show(ui.chat(v["records"][cid], confirmed=True))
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


def form_gate_final(v: dict, k: str, state: dict, submit: Submit) -> None:
    jd = state["artifacts"][JD]
    st.markdown("**職能評分比較**")
    ui.show(ui.score_matrix(v["evaluations"], jd))
    for cid, ev in v["evaluations"].items():
        with st.expander(f"{cid} 的證據與評分"):
            show_evaluation(ev, jd, f"{k}-{cid}-radar")
    st.markdown("**建議順序**")
    ui.show(ui.ranking(v["report"]))
    st.caption(v["report"]["disclaimer"] + "AI 重複評分時總分可能相差約 1 分，差距小於 1 分時請回到證據比較。")
    out = {}
    for cid in v["evaluations"]:
        left, right = st.columns([2, 3])
        d = left.radio(f"{cid} 的決定", list(ui.DECISION), format_func=ui.DECISION.get, index=None, horizontal=True, key=f"{k}-{cid}")
        with right:
            out[cid] = {"decision": d, "reason": reason_input("理由", f"{k}-{cid}-r")}
    if st.button("送出最終決策", type="primary", key=f"{k}-go"):
        submit(out)


def form_escalation(v: dict, k: str, state: dict, submit: Submit) -> None:
    out = {}
    for unit, info in v.items():
        kind, cid = unit.split(":")
        with st.container(border=True):
            st.markdown(f"#### {ui.UNIT[kind]}{'' if kind == 'jd' else '｜' + cid}")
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


# 關卡 → (階段, 標題, 這一步要做什麼, 表單)
GATES = {
    "clarify_jd": (0, "補充職缺資訊", "需求裡缺少以下資訊。AI 不會自行猜測，請你回答後再繼續。", form_clarify_jd),
    "gate_jd": (0, "關卡 1：核准 JD 與評估標準", "確認技能與年資符合需求，也沒有多出你沒提過的條件。之後的題目與評分都以此為準。", form_gate_jd),
    "gate_screening": (1, "關卡 2：決定面試名單", "看每個人的證據與缺口，決定邀請誰。履歷沒寫到不等於不會。", form_gate_screening),
    "gate_plan": (2, "關卡 3：確認題庫", "確認每位候選人的題目與職務相關，必要時可修改或退回。", form_gate_plan),
    "interview": (3, "進行真人面試", "由真人面試官進行面試，完成後在此提供逐字稿或錄音檔。", form_interview),
    "gate_record": (4, "關卡 4：確認轉錄疑慮", "以下段落可能聽錯或辨識不清，確認後才會用於評估。", form_gate_record),
    "gate_evaluation": (5, "關卡 5：覆核評估結果", "先讀引用的原句，再看分數是否合理。不同意可以直接調整。", form_gate_evaluation),
    "gate_final": (6, "最終錄用決策", "比較職能證據後，由你決定每位候選人的結果。", form_gate_final),
    "escalation": (None, "例外處理：需要 HR 介入", "AI 重試後仍未通過檢查，請決定如何處理。", form_escalation),
}
UNIT_STAGE = {"jd": 0, "screening": 1, "plan": 2, "record": 4, "evaluation": 5}
# 送出後輪到哪些 Agent 工作，用於等待時的提示
NEXT = {
    "clarify_jd": "Job Requirement Agent 正在整理職缺", "gate_jd": "Resume Screening Agent 正在分析履歷",
    "gate_screening": "Interview Planner Agent 正在設計題目", "interview": "Interview Recorder Agent 正在整理逐字稿",
    "gate_record": "Evaluation Agent 正在整理證據與評分", "gate_evaluation": "Coordinator 正在彙整報告",
}


def stage_of(gate: dict[str, Any] | None) -> int:
    if gate is None:
        return len(ui.STAGES)
    if gate["gate"] == "escalation":
        return min(UNIT_STAGE[u.split(":")[0]] for u in gate["view"])
    return GATES[gate["gate"]][0]


def save_upload(case_id: str, stem: str, file) -> str:
    folder = Settings().var_dir / "uploads" / case_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}{Path(file.name).suffix.lower()}"  # 不使用原檔名，避免路徑問題與姓名外洩
    path.write_bytes(file.getbuffer())
    return str(path)
