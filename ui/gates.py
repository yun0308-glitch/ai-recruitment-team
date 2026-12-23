"""各人工關卡的表單：左邊看資料，右邊做決定。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, NamedTuple

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from recruitment.agents.evaluation import linked_scores
from recruitment.config import Settings
from recruitment.coordinator import JD, interviewees
from recruitment.demo import demo_of
from recruitment.tools.checks import build_radar
from recruitment.tools.skills import UNREAD
from recruitment.tools.speech import list_speakers

from . import components as ui
from . import documents as docs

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
            line={"color": "#2563eb", "width": 2}, marker={"size": 8},
            fill="none" if None in data["values"] else "toself",  # 有缺項時填色會畫出誤導的形狀
            fillcolor="rgba(37,99,235,0.14)", hovertemplate="%{theta}：%{r} 分<extra></extra>",
        )
    )
    fig.update_layout(
        font={"family": "PingFang TC, Microsoft JhengHei, Noto Sans TC, sans-serif", "size": 13}, height=320, margin={"l": 70, "r": 70, "t": 30, "b": 30}, showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        polar={"bgcolor": "rgba(0,0,0,0)", "radialaxis": {"range": [0, 5], "tickvals": [1, 2, 3, 4, 5], "gridwidth": 1, "gridcolor": "#e4e4e7", "linecolor": "#e4e4e7", "tickfont": {"color": "#a1a1aa", "size": 11}},
               "angularaxis": {"gridcolor": "#e4e4e7", "linecolor": "#d4d4d8"}},
    )
    st.plotly_chart(fig, key=key, width="stretch")


def reason_input(label: str, key: str, example: str = "") -> str:
    # 示範案件按下「填入示範內容」後，這一輪畫面上還空著的理由欄都填上範例
    if st.session_state.get("_fill_now") and not str(st.session_state.get(key) or "").strip():
        st.session_state[key] = example or "已對照內容"
    return st.text_input(f"{label}（必填）", key=key, placeholder=f"例如：{example}" if example else "簡述判斷依據")


def fill_examples(extra: dict[str, Any]) -> None:
    """按鈕的回呼。只給示範案件用，讓示範時間花在判斷，不花在打字；要選哪個決定仍由人來。"""
    for key, value in {**st.session_state.get("_fill", {}), **extra}.items():
        st.session_state[key] = value
    st.session_state["_fill_now"] = True


def prefill(key: str, value: Any) -> None:
    """示範快填：按了「填入示範內容」時，替還沒填的選項選好示範答案，讓示範不用再手動點選。"""
    if value is not None and st.session_state.get("_fill_now") and not st.session_state.get(key):
        st.session_state[key] = value


def demo_answer(q: str) -> str:
    return "需要 4 年以上相關經驗" if re.search(r"年資|幾年|多少年|年以上", q) else "依原始需求即可"


def must(k: str, key: str):
    """必填的選擇題：按過送出卻還沒選時，用紅框標出來，捲動時一眼找得到。"""
    missing = st.session_state.get(f"{k}-tried") and st.session_state.get(key) is None
    return st.container(key=f"must-{key}") if missing else st.container()


def finish(k: str, label: str, todo: list[str], send: Callable[[], None], ready: str = "都填好了，可以送出。") -> None:
    """送出按鈕。還沒填完時直接在按鈕旁說明缺什麼，並把漏選的地方標紅框。"""
    tried = f"{k}-tried"
    if st.button(label, type="primary", key=f"{k}-go", width="stretch"):
        if todo:
            if not st.session_state.get(tried):
                st.session_state[tried] = True
                st.rerun()  # 重畫一次，讓上方漏選的地方出現紅框
        else:
            st.session_state.pop(tried, None)
            send()
    if todo and st.session_state.get(tried):
        st.error("還不能送出，請先完成（紅框標出的地方）：\n" + "\n".join(f"- {t}" for t in todo))
    elif todo:
        more = f"，以及其他 {len(todo) - 4} 項" if len(todo) > 4 else ""
        st.caption(f"還有 {len(todo)} 項未填：{'、'.join(todo[:4])}{more}")
    else:
        st.caption(ready)


def comp_names(state: dict[str, Any]) -> dict[str, str]:
    return {c["id"]: c["name"] for c in state["artifacts"][JD]["competencies"]}


def show_jd(jd: dict[str, Any]) -> None:
    ui.show(ui.jd_summary(jd))
    st.markdown("**核心職能與評分標準**")
    for c in jd["competencies"]:
        with st.expander(f"{c['name']}　權重 {c['weight']:.0%}"):
            ui.show(ui.rubric(c))


def show_evaluation(ev: dict[str, Any], jd: dict[str, Any], key: str, rec: dict[str, Any] | None = None) -> None:
    # 先看雷達圖一覽各職能，再往下看每項的原句與理由
    ui.show('<h4 class="ov-group" style="margin-top:0">能力一覽</h4>')
    radar(jd, ev, key)
    ui.show(ui.evaluation(ev, jd, rec))


# 每個表單都把參考資料放進 left、需要填寫的放進 right
def form_clarify_jd(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    with left:
        lines = "".join(f"<p>{ui.esc(x)}</p>" for x in state["raw_request"].splitlines() if x.strip())
        ui.show(f'<h4 class="sec"><i>1</i>你提供的需求</h4><div class="req">{lines}</div>')
        ui.show('<h4 class="sec"><i>2</i>AI 目前整理出的職缺草稿</h4>' + ui.jd_summary(state["artifacts"][JD]))
    with right:
        answers, many = [], len(v["questions"]) > 1
        for i, q in enumerate(v["questions"]):
            prefill(f"{k}-{i}", demo_answer(q))
            ui.show(f'<div class="ask"><span>✦ AI 的問題{f" {i + 1}" if many else ""}</span><p>{ui.esc(q)}</p></div>')
            answers.append(st.text_input(q, key=f"{k}-{i}", placeholder="輸入你的回答", label_visibility="collapsed"))
        todo = [f"第 {i} 題" for i, a in enumerate(answers, 1) if not a.strip()]
        finish(k, "送出回答", todo, lambda: submit({"answers": answers}))


def form_gate_jd(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    jd = v["jd"]
    with right:
        action = st.radio(
            "這份職缺可以用嗎？", ["approve", "edit", "reject"], key=f"{k}-a",
            format_func={"approve": "可以，直接核准", "edit": "我要修改再核准", "reject": "不行，請 AI 重做"}.get,
        )
        if action == "edit":
            st.caption("請在左邊的表格直接修改。")
        reason = reason_input("理由", f"{k}-r", "技能與年資都符合需求")
    edited = jd
    with left:
        if action == "edit":
            a, b = st.columns(2)
            title = a.text_input("職稱", jd["title"], key=f"{k}-t")
            years = b.number_input("最低年資（0 代表不限）", 0.0, 40.0, float(jd["min_years"] or 0), 1.0, key=f"{k}-y")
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
        else:
            show_jd(jd)
    with right:
        label = {"approve": "核准，開始分析履歷", "edit": "儲存修改並核准", "reject": "退回給 AI 重做"}[action]
        finish(k, label, [] if reason.strip() else ["理由"], lambda: submit(
            {"action": action, "reason": reason, **({"jd": edited} if action == "edit" else {})}
        ))


def form_gate_screening(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    with left:
        ui.show("".join(f'<div class="alert note">{ui.esc(w)}</div>' for w in state["artifacts"][JD]["warnings"] if w.startswith(UNREAD)))
        ui.show(ui.skill_matrix(v["reports"]))
        st.caption("適配度只反映履歷寫到多少（必要技能占 80%、加分技能占 20%），不代表實際能力。AI 不會自動淘汰任何人。")
        for tab, (cid, r) in zip(st.tabs([f"{c} 的分析" for c in v["reports"]]), v["reports"].items()):
            with tab:
                ui.show(ui.screening(r))
                with st.expander("每項技能的履歷原句"):
                    ui.show(ui.skill_evidence(r))
    out, todo = {}, []
    with right:
        for cid in v["reports"]:
            prefill(f"{k}-{cid}", "邀請面試" if cid in ("C01", "C02") else "不邀請")
            with must(k, f"{k}-{cid}"):
                choice = st.radio(f"{cid}：要邀請面試嗎？", ["邀請面試", "不邀請"], index=None, horizontal=True, key=f"{k}-{cid}")
            reason = reason_input(f"{cid} 的理由", f"{k}-{cid}-r", "必要技能都有佐證")
            out[cid] = {"interview": None if choice is None else choice == "邀請面試", "reason": reason}
            todo += [f"{cid} 是否邀請"] * (choice is None) + [f"{cid} 的理由"] * (not reason.strip())
        finish(k, "送出面試名單", todo, lambda: submit(out))


def form_gate_plan(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    names = comp_names(state)
    out, todo = {}, []
    with right:
        for cid in v["plans"]:
            action = st.radio(
                f"{cid} 的題目可以用嗎？", ["approve", "edit", "reject"], key=f"{k}-{cid}-a",
                format_func={"approve": "可以", "edit": "我要修改", "reject": "請 AI 重做"}.get,
            )
            if action == "edit":
                st.caption(f"請在左邊「{cid} 的題目」修改。")
            out[cid] = {"action": action, "reason": reason_input(f"{cid} 的理由", f"{k}-{cid}-r", "題目涵蓋所有職能")}
            todo += [f"{cid} 的理由"] * (not out[cid]["reason"].strip())
    with left:
        for tab, (cid, plan) in zip(st.tabs([f"{c} 的題目" for c in v["plans"]]), v["plans"].items()):
            with tab:
                if out[cid]["action"] != "edit":
                    ui.show("".join(ui.question(q, names) for q in plan["questions"]))
                    continue
                qs = []
                for q in plan["questions"]:
                    if st.checkbox(f"保留 {q['id']}", True, key=f"{k}-{cid}-{q['id']}-keep"):
                        text = st.text_area(q["id"], q["question"], key=f"{k}-{cid}-{q['id']}", label_visibility="collapsed")
                        qs.append({**q, "question": text})
                out[cid]["plan"] = {**plan, "questions": qs}
    with right:
        finish(k, "送出題目決定", todo, lambda: submit(out))


def form_interview(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    demo = demo_of(state["case_id"])
    names = comp_names(state)
    out, todo, came = {}, [], {}
    with right:
        for cid in v["plans"]:
            came[cid] = st.radio(
                f"{cid}：有完成面試嗎？", [True, False], key=f"{k}-{cid}-w", horizontal=True,
                format_func={True: "有", False: "未參加或退出"}.get,
            )
            if came[cid]:
                prefill(f"{k}-{cid}-c", True)
                consent = st.checkbox(f"{cid} 已知道 AI 的用途，並同意錄音與整理", key=f"{k}-{cid}-c")
                out[cid] = {"consent": consent}
                todo += [f"{cid} 的同意確認"] * (not consent)
            else:
                out[cid] = {"withdraw": True, "reason": reason_input(f"{cid} 的原因", f"{k}-{cid}-r", "候選人已接受其他工作")}
                todo += [f"{cid} 的原因"] * (not out[cid]["reason"].strip())
    jd = state["artifacts"][JD]
    with left:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown("**面試前**　先讓候選人知道 AI 的用途")
            st.download_button("下載候選人告知書", docs.notice(jd["title"]), "candidate-notice.html", "text/html", icon=":material/description:", on_click="ignore", key=f"{k}-notice")
        for tab, (cid, plan) in zip(st.tabs([f"{c} 的面試" for c in v["plans"]]), v["plans"].items()):
            with tab:
                if not came[cid]:
                    st.write("不需要提供逐字稿。")
                    continue
                with st.expander("面試題目"):
                    st.download_button(
                        "下載題本（可列印）", docs.interview_kit(cid, plan, jd), f"{state['case_id']}-{cid}-interview.html", "text/html",
                        icon=":material/print:", on_click="ignore", key=f"{k}-{cid}-kit",
                    )
                    ui.show("".join(ui.question(q, names) for q in plan["questions"]))
                default = demo.transcripts().get(cid, "") if demo else ""
                note = st.empty()
                out[cid]["transcript"] = st.text_area(
                    "面試逐字稿", default, height=380, key=f"{k}-{cid}-t",
                    placeholder="面試官：請分享一次跨部門溝通的經驗。\n候選人：我之前和業務部門一起整理需求……",
                    help="每行以「面試官：」或「候選人：」開頭；可用「候選人（信心0.5）：」標示轉錄信心。",
                )
                script = st.file_uploader(
                    "或上傳會議軟體匯出的逐字稿", ["vtt", "srt", "txt"], key=f"{k}-{cid}-v",
                    help="Teams、Zoom、Meet 的逐字稿會帶發言者姓名；上傳後指定誰是面試官即可。",
                )
                if script and not out[cid]["transcript"].strip():
                    out[cid]["transcript"] = script.getvalue().decode("utf-8", errors="replace")
                if speakers := list_speakers(out[cid]["transcript"]):
                    out[cid]["interviewers"] = st.multiselect(
                        "逐字稿用姓名標示發言者。哪幾位是面試官？", speakers, key=f"{k}-{cid}-who",
                        help="其餘的人視為候選人。姓名只用來分辨發言者，不會交給 AI。",
                    )
                    todo += [f"{cid} 的面試官是誰"] * (not out[cid]["interviewers"])
                audio = st.file_uploader("或上傳錄音檔（需安裝 faster-whisper）", ["wav", "mp3", "m4a"], key=f"{k}-{cid}-f")
                if audio:
                    out[cid]["_audio"] = audio
                if not audio and not out[cid]["transcript"].strip():
                    note.info(
                        f"還沒有 {cid} 的面試內容，不代表沒有參加面試。有面試，請貼上逐字稿或上傳錄音；"
                        "沒有面試，請在「你的決定」選「未參加或退出」。"
                    )
                todo += [f"{cid} 的逐字稿"] * (not audio and not out[cid]["transcript"].strip())

    def send() -> None:
        for cid, r in out.items():
            if (f := r.pop("_audio", None)) and r["consent"]:  # 沒有同意就不落地儲存
                r["audio_path"] = save_upload(state["case_id"], f"{cid}_interview", f)
        submit(out)

    with right:
        finish(k, "送出面試內容", todo, send)


def form_gate_record(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    options = {"confirm": "內容正確", "correct": "更正內容", "unusable": "不採用"}
    names = comp_names(state)
    gaps = v.get("coverage", {})
    out, todo = {}, []
    with left:
        # 這一步只列出需要確認的人；說明其他候選人為什麼沒出現，避免以為漏掉
        shown = list(v["records"])
        met = interviewees(state)
        auto = [c for c in met if c not in shown]
        skipped = [c for c in sorted(state.get("resumes", {})) if c not in met]
        why = [f"{'、'.join(auto)} 的逐字稿沒有疑慮、職能也都問到，已自動確認"] if auto else []
        why += [f"{'、'.join(skipped)} 沒有進入面試"] if skipped else []
        if why:
            ui.show(f'<p class="ov-empty">這一步只列出需要你確認的候選人（{"、".join(shown)}）。{"；".join(why)}。</p>')
        for tab, (cid, rec) in zip(st.tabs([f"{c} 的逐字稿" for c in v["records"]]), v["records"].items()):
            with tab:
                if cid in gaps:
                    missed = "、".join(names[x] for x in gaps[cid]["uncovered"])
                    ui.show(
                        f'<div class="alert note"><b>沒有問到：{ui.esc(missed)}</b><br>這些職能沒有可用的回答，評分時會標成「證據不足」。'
                        + (f'題庫中沒問到的題目：{ui.esc("、".join(gaps[cid]["unasked"]))}。' if gaps[cid]["unasked"] else "")
                        + "</div>"
                    )
                st.caption("黃框是需要你確認的段落。")
                ui.show(ui.chat(rec))
    with right:
        for cid, rec in v["records"].items():
            out[cid] = {}
            if cid in gaps:
                missed = "、".join(names[x] for x in gaps[cid]["uncovered"])
                prefill(f"{k}-{cid}-cov", "continue")
                plan = st.radio(
                    f"{cid}：「{missed}」沒有問到，要怎麼處理？", ["continue", "add"], index=None, key=f"{k}-{cid}-cov",
                    format_func={"continue": "照目前的內容繼續，這些職能不評分", "add": "已經補問，補上逐字稿"}.get,
                )
                out[cid]["coverage"] = {"action": plan}
                todo += [f"{cid} 沒問到的職能要怎麼處理"] * (plan is None)
                if plan == "add":
                    more = st.text_area(
                        f"{cid} 補問的逐字稿", key=f"{k}-{cid}-more", height=160,
                        placeholder="面試官：……\n候選人：……", help="會接在原本的面試內容後面，再請 AI 重新整理。",
                    )
                    out[cid]["coverage"]["transcript"] = more
                    todo += [f"{cid} 補問的逐字稿"] * (not more.strip())
                    continue  # 紀錄會重新整理，下面的段落到時再確認
            reasons: dict[str, list[str]] = {}
            for d in rec["doubts"]:
                reasons.setdefault(d["turn_id"], []).append(d["reason"])
            asked = {f["turn_id"] for f in rec.get("flagged_questions", [])}
            for t in rec["turns"]:
                if t["id"] not in reasons:
                    continue
                key, name = f"{k}-{cid}-{t['id']}", f"{cid} 第 {t['id'][1:]} 句"
                st.markdown(f"**{name}**")
                ui.show(ui.quote(t["text"]) + f'<p class="mute">原因：{ui.esc("、".join(reasons[t["id"]]))}</p>')
                labels = {**options, "confirm": "與工作有關，保留", "unusable": "不採用，候選人對這題的回答也不列入評分"} if t["id"] in asked else options
                prefill(f"{key}-a", "confirm")
                with must(k, f"{key}-a"):
                    action = st.radio("這句話怎麼處理？", list(options), format_func=labels.get, index=None, key=f"{key}-a")
                a = {"action": action, "text": None}
                todo += [f"{name}的處理方式"] * (action is None)
                if action == "correct":
                    a["text"] = st.text_area("更正後的內容", t["text"], key=f"{key}-t")
                    todo += [f"{name}的更正內容"] * (not a["text"].strip())
                if t["speaker"] == "unknown" and action != "unusable":
                    prefill(f"{key}-s", "candidate")
                    a["speaker"] = st.radio("這句是誰說的？", ["interviewer", "candidate"], format_func=ui.SPEAKER.get, index=None, horizontal=True, key=f"{key}-s")
                    todo += [f"{name}的發言者"] * (a["speaker"] is None)
                out[cid][t["id"]] = a
        finish(k, "送出確認結果", todo, lambda: submit(out))


def form_gate_evaluation(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    jd = state["artifacts"][JD]
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    own = st.session_state.get(f"{k}-own")  # 面試官鎖定的分數；鎖定後才看得到 AI 的分數
    with right:
        st.session_state.setdefault(f"{k}-blind", True)
        if own is None:
            st.session_state.setdefault("_fill", {})[f"{k}-blind"] = False  # 示範時間有限，快填會略過獨立評分
        blind = st.toggle(
            "先自己評分，再看 AI 的分數", key=f"{k}-blind", disabled=own is not None,
        )
        st.caption("先看到 AI 的分數容易跟著給分，所以預設先由你評分；系統會記錄兩者的差距。")
    hidden = blind and own is None
    with left:
        # 有合規疑慮的人排在最前面打開：疑慮要先看，不能等看完分數才發現
        first = next((f"{c} 的評估" for c, ev in v["evaluations"].items() if ev.get("concerns")), None)
        for tab, (cid, ev) in zip(st.tabs([f"{c} 的評估" for c in v["evaluations"]], default=first), v["evaluations"].items()):
            with tab:
                if hidden:
                    ui.show('<div class="alert note">AI 的分數和評語已隱藏。請依候選人的原句，在右邊填寫你的評分；鎖定你的評分後，就會顯示 AI 的分數和能力雷達圖。</div>' + ui.evaluation(ev, jd, v["records"][cid], blind=True))
                else:
                    if own:
                        ui.show("<h4>你和 AI 的評分</h4>" + ui.own_vs_ai(own[cid], ev, jd) + '<div style="height:18px"></div>')
                    show_evaluation(ev, jd, f"{k}-{cid}-radar", v["records"][cid])
                with st.expander("對照完整逐字稿"):
                    ui.show(ui.chat(v["records"][cid], confirmed=True))
    out, todo = {}, []
    if hidden:
        mine: dict[str, dict[str, Any]] = {}
        with right:
            for cid in v["evaluations"]:
                st.markdown(f"**{cid}**")
                for c in jd["competencies"]:
                    pick = st.selectbox(c["name"], ["1 分", "2 分", "3 分", "4 分", "5 分", "證據不足"], index=None, placeholder="選擇分數", key=f"{k}-{cid}-{c['id']}-own")
                    mine.setdefault(cid, {})[c["id"]] = int(pick[0]) if pick and pick[0].isdigit() else None
                    todo += [f"{cid}「{c['name']}」"] * (pick is None)

            def lock() -> None:
                st.session_state[f"{k}-own"] = mine
                st.rerun()

            finish(k + "-own", "鎖定我的評分，看 AI 的分數", todo, lock, "鎖定後不能再修改。")
        return
    with right:
        for cid, ev in v["evaluations"].items():
            action = st.radio(
                f"{cid} 的評分合理嗎？", ["approve", "adjust", "reject"], key=f"{k}-{cid}-a",
                format_func={"approve": "合理", "adjust": "我要調整", "reject": "請 AI 重做"}.get,
            )
            out[cid] = {"action": action, **({"own_scores": own[cid]} if own else {})}
            if action == "adjust":
                changes = out[cid]["adjustments"] = []
                for s in ev["scores"]:
                    score = st.selectbox(
                        names[s["competency_id"]], [None, 1, 2, 3, 4, 5], index=s["score"] or 0,
                        format_func=lambda x: "不評分" if x is None else f"{x} 分", key=f"{k}-{cid}-{s['competency_id']}",
                    )
                    if score != s["score"]:
                        why = reason_input("調整理由", f"{k}-{cid}-{s['competency_id']}-r", "對照原句後，認為不符合這個分數的標準")
                        changes.append({"competency_id": s["competency_id"], "score": score, "reason": why})
                        todo += [f"{cid}「{names[s['competency_id']]}」的調整理由"] * (not why.strip())
                todo += [f"{cid} 至少調整一項分數"] * (not changes)
            if action != "reject":
                handled = out[cid]["concerns"] = []
                linked, changed = linked_scores(ev), {a["competency_id"] for a in out[cid].get("adjustments", [])}
                again: set[str] = set()
                for i, c in enumerate(ev.get("concerns", []), 1):
                    name = f"{cid} 合規疑慮 {i}"
                    prefill(f"{k}-{cid}-n{i}", "confirmed")
                    with must(k, f"{k}-{cid}-n{i}"):
                        status = st.radio(f"{name}（{ui.turn_label(c['turn_id'])}）怎麼處理？", list(ui.CONCERN), format_func=ui.CONCERN.get, index=None, key=f"{k}-{cid}-n{i}")
                    note = reason_input(f"{name} 的說明", f"{k}-{cid}-n{i}-r", "已向候選人追問，確認確實如此")
                    handled.append({"status": status, "note": note})
                    todo += [f"在上方「{name}」選一個處理結果"] * (status is None) + [f"{name} 的說明"] * (not note.strip())
                    if status == "confirmed":
                        again |= set(linked.get(i - 1, []))
                # 有疑慮的那段話同時替某項職能加分時，那個分數要重新看過
                kept = []
                for x in (x for x in ev["scores"] if x["competency_id"] in again - changed):
                    comp, now = x["competency_id"], x["score"]
                    st.warning(f"{cid}「{names[comp]}」目前 {now} 分，引用的正是你確認有疑慮的那段話。請選「我要調整」修改分數，或確認維持。")
                    prefill(f"{k}-{cid}-{comp}-keep", True)
                    if st.checkbox(f"我重新看過，{cid}「{names[comp]}」維持 {now} 分", key=f"{k}-{cid}-{comp}-keep"):
                        kept.append(comp)
                    else:
                        todo.append(f"{cid}「{names[comp]}」的分數要調整或確認維持")
                out[cid]["rechecked"] = kept
            out[cid]["reason"] = reason_input(f"{cid} 的理由", f"{k}-{cid}-r", "分數與引用的原句相符")
            todo += [f"{cid} 的理由"] * (not out[cid]["reason"].strip())
        finish(k, "送出覆核結果", todo, lambda: submit(out))


def form_gate_final(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    jd = state["artifacts"][JD]
    with left:
        st.markdown("**職能評分比較**")
        ui.show(ui.score_matrix(v["evaluations"], jd))
        for cid, ev in v["evaluations"].items():
            with st.expander(f"{cid} 的證據與評分"):
                show_evaluation(ev, jd, f"{k}-{cid}-radar", state["artifacts"].get(f"record:{cid}"))
        st.markdown("**建議順序**")
        ui.show(ui.ranking(v["report"]))
        st.caption(v["report"]["disclaimer"] + "AI 重複評分時總分可能相差約 1 分，差距小於 1 分時請回到證據比較。")
    out, todo = {}, []
    with right:
        best = {r["candidate_id"]: (r["weighted_score"] or 0) >= 4 and bool(r["suggested_order"]) for r in v["report"]["ranking"]}
        for cid in v["evaluations"]:
            prefill(f"{k}-{cid}", "hire" if best.get(cid) else "hold")
            with must(k, f"{k}-{cid}"):
                d = st.radio(f"{cid}：最後的決定", list(ui.DECISION), format_func=ui.DECISION.get, index=None, horizontal=True, key=f"{k}-{cid}")
            out[cid] = {"decision": d, "reason": reason_input(f"{cid} 的理由", f"{k}-{cid}-r", "有具體成果佐證")}
            if d == "hire" and any(c["status"] == "confirmed" for c in v["evaluations"][cid].get("concerns", [])):
                prefill(f"{k}-{cid}-ack", True)
                out[cid]["acknowledged"] = st.checkbox(f"我知道 {cid} 有已確認的合規疑慮，仍決定錄用", key=f"{k}-{cid}-ack")
                todo += [f"{cid} 的疑慮知悉"] * (not out[cid]["acknowledged"])
            todo += [f"{cid} 的決定"] * (d is None) + [f"{cid} 的理由"] * (not out[cid]["reason"].strip())
        finish(k, "送出最終決策", todo, lambda: submit(out))


def form_escalation(v: dict, k: str, state: dict, submit: Submit, left: Any, right: Any) -> None:
    out, todo = {}, []
    for unit, info in v.items():
        kind, cid = unit.split(":")
        name = ui.UNIT[kind] + ("" if kind == "jd" else f" {cid}")
        options = {"retry": "再試一次", "withdraw": "終止案件" if kind == "jd" else "讓候選人退出流程"}
        with left, st.container(border=True):
            st.markdown(f"**{name}**")
            st.write(f"AI 已嘗試 {info['attempts']} 次，仍有以下問題：")
            for i in info["issues"]:
                st.text(f"• {i}")
            if info["draft"]:
                options["accept"] = "採用目前草稿"
                with st.expander("目前草稿"):
                    st.json(info["draft"])
        with right:
            prefill(f"{k}-{unit}", "accept" if "accept" in options else "withdraw")
            action = st.radio(f"{name}：要怎麼處理？", list(options), format_func=options.get, index=None, key=f"{k}-{unit}")
            reason = reason_input(f"{name}的理由，或給 AI 的補充說明", f"{k}-{unit}-r")
            out[unit] = {"action": action, "reason": reason}
            todo += [f"{name}的處理方式"] * (action is None) + [f"{name}的理由"] * (not reason.strip())
    with right:
        finish(k, "送出處理方式", todo, lambda: submit(out))


class Gate(NamedTuple):
    stage: int | None
    title: str
    look: str  # 左邊要看什麼
    do: str  # 右邊要做什麼
    after: str  # 送出後會發生什麼
    form: Callable[..., None]
    number: int | None = None  # 五大人工關卡的編號


GATES = {
    "clarify_jd": Gate(
        0, "回答 AI 的問題", "你原本的需求，和 AI 整理的草稿", "補上缺少的資訊，AI 不會自行猜測", "AI 依你的回答重新整理職缺",
        form_clarify_jd,
    ),
    "gate_jd": Gate(
        0, "確認職缺內容", "技能、年資有沒有錯，或多出你沒提過的條件", "選擇核准、修改或退回，並寫下理由", "AI 依這份職缺分析每份履歷",
        form_gate_jd, 1,
    ),
    "gate_screening": Gate(
        1, "選出要面試的人", "每個人有佐證的技能和缺口；沒寫到不等於不會", "逐一選擇是否邀請，並寫下理由", "AI 為受邀的人各設計一份題目",
        form_gate_screening, 2,
    ),
    "gate_plan": Gate(
        2, "確認面試題目", "題目是否和工作有關、有沒有問到重點", "每位候選人都要確認，可修改或退回", "題目定案，接著由真人進行面試",
        form_gate_plan, 3,
    ),
    "interview": Gate(
        3, "提供面試內容", "下載告知書與題本；面試後在左邊貼上逐字稿", "確認每位候選人都同意錄音與整理", "AI 把回答對應到題目與職能",
        form_interview,
    ),
    "gate_record": Gate(
        4, "確認面試紀錄", "黃框段落和它的前後文，以及有沒有職能沒問到", "逐句選擇保留、更正或不採用；沒問到的可以補問", "AI 根據確認後的內容整理證據與評分",
        form_gate_record, 4,
    ),
    "gate_evaluation": Gate(
        5, "檢查 AI 的評分", "候選人的原句、合規疑慮，以及 AI 幾次評分是否一致", "先自己評分，再處理每項疑慮，然後同意、調整或退回", "系統彙整成比較報告",
        form_gate_evaluation, 5,
    ),
    "gate_final": Gate(
        6, "決定錄用結果", "每位候選人的證據與評分比較", "為每個人選擇錄用、保留或不錄用", "流程結束，可以下載報告",
        form_gate_final,
    ),
    "escalation": Gate(
        None, "AI 卡住了，請你處理", "AI 哪裡沒有通過檢查", "選擇再試一次，或停止處理這個項目", "系統依你的選擇繼續",
        form_escalation,
    ),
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
    return GATES[gate["gate"]].stage


def form_key(case_id: str, gate: str, state: dict[str, Any]) -> str:
    """以決策數當作 key，避免同一關卡重複出現時帶入上次的輸入。"""
    return f"{case_id}-{gate}-{len(state.get('decisions', []))}"


def scores_hidden(state: dict[str, Any]) -> bool:
    """面試官正在獨立評分：其他分頁也不能露出 AI 的分數。"""
    k = form_key(state["case_id"], "gate_evaluation", state)
    return bool(st.session_state.get(f"{k}-blind", True)) and f"{k}-own" not in st.session_state


def save_upload(case_id: str, stem: str, file) -> str:
    folder = Settings().var_dir / "uploads" / case_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}{Path(file.name).suffix.lower()}"  # 不使用原檔名，避免路徑問題與姓名外洩
    path.write_bytes(file.getbuffer())
    return str(path)
