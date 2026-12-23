"""可重用的畫面元件：把資料轉成 HTML 字串。

配色：AI 產出與需要你決定的區塊用藍色，值得留意的用黃色（實際色票見 theme.py）。
所有來自履歷、逐字稿與 LLM 的文字都經過 esc()，不會被當成標記執行。
"""
from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any

import streamlit as st

# (階段, 負責的 Agent, 人要做的事)
STAGES = [
    ("職缺定義", "Job Requirement", "核准職缺"), ("履歷篩選", "Resume Screening", "決定名單"),
    ("面試規劃", "Interview Planner", "確認題庫"), ("真人面試", "", "進行面試"),
    ("面試紀錄", "Interview Recorder", "確認疑慮"), ("綜合評估", "Evaluation", "覆核評分"),
    ("最終決策", "Coordinator", "錄用決策"),
]
STATUS = {"matched": "履歷有佐證", "partial": "部分佐證", "not_mentioned": "履歷未提及"}
Q_TYPE = {"technical": "技術題", "situational": "情境題", "clarification": "釐清題"}
SPEAKER = {"interviewer": "面試官", "candidate": "候選人", "unknown": "未辨識"}
DECISION = {"hire": "錄用", "hold": "保留", "reject": "不錄用"}
AGENT = {
    "job_requirement": "Job Requirement", "resume_screening": "Resume Screening", "interview_planner": "Interview Planner",
    "interview_recorder": "Interview Recorder", "evaluation": "Evaluation", "coordinator": "Coordinator",
}

CSS = """
:root{--ai:#1f4fd1;--ai-bg:#e9eefb;--man:#b34700;--man-bg:#fdeee2;--ok:#1c6b3c;--ok-bg:#e4f2e8;--bad:#b3261e;--bad-bg:#fbe9e7;
 --ink:#17191c;--mute:#5d6268;--line:#dcdedb;--soft:#f3f4f1}
.ui{color:var(--ink);font-size:15px;line-height:1.6}
.ui *{box-sizing:border-box}
.ui p{margin:0}
.ui .mute{color:var(--mute);font-size:14px}
.ui h4{font-size:15px;font-weight:600;margin:0 0 6px;padding:0}
.tag{display:inline-block;padding:1px 9px;border-radius:99px;font-size:13px;line-height:1.65;white-space:nowrap;background:var(--soft);color:var(--mute)}
.tag.ai{background:var(--ai-bg);color:var(--ai)}.tag.man{background:var(--man-bg);color:var(--man)}
.tag.ok{background:var(--ok-bg);color:var(--ok)}.tag.bad{background:var(--bad-bg);color:var(--bad)}
.tags{display:flex;flex-wrap:wrap;gap:6px}
.steps{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px;margin:4px 0 8px}
.step{border-top:4px solid var(--line);padding:8px 6px 0 0;color:var(--mute)}
.step b{display:block;font-size:15px;font-weight:600}
.step span{display:block;font-size:13px;line-height:1.45;overflow-wrap:anywhere}
.step.done{border-color:var(--ai)}.step.done b{color:var(--ink)}
.step.now{border-color:var(--man)}.step.now b,.step.now .h{color:var(--man)}
.figs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-block:1px solid var(--line)}
.figs div{padding:14px 16px;border-left:1px solid var(--line)}.figs div:first-child{border:0;padding-left:0}
.figs b{display:block;font-size:32px;line-height:1.15;font-weight:600;font-variant-numeric:tabular-nums}
.figs .man b{color:var(--man)}
.turn{background:var(--man-bg);border-radius:8px;padding:16px 20px}
.turn .who{color:var(--man);font-weight:600;font-size:14px}
.turn h2{font-size:24px;line-height:1.3;font-weight:600;margin:2px 0 4px;padding:0}
.turn.ai{background:var(--ai-bg)}.turn.ai .who{color:var(--ai)}
.turn.ok{background:var(--ok-bg)}.turn.ok .who{color:var(--ok)}
.how{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;margin-top:10px;font-size:15px}
.how b{display:block;font-size:14px;color:var(--man);font-weight:600}
.scroll{overflow-x:auto}
table.t{border-collapse:collapse;width:100%;font-size:15px}
table.t th{font-weight:600;text-align:left;font-size:14px;color:var(--mute);border:0;border-bottom:1px solid var(--ink);padding:8px 14px 8px 0;vertical-align:bottom;white-space:nowrap}
table.t td{border:0;border-bottom:1px solid var(--line);padding:9px 14px 9px 0;vertical-align:top}
table.t td:first-child{min-width:5.5em}
table.t td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
.bar{display:flex;align-items:center;gap:10px}
.bar i{flex:1;height:8px;border-radius:4px;background:var(--line);overflow:hidden;min-width:60px;max-width:220px}
.bar i u{display:block;height:100%;background:var(--ai)}
.bar b{font-variant-numeric:tabular-nums;font-weight:600;min-width:2ch}
.seg{display:inline-flex;gap:3px;vertical-align:middle}
.seg i{width:22px;height:8px;border-radius:2px;background:var(--line)}.seg i.on{background:var(--ai)}
blockquote.q{margin:6px 0;padding:8px 12px;background:var(--soft);border-radius:6px;border:0;color:var(--ink);font-size:15px}
blockquote.q .src{font-size:13px;color:var(--mute);margin-left:6px;white-space:nowrap}
details.ctx{margin:-2px 0 10px;font-size:14px}details.ctx summary{cursor:pointer;color:var(--ai);width:fit-content;padding:2px 0}
details.ctx summary:hover{text-decoration:underline}details.ctx summary:focus-visible{outline:2px solid var(--ai);outline-offset:2px;border-radius:3px}
.ctx .said{border-left:3px solid var(--line);padding:2px 0 2px 12px;margin:6px 0;color:var(--ink)}.ctx .said b{display:block;font-size:13px;color:var(--mute);font-weight:600}
.ctx mark{background:#ffe9a8;color:inherit;padding:1px 0}
.mini{display:flex;gap:3px;margin:6px 0 4px;max-width:260px}.mini i{flex:1;height:5px;border-radius:3px;background:var(--line)}.mini i.done{background:var(--ai)}.mini i.now{background:var(--man)}
.comp{border-top:1px solid var(--line);padding:14px 0}
.comp:first-child{border-top:0;padding-top:0}
.comp header{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 16px;align-items:center;margin-bottom:4px}
.comp header b{font-size:16px;font-weight:600}
.comp .note{font-size:14px;color:var(--mute);margin-top:4px}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.ui ul{margin:0;padding-left:1.15em}.ui li{margin:0 0 6px;font-size:15px}
.alert{background:var(--bad-bg);color:var(--bad);border-radius:6px;padding:8px 12px;margin:0 0 10px;font-size:15px}
.alert.note{background:var(--man-bg);color:var(--man)}
.alert.concern{border-left:4px solid var(--bad)}.alert.concern .note{color:var(--ink,#1c1c1a)}
.alert.fine{background:var(--ok-bg);color:var(--ok);margin:0}
.chat{display:flex;flex-direction:column;gap:10px}
.msg{max-width:78%;padding:9px 13px;border-radius:10px;background:var(--soft)}
.msg.candidate{align-self:flex-end;background:var(--ai-bg)}
.msg.unknown{align-self:center}.msg.flag{outline:2px solid var(--man)}
.msg.skip{opacity:.55;text-decoration:line-through}
.msg small{display:block;font-size:13px;color:var(--mute);text-decoration:none}
.msg small .w{color:var(--man)}
.log{list-style:none!important;padding:0!important}
.log li{display:grid;grid-template-columns:44px 10px minmax(0,1fr);gap:8px;margin:0;padding:5px 0;font-size:14px;line-height:1.5}
.log time{color:var(--mute);font-variant-numeric:tabular-nums;font-size:13px}
.log i{width:8px;height:8px;border-radius:50%;background:var(--ai);margin-top:7px}
.log .man i{background:var(--man)}.log .bad i{background:var(--bad)}
.people{display:grid;gap:0}
.people div{display:flex;justify-content:space-between;gap:8px;align-items:center;padding:7px 0;border-bottom:1px solid var(--line)}
.flow{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px}
.flow div{background:var(--ai-bg);border-radius:8px;padding:12px 12px 0;display:flex;flex-direction:column;overflow:hidden}
.flow b{font-size:15px;font-weight:600}.flow span{font-size:13px;color:var(--ai);line-height:1.4;overflow-wrap:anywhere;margin-bottom:10px}
.flow em{font-style:normal;font-size:13px;background:var(--man-bg);color:var(--man);margin:auto -12px 0;padding:7px 12px}
.flow span{overflow-wrap:normal;word-break:keep-all}
.card{border:1px solid var(--line);border-radius:10px;padding:18px 20px 20px;margin:0 0 4px;background:#fff}
.card>header{display:flex;gap:10px;align-items:center}
.card .n{width:26px;height:26px;border-radius:50%;background:var(--ink);color:#fff;font-size:14px;font-weight:600;display:grid;place-items:center;flex:none}
.card h3{font-size:20px;line-height:1.35;font-weight:600;margin:0;padding:0}
.card .lead{font-size:16px;margin:8px 0 14px}
.card .k{font-size:13px;color:var(--mute);margin:10px 0 3px}.card .k:first-child{margin-top:0}
blockquote.said{line-height:1.9}del.x{background:var(--bad-bg);color:var(--bad);text-decoration-thickness:1.5px}
.relay{display:flex;flex-wrap:wrap;gap:4px 22px;font-size:15px;color:var(--mute);padding:10px 0 12px;border-block:1px solid var(--line)}
.relay b{color:var(--ink);font-variant-numeric:tabular-nums}
.vs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.vs>div{border-radius:8px;padding:12px 16px 14px;background:var(--soft)}.vs>div.ours{background:var(--ai-bg)}
.vs ol{margin:4px 0 0;padding-left:1.4em}.vs li{font-size:17px;margin:0 0 4px}.vs li b{font-weight:600}
.seen{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;line-height:1.75;background:var(--soft);border-radius:6px;padding:10px 14px;white-space:pre-wrap}
.seen mark{background:var(--ai-bg);color:var(--ai);border-radius:3px;padding:1px 4px}
.lines{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}
.lines>div{border-top:4px solid var(--ai);padding-top:10px}.lines>div:last-child{border-color:var(--man)}
.lines dl{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 12px;margin:10px 0 8px;padding:0;font-size:15px}
.lines dt{margin:0;padding:0}.lines dd{margin:0;font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}.lines dd.zero{color:var(--mute);font-weight:400}
@media(max-width:1320px){.steps,.flow{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:900px){.lines{grid-template-columns:minmax(0,1fr)}}
@media(max-width:640px){.steps,.flow,.figs{grid-template-columns:repeat(2,minmax(0,1fr))}.two,.how,.vs{grid-template-columns:minmax(0,1fr)}.how{gap:8px}.how .side{display:none}
 .figs div:nth-child(odd){border-left:0;padding-left:0}.msg{max-width:92%}}
"""
# 只影響 Streamlit 外框；不寫進匯出的報告
APP_CSS = """
.block-container{padding-top:3.2rem;max-width:1240px}
[data-testid="stSidebar"] .stButton button,[data-testid="stSidebar"] .stButton button>*{justify-content:flex-start;text-align:left}
[data-testid="stSidebar"] .stButton button>div{width:100%}
[data-testid="stFileUploaderDropzone"] button p{font-size:0}[data-testid="stFileUploaderDropzone"] button p::after{content:"選擇檔案";font-size:15px}
[data-testid="stFileUploaderDropzoneInstructions"] span{font-size:0}[data-testid="stFileUploaderDropzoneInstructions"] span::after{content:"或把檔案拖曳到這裡，單檔上限 200 MB";font-size:14px}
.st-key-decide{border:2px solid #b34700!important;background:#fff}
[class*="st-key-fit-"] [data-testid="stColumn"]:last-child{min-width:max-content;flex-shrink:0}
@media(min-width:641px){[class*="st-key-fit-"] [data-testid="stHorizontalBlock"]{flex-wrap:nowrap}}
.st-key-decide .stButton .stMarkdownEllipsis,.st-key-decide .stButton p{white-space:normal;overflow:visible;text-overflow:clip}
@media(max-width:1320px){.st-key-casedata>[data-testid="stLayoutWrapper"]>[data-testid="stHorizontalBlock"]{flex-direction:column}
 .st-key-casedata>[data-testid="stLayoutWrapper"]>[data-testid="stHorizontalBlock"]>[data-testid="stColumn"]{width:100%!important;flex:1 1 100%!important}}
@media(min-width:901px){[data-testid="stLayoutWrapper"]:has(>.st-key-decide){position:sticky;top:4rem}
 .st-key-decide{max-height:calc(100vh - 5rem);overflow-y:auto;flex-wrap:nowrap}.st-key-decide>*{flex-shrink:0}}
"""


def esc(x: Any) -> str:
    return html.escape(str(x if x is not None else ""))


def show(body: str) -> None:
    st.html(f'<div class="ui">{body}</div>')


def use_style() -> None:
    from .theme import css  # 視覺設計放在 theme.py，覆寫在原本樣式之後

    st.html(f"<style>{CSS}{APP_CSS}{css()}</style>")


def tag(text: str, kind: str = "") -> str:
    return f'<span class="tag {kind}">{esc(text)}</span>'


def when(ts: str, fmt: str = "%m/%d %H:%M") -> str:
    return datetime.fromisoformat(ts).astimezone().strftime(fmt)


def steps(current: int) -> str:
    out = []
    for i, (name, _, _) in enumerate(STAGES):
        state = "done" if i < current else "now" if i == current else ""
        label = "已完成" if i < current else "進行中" if i == current else "尚未開始"
        out.append(f'<div class="step {state}"><b>{i + 1}. {name}</b><span class="h">{label}</span></div>')
    return f'<div class="steps">{"".join(out)}</div>'


def flow() -> str:
    return '<div class="flow">' + "".join(
        f"<div><b>{n}</b><span>{f'{a} Agent' if a else '面試由真人進行，AI 不參與'}</span><em>人：{h}</em></div>" for n, a, h in STAGES
    ) + "</div>"


def turn(who: str, title: str, text: str, kind: str = "") -> str:
    return f'<div class="turn {kind}"><div class="who">{esc(who)}</div><h2>{esc(title)}</h2><p>{esc(text)}</p></div>'


def guide(where: str, title: str, look: str, do: str, after: str) -> str:
    """目前這一步的說明：左邊是步驟與標題，右邊一排 ①②③ 說明看什麼、做什麼、送出後會怎樣。"""
    items = "".join(
        f"<li><b><i>{n}</i>{h}</b><span>{esc(t)}</span></li>"
        for n, h, t in (("1", "先看左邊", look), ("2", "在右邊「你的決定」選擇", do), ("3", "送出後", after))
    )
    return (
        f'<div class="turn guide"><div class="ghead"><div class="who">{esc(where)}</div><h2>{esc(title)}</h2></div>'
        f'<ol class="gsteps">{items}</ol></div>'
    )


def done_note(text: str) -> str:
    return f'<div class="alert fine" role="status">{esc(text)}</div>'


def table(head: list[str], rows: list[list[str]]) -> str:
    """rows 的內容必須是已跳脫的 HTML。"""
    th = "".join(f"<th>{esc(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table class="t"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def bar(value: float, top: float = 100) -> str:
    return f'<div class="bar"><b>{value:g}</b><i><u style="width:{max(0, min(1, value / top)):.0%}"></u></i></div>'


def fit(value: int | None) -> str:
    """以十分為單位顯示：實測同一份履歷重跑會差到 8 分，個位數沒有意義。完整數字保留在匯出的表格。"""
    if value is None:
        return tag("條件不完整，不計分", "man")
    return f'<div class="bar"><b style="white-space:nowrap">約 {round(value, -1):g}</b><i><u style="width:{max(0, min(1, value / 100)):.0%}"></u></i></div>'


def score(value: int | None) -> str:
    if value is None:
        return tag("證據不足，不評分")
    cells = "".join(f'<i class="{"on" if i < value else ""}"></i>' for i in range(5))
    return f'<span style="white-space:nowrap"><span class="seg" aria-hidden="true">{cells}</span> <b>{value}</b> / 5</span>'


def runs_note(runs: list[int | None]) -> str:
    """AI 重複評分的結果。不一致的項目最需要人對照原句。"""
    if len(runs) < 2:
        return ""
    shown = "、".join("不評分" if r is None else str(r) for r in runs)
    if len(set(runs)) == 1:
        return f'<span class="mute" style="white-space:nowrap">AI 評了 {len(runs)} 次，結果相同</span>'
    return tag(f"AI 評了 {len(runs)} 次，結果不同：{shown}", "man")


def concern_marks(ev: dict[str, Any]) -> dict[str, str]:
    """哪些分數引用了有合規疑慮的那段話。{職能編號: 標示文字}；已釐清或判定為誤判的不標。"""
    out: dict[str, str] = {}
    for c in ev.get("concerns", []):
        if c["status"] in ("cleared", "dismissed"):
            continue
        for s in ev["scores"]:
            if s["score"] is not None and any(e["turn_id"] == c["turn_id"] for e in s["evidence"]):
                if c["status"] == "confirmed" or s["competency_id"] not in out:
                    out[s["competency_id"]] = "證據含已確認的合規疑慮" if c["status"] == "confirmed" else "證據含待處理的合規疑慮"
    return out


def quote(text: str, source: str = "") -> str:
    src = f'<span class="src">{esc(source)}</span>' if source else ""
    return f'<blockquote class="q">「{esc(text.strip().removeprefix("- "))}」{src}</blockquote>'


def turn_label(turn_id: str | None) -> str:
    """逐字稿編號 T4 → 第 4 句（T 是 turn，第幾句發言）；其他格式原樣顯示。"""
    m = re.fullmatch(r"T(\d+)", str(turn_id or ""))
    return f"第 {m.group(1)} 句" if m else str(turn_id or "")


def plain_turns(text: str) -> str:
    """AI 寫的說明裡出現的 T10 這類編號，也換成「第 10 句」。"""
    return re.sub(r"\bT(\d+)\b", r"第 \1 句", text)


def context(turn_id: str | None, text: str, rec: dict[str, Any] | None) -> str:
    """展開後看到面試官問了什麼、候選人完整怎麼回答，避免只憑一句話下判斷。"""
    if not rec or not turn_id:
        return ""
    turns = [t for t in rec["turns"] if t["id"] not in rec["unusable_turn_ids"]]
    ids = [t["id"] for t in turns]
    if turn_id not in ids:
        return ""
    pair = next((p for p in rec["pairs"] if turn_id in p["answer_turn_ids"]), None)
    near = {*pair["question_turn_ids"], *pair["answer_turn_ids"]} if pair else {ids[max(0, ids.index(turn_id) - 1)], turn_id}

    def body(t: dict[str, Any]) -> str:
        if t["id"] != turn_id or text not in t["text"]:
            return esc(t["text"])
        a, b = t["text"].split(text, 1)
        return f"{esc(a)}<mark>{esc(text)}</mark>{esc(b)}"

    said = "".join(f'<div class="said"><b>{SPEAKER[t["speaker"]]}・{esc(turn_label(t["id"]))}</b>{body(t)}</div>' for t in turns if t["id"] in near)
    return f'<details class="ctx"><summary>看前後文</summary>{said}</details>'


def mini_steps(current: int) -> str:
    return '<div class="mini" aria-hidden="true">' + "".join(
        f'<i class="{"done" if i < current else "now" if i == current else ""}"></i>' for i in range(len(STAGES))
    ) + "</div>"


def bullets(items: list[str], empty: str) -> str:
    return "<ul>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>" if items else f'<p class="mute">{empty}</p>'


def status_tag(status: str) -> str:
    return tag(STATUS[status], {"matched": "ok", "partial": "ai"}.get(status, ""))


# ── 各種產出 ──────────────────────────────────────────────────────────
def jd_summary(jd: dict[str, Any]) -> str:
    years = f"{jd['min_years']:g} 年以上" if jd["min_years"] is not None else tag("未指定", "man")
    rows, last = [], None
    for label, kind, key in (("必要", "ai", "required_skills"), ("加分", "", "preferred_skills")):
        for s in jd[key]:
            # 多項技能出自同一句時，只在第一次完整列出，後面寫「同上」，避免整欄重複
            same = s["source_quote"] == last
            quote_cell = '<span class="mute">同上</span>' if same else f'<span class="mute">{esc(s["source_quote"])}</span>'
            rows.append([esc(s["name"]), tag(label, kind), quote_cell])
            last = s["source_quote"]
    warn = "".join(f'<div class="alert note">{esc(w)}</div>' for w in jd["warnings"])
    return (
        f'{warn}<dl class="jd-meta"><dt>職缺摘要</dt><dd>{esc(jd["summary"])}</dd><dt>最低年資</dt><dd>{years}</dd></dl>'
        + '<div class="jd-skills">' + table(["技能", "條件", "HR 原句"], rows) + "</div>"
    )


def rubric(c: dict[str, Any]) -> str:
    levels = [[f'<span style="white-space:nowrap">{r["score"]} 分</span>', esc(r["description"])] for r in c["rubric"]]
    return f'<p class="mute">{esc(c["description"])}</p>' + table(["分數", "可觀察的行為"], levels)


def skill_matrix(reports: dict[str, dict[str, Any]]) -> str:
    """一列一項技能、一欄一位候選人，方便橫向比較。"""
    people = list(reports)
    rows = [["<b>履歷適配度</b>", "", *(fit(reports[c]["fit_score"]) for c in people)]]
    years = [reports[c]["years_experience"] for c in people]
    rows.append(["相關年資", tag("不計分"), *(f"約 {y:g} 年" if y is not None else "未說明" for y in years)])
    for m in reports[people[0]]["skill_matches"]:
        cells = []
        for c in people:
            hit = next((x for x in reports[c]["skill_matches"] if x["skill"] == m["skill"]), None)
            cells.append(status_tag(hit["status"]) if hit else "")
        rows.append([esc(m["skill"]), tag("必要", "ai") if m["required"] else tag("加分"), *cells])
    return table(["項目", "條件", *people], rows)


def screening(r: dict[str, Any]) -> str:
    """履歷分析：優勢（附履歷原句）與缺口兩張並排卡片。"""
    flags = "".join(f'<div class="alert"><b>安全標記</b>　{esc(f)}</div>' for f in r["security_flags"])
    good = "".join(
        f'<li><p>{esc(s["text"])}</p>'
        + (f'<span class="qt">「{esc(s["evidence_quote"].strip().lstrip("•·・-*▪ ").strip())}」</span>' if s["evidence_quote"] else "")
        + "</li>"
        for s in r["strengths"]
    )
    gaps = "".join(f"<li><p>{esc(g)}</p></li>" for g in r["gaps"] + r["missing_info"])

    def col(kind: str, icon: str, title: str, items: str, n: int, empty: str) -> str:
        body = f'<ul class="scr-list">{items}</ul>' if items else f'<p class="mute">{empty}</p>'
        return f'<section class="scr-col {kind}"><header><span class="ico">{icon}</span>{title}<em>{n}</em></header>{body}</section>'

    return flags + '<div class="scr">' + col("good", "✓", "優勢", good, len(r["strengths"]), "沒有可佐證的項目") + col(
        "gap", "!", "缺口與待確認", gaps, len(r["gaps"]) + len(r["missing_info"]), "沒有待確認事項"
    ) + "</div>"


def skill_evidence(r: dict[str, Any]) -> str:
    rows = [[esc(m["skill"]), status_tag(m["status"]), esc(m["evidence_quote"])] for m in r["skill_matches"]]
    return table(["技能", "狀態", "履歷原句"], rows)


def question(q: dict[str, Any], names: dict[str, str]) -> str:
    tags = tag(Q_TYPE[q["type"]], "ai") + "".join(tag(names.get(k, k)) for k in q["competency_ids"])
    return (
        f'<div class="comp"><header><b>{esc(q["id"])}</b><span class="tags">{tags}</span></header><p>{esc(q["question"])}</p>'
        f'<div class="note"><b>為什麼問</b>　{esc(q["purpose"])}</div>'
        f'<div class="note"><b>追問</b>　{esc("／".join(q["follow_ups"]))}</div>'
        f'<div class="note"><b>怎麼評分</b>　{esc(q["scoring_guide"])}</div></div>'
    )


def chat(rec: dict[str, Any], confirmed: bool = False) -> str:
    """confirmed：面試官已處理完轉錄疑慮，不再以警示樣式呈現。"""
    doubts: dict[str, list[str]] = {}
    for d in rec["doubts"]:
        doubts.setdefault(d["turn_id"], []).append(d["reason"])
    where = {t: f"對應 {p['question_id']}" if p["question_id"] else "題庫外" for p in rec["pairs"] for t in p["question_turn_ids"] + p["answer_turn_ids"]}
    out = []
    for t in rec["turns"]:
        skip = t["id"] in rec["unusable_turn_ids"]
        meta = [turn_label(t["id"]), SPEAKER[t["speaker"]], *([where[t["id"]]] if t["id"] in where else [])]
        why = "不採用" if skip else "、".join(doubts.get(t["id"], []))
        if why and confirmed and not skip:
            meta, why = [*meta, "已由面試官確認"], ""
        warn = f' <span class="w">{esc(why)}</span>' if why else ""
        cls = f"{t['speaker']} {'skip' if skip else 'flag' if why else ''}"
        out.append(f'<div class="msg {cls}"><small>{esc("・".join(meta))}{warn}</small>{esc(t["text"])}</div>')
    return f'<div class="chat">{"".join(out)}</div>'


CONCERN = {"confirmed": "確認有疑慮", "cleared": "追問後已釐清", "dismissed": "AI 誤判，不採用"}


def concerns(ev: dict[str, Any], rec: dict[str, Any] | None = None) -> str:
    """與分數分開顯示，避免被平均分數蓋過。"""
    if "concerns" not in ev:
        return '<p class="mute">這份評估產生時，還沒有合規疑慮檢查。</p>'
    if not ev["concerns"]:
        return '<p class="mute">合規疑慮：這次面試沒有發現需要追問的做法。這不代表沒有問題，只代表面試中沒有提到。</p>'
    cards = "".join(
        f'<div class="alert concern"><b>合規疑慮 {i}</b>　'
        + (tag(CONCERN[c["status"]], "man" if c["status"] == "confirmed" else "") if c["status"] else "")
        + quote(c["quote"], f"面試{turn_label(c['turn_id'])}") + context(c["turn_id"], c["quote"], rec)
        + f'<div class="note"><b>為什麼要留意</b>　{esc(c["reason"])}</div><div class="note"><b>可以追問</b>　{esc(c["follow_up"])}</div>'
        + (f'<div class="note"><b>處理說明</b>　{esc(c["note"])}</div>' if c["note"] else "")
        + "</div>"
        for i, c in enumerate(ev["concerns"], 1)
    )
    return cards + '<p class="mute" style="margin-bottom:16px">這是 AI 依候選人自己的說法提出的提示，不是違規的認定，也沒有計入分數。</p>'


def concern_row(evs: dict[str, dict[str, Any]]) -> list[str]:
    def cell(ev: dict[str, Any]) -> str:
        n = sum(c["status"] == "confirmed" for c in ev.get("concerns", []))
        return tag(f"已確認 {n} 項", "man") if n else '<span class="mute">無已確認項目</span>'

    return ["<b>合規疑慮</b>", "不計分", *(cell(ev) for ev in evs.values())]


def evaluation(ev: dict[str, Any], jd: dict[str, Any], rec: dict[str, Any] | None = None, blind: bool = False) -> str:
    """每項職能一張精簡卡片：先原句、再優勢與缺口、最後分數。blind：只給證據，不顯示 AI 的分數與評語。"""
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    marks = concern_marks(ev)
    out = []
    for s in ev["scores"]:
        quotes = "".join(
            f'<li><span class="qt">「{esc(e["quote"].strip().removeprefix("- "))}」</span>'
            f'<div class="meta"><span>{"面試" + esc(turn_label(e["turn_id"])) if e["turn_id"] else "履歷"}</span>{context(e["turn_id"], e["quote"], rec)}</div></li>'
            for e in s["evidence"]
        )
        n = len(s["evidence"])
        head = f'<header><b>{esc(names[s["competency_id"]])}</b><span class="cnt">{n} 則原句</span></header>'
        body = f'<ul class="evq">{quotes}</ul>' if quotes else '<p class="mute">沒有找到相關的回答</p>'
        if blind:
            out.append(f'<section class="evc">{head}{body}</section>')
            continue
        notes = "".join(
            f'<div class="evn"><span class="k {cls}">{k}</span><p>{esc(plain_turns(s[f]))}</p></div>'
            for k, f, cls in (("優勢", "strengths", "good"), ("缺口", "gaps", "gap"), ("不確定處", "uncertainty", "")) if s[f]
        )
        foot = (
            f'<footer>{score(s["score"])}<span class="runs">{runs_note(s.get("runs") or [])}'
            + (tag(marks[s["competency_id"]], "bad") if s["competency_id"] in marks else "") + "</span></footer>"
        )
        out.append(f'<section class="evc">{head}{body}{notes}{foot}</section>')
    return concerns(ev, rec) + "".join(out)


def own_vs_ai(own: dict[str, int | None], ev: dict[str, Any], jd: dict[str, Any]) -> str:
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    rows = []
    for s in ev["scores"]:
        a, b = own[s["competency_id"]], s["score"]
        if (a is None) != (b is None):
            gap = tag("一方認為證據不足", "man")
        elif a is None or a == b:
            gap = tag("相同", "ok")
        else:
            gap = tag(f"差 {abs(a - b)} 分", "man" if abs(a - b) >= 2 else "")
        rows.append([esc(names[s["competency_id"]]), score(a), score(b), gap])
    return table(["職能", "你的評分", "AI 的評分", "差距"], rows)


def score_matrix(evs: dict[str, dict[str, Any]], jd: dict[str, Any]) -> str:
    people = list(evs)
    got = {c: {s["competency_id"]: s for s in evs[c]["scores"]} for c in people}
    marks = {c: concern_marks(evs[c]) for c in people}

    def cell(p: str, k: str) -> str:
        s = got[p].get(k) or {}
        runs = [r for r in s.get("runs") or [] if r is not None]
        spread = f'<div class="mute">各次 {min(runs)} 到 {max(runs)} 分</div>' if len(set(s.get("runs") or [])) > 1 and runs else ""
        mark = f'<div>{tag(marks[p][k], "bad")}</div>' if k in marks[p] else ""
        return score(s.get("score")) + spread + mark

    rows = [[esc(c["name"]), f"{c['weight']:.0%}", *(cell(p, c["id"]) for p in people)] for c in jd["competencies"]]
    return table(["職能", "權重", *people], [concern_row(evs), *rows])


def ranking(report: dict[str, Any], decisions: dict[str, Any] | None = None) -> str:
    rows = []
    for r in report["ranking"]:
        weighted = f"<span style='white-space:nowrap'>{r['weighted_score']:.1f} / 5</span>" if r["weighted_score"] is not None else "證據不足"
        row = [
            f"<b>{esc(r['candidate_id'])}</b>", f"{r['evidence_coverage']:.0%}", fit(r["fit_score"]), weighted,
            str(r["suggested_order"] or "不排序"),
            f'<div style="min-width:13em">{esc("；".join(r["notes"]))}</div>' if r["notes"] else '<span class="mute">無</span>',
        ]
        if decisions:
            d = decisions[r["candidate_id"]]
            kind = {"hire": "ok", "hold": "man", "reject": ""}[d["decision"]]
            row.insert(1, f"{tag(DECISION[d['decision']], kind)}<br><span class='mute'>{esc(d['reason'])}</span>")
        rows.append(row)
    head = ["候選人", *(["HR 決定"] if decisions else []), "證據涵蓋率", "履歷適配度", "加權分數", "建議順序", "提醒"]
    return table(head, rows)


def result_cards(report: dict[str, Any], decisions: dict[str, Any] | None = None) -> str:
    """畫面用的結果：每位候選人一張卡。左邊是決定與理由，右邊四個靠右對齊的數字；提醒放在最下面一行。"""
    kinds = {"hire": "ok", "hold": "man", "reject": "bad"}
    rows = sorted(report["ranking"], key=lambda r: (r["suggested_order"] is None, r["suggested_order"] or 0))
    out = []
    for r in rows:
        cid = r["candidate_id"]
        d = (decisions or {}).get(cid)
        who = f'<b class="cid">{esc(cid)}</b>' + (tag(DECISION[d["decision"]], kinds[d["decision"]]) if d else "")
        why = f'<p class="why">{esc(d["reason"])}</p>' if d and d.get("reason") else ""
        weighted = f"{r['weighted_score']:.1f}<small> / 5</small>" if r["weighted_score"] is not None else '<span class="na">證據不足</span>'
        fit_v = '<span class="na">條件不完整</span>' if r["fit_score"] is None else f"約 {round(r['fit_score'], -1):g}"  # 和 fit() 一樣只顯示到十位
        stats = (
            ("建議順序", str(r["suggested_order"]) if r["suggested_order"] else '<span class="na">不排序</span>'),
            ("加權分數", weighted), ("履歷適配度", fit_v), ("證據涵蓋率", f"{r['evidence_coverage']:.0%}"),
        )
        nums = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in stats)
        note = f'<p class="note">{esc("；".join(r["notes"]))}</p>' if r["notes"] else ""
        out.append(f'<article class="res"><div class="res-main"><div class="res-who">{who}{why}</div><dl class="res-m">{nums}</dl></div>{note}</article>')
    return '<div class="res-list">' + "".join(out) + "</div>"


GATE_NAME = {
    "clarify_jd": "補充職缺資訊", "gate_jd": "核准職缺", "gate_screening": "決定面試名單", "gate_plan": "確認題庫",
    "interview": "提供面試內容", "gate_record": "確認面試紀錄", "gate_evaluation": "覆核評估", "gate_final": "做出最終決策",
    "escalation": "處理例外",
}
UNIT = {"jd": "職缺", "screening": "履歷分析", "plan": "題庫", "record": "面試紀錄", "evaluation": "評估", "final": "報告"}


def event_text(r: dict[str, Any]) -> tuple[str, str] | None:
    """稽核事件 → (樣式, 說明)；內部路由不顯示。"""
    kind, _, cid = r["unit"].partition(":")
    what = UNIT.get(kind, r["unit"]) + (f" {cid}" if cid.startswith("C") else "")
    e = r["event"]
    if e == "agent_run":
        failed = "error" in r["payload"].get("result", {})
        verb, secs = "執行失敗" if failed else "完成", r["payload"].get("seconds", 0)
        return "bad" if failed else "", f"{AGENT.get(r['actor'], r['actor'])} {verb}{what}" + (f"（{secs:.0f} 秒）" if secs >= 1 else "")
    return {
        "accepted": ("", f"Coordinator 檢查通過：{what}"), "returned_for_rework": ("bad", f"Coordinator 退回重做：{what}"),
        "concern_dropped": ("bad", f"移除沒有根據的合規疑慮：{what}"), "marked_uncertain": ("bad", f"無法佐證的分數改標為不確定：{what}"), "review_opened": ("man", f"收到候選人 {cid} 的意見"), "review_closed": ("man", f"HR 回覆候選人 {cid} 的意見"),
        "escalated_to_hr": ("bad", f"超過重試上限，轉交 HR：{what}"),
        "quality_review_failed": ("bad", f"品質檢查未能執行：{what}"), "report_compiled": ("", "Coordinator 彙整評估報告"),
        "human_decision": ("man", f"{r['actor']}：{GATE_NAME.get(r['unit'], r['unit'])}"),
    }.get(e)


def timeline(rows: list[dict[str, Any]]) -> str:
    items = [(r, t) for r in rows if (t := event_text(r))]
    return '<ul class="log">' + "".join(
        f'<li class="{k}"><time>{when(r["ts"], "%H:%M")}</time><i></i><span>{esc(t)}</span></li>' for r, (k, t) in items
    ) + "</ul>"


A2A_STATE = {
    "submitted": "已送出", "working": "處理中", "input_required": "等待補充", "completed": "完成",
    "failed": "失敗", "canceled": "已取消", "rejected": "已拒絕",
}


def protocol_log(rows: list[dict[str, Any]]) -> str:
    """每次委派的 A2A Task 狀態與用過的 MCP 工具；本機執行的項目照實標示。"""
    body = []
    for r in rows:
        if r["event"] != "agent_run":
            continue
        result = r["payload"].get("result", {})
        a2a, tools = result.get("a2a"), result.get("tools")
        kind, _, cid = r["unit"].partition(":")
        if a2a:
            states = " → ".join(A2A_STATE.get(s, s) for s in a2a["states"])
            task = f'{esc(states)}<div class="mute">{esc(a2a["task_id"][:8])}</div>'
        elif "error" in result:
            task = tag("執行失敗", "man")
        else:
            task = tag("同一程式內執行")
        servers: dict[str, list[str]] = {}
        for t in tools or []:
            names = servers.setdefault(t["server"] if t["via"] == "mcp" else "程式直接呼叫", [])
            if t["tool"] not in names:
                names.append(t["tool"])
        used = "".join(f"<div>{tag(s, 'ai' if s.startswith('mcp-') else '')} {esc('、'.join(n))}</div>" for s, n in servers.items())
        what = UNIT.get(kind, kind) + (f" {cid}" if cid.startswith("C") else "")
        body.append([esc(AGENT.get(r["actor"], r["actor"])), esc(what), task, used or '<span class="mute">無紀錄</span>'])
    return table(["Agent", "任務", "A2A Task", "使用的工具"], body)
