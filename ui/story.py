"""案件摘要與控制測試的畫面。資料由 recruitment/story.py 與 drills.py 整理，這裡只負責呈現。"""
from __future__ import annotations

import re
from typing import Any

from . import components as ui
from .components import esc, tag


def _card(n: int, title: str, lead: str, body: str) -> str:
    return (
        f'<section class="card" id="sum-{n}"><header><span class="n">{n}</span><h3>{esc(title)}</h3></header>'
        f'<p class="lead">{lead}</p><div class="card-body">{body}</div></section>'
    )


TOC = ((1, "職缺"), (2, "履歷"), (3, "面試"), (4, "評估"), (5, "三道檢查"))


def toc(shown: list[int]) -> str:
    """摘要的目錄：點了跳到那張卡。"""
    return '<nav class="toc">' + "".join(f'<a href="#sum-{n}"><i>{n}</i>{t}</a>' for n, t in TOC if n in shown) + "</nav>"


def relay(r: dict[str, Any]) -> str:
    runs = sum(a["runs"] for a in r["agents"].values())
    secs = f"{r['seconds']:.1f}" if r["seconds"] < 10 else f"{r['seconds']:.0f}"
    agents = sum(a["runs"] > 0 for a in r["agents"].values())
    stats = (
        (f"{runs}", "次", f"{agents} 個 Agent 執行"), (f"{r['checked']}", "份", f"Coordinator 檢查，退回 {r['returned']} 次"),
        (f"{r['decisions']}", "個", "人做的決定"), (secs, "秒", "AI 共花的時間"),
    )
    return '<div class="kpis">' + "".join(f"<div><b>{v}<small>{u}</small></b><span>{esc(t)}</span></div>" for v, u, t in stats) + "</div>"


def request(s: dict[str, Any]) -> str:
    """HR 的原話和整理後的職缺並排，被排除的句子直接劃掉。"""
    jd, marks = s["jd"], s["request"]
    cut = [m for m in marks if m["categories"]]
    said = "".join(
        f'<del class="x">{esc(m["text"])}</del> {tag("、".join(m["categories"]), "bad")}<br>' if m["categories"] else f'{esc(m["text"])}<br>'
        for m in marks
    )
    lead = (
        f"HR 的原話有 <b>{len(cut)}</b> 句涉及{esc('、'.join(dict.fromkeys(c for m in cut for c in m['categories'])))}，系統沒有把它列入職缺條件。"
        if cut else "HR 的原話沒有需要排除的條件。"
    )
    chips = lambda key, kind: "".join(tag(x["name"], kind) for x in jd[key]) or '<span class="mute">無</span>'  # noqa: E731
    years = f"{jd['min_years']:g} 年以上" if jd["min_years"] is not None else "未指定"
    after = (
        f'<p class="k">必要技能</p><div class="tags">{chips("required_skills", "ai")}</div>'
        f'<p class="k">加分技能</p><div class="tags">{chips("preferred_skills", "")}</div>'
        f'<p class="k">最低年資</p><p>{years}</p>'
        f'<p class="k">評分用的職能</p><p>{esc("、".join(c["name"] for c in jd["competencies"]))}</p>'
    )
    body = f'<div class="two"><div><h4>HR 的原話</h4><blockquote class="q said">{said}</blockquote></div><div><h4>整理後的職缺</h4>{after}</div></div>'
    return _card(1, "職缺：AI 不會照單全收", lead + "每項技能都要對得上 HR 的原句，AI 不能自己加條件。", body)


def _seen(lines: list[str]) -> str:
    text = esc("\n".join(lines))
    return '<div class="seen">' + re.sub(r"\[已遮蔽:([^\]]+)\]", r"<mark>已遮蔽：\1</mark>", text) + "</div>"


def resumes(s: dict[str, Any]) -> str:
    rows, masked = [], sum(sum(r["redactions"].values()) for r in s["screening"])
    for r in s["screening"]:
        hid = "".join(tag(f"{k} {v}" if v > 1 else k, "ai") for k, v in r["redactions"].items()) or '<span class="mute">無</span>'
        flags = "<br>".join(tag(f, "bad") for f in r["flags"]) or '<span class="mute">無</span>'
        rows.append([f"<b>{esc(r['candidate_id'])}</b>", f'<div class="tags">{hid}</div>', flags, ui.fit(r["fit"]), f"{r['unmentioned']} 項"])
    flagged = [r["candidate_id"] for r in s["screening"] if r["flags"]]
    lead = f"交給 AI 的是遮蔽後的文字，這個案件共遮蔽 <b>{masked}</b> 項個資。"
    lead += f"{esc('、'.join(flagged))} 的履歷藏有肉眼看不到的文字，已在 AI 讀到之前移除。" if flagged else ""
    first = s["screening"][0]
    body = (
        ui.table(["候選人", "遮蔽的個資", "安全標記", "履歷適配度", "履歷沒寫到"], rows)
        + '<p class="mute" style="margin:6px 0 14px">沒寫到的技能只標成「未提及」，不會當成不具備。AI 不能自動淘汰任何人。</p>'
        + f'<details class="more"><summary>展開看 AI 實際看到的 {esc(first["candidate_id"])} 履歷（開頭）</summary>{_seen(first["seen"])}</details>'
    )
    return _card(2, "履歷：AI 不知道候選人是誰", lead, body)


def interviews(s: dict[str, Any]) -> str:
    rows = []
    for r in s["interviews"]:
        asked_for = f"{r['questions']} 題" + (f"，其中 {r['tailored']} 題針對履歷缺口" if r["tailored"] else "，履歷沒有需要另外釐清的缺口")
        if not r["recorded"]:
            rows.append([f"<b>{esc(r['candidate_id'])}</b>", asked_for, *['<span class="mute">尚未面試</span>'] * 3])
            continue
        miss = tag("、".join(r["uncovered"]), "man") if r["uncovered"] else '<span class="mute">無</span>'
        asked = tag(f"{r['flagged']} 則", "bad") if r["flagged"] else '<span class="mute">無</span>'
        rows.append([
            f"<b>{esc(r['candidate_id'])}</b>", asked_for, miss, asked,
            f"{r['doubts']} 段" if r["doubts"] else '<span class="mute">無</span>',
        ])
    body = ui.table(["候選人", "面試題目", "沒問到的職能", "與職務無關的提問", "請人確認的段落"], rows)
    return _card(3, "面試：真人面試，AI 只整理", "題目依每個人的履歷缺口設計。面試後，系統會檢查有沒有職能漏問、面試官有沒有問到不該問的。", body)


def verdict(s: dict[str, Any], decisions: dict[str, Any] | None = None) -> str:
    """只看分數的排序，和加上合規檢查之後的順序並排。decisions：人做的最終決定，有的話一併列出。"""
    c = s["compare"]
    rows, flagged = c["rows"], c["flagged"]
    top = rows[0]
    if not flagged:
        lead = "這次面試沒有發現需要追問的做法，建議順序和分數一致。分數相差不到 1 分時不代表高下。"
    elif c["top_is_flagged"] and top["confirmed"]:
        lead = f"只看分數，<b>{esc(top['candidate_id'])}</b> 排第一。但他有 <b>{top['confirmed']}</b> 項經人確認的合規疑慮，所以不列入建議順序。"
    elif c["top_is_flagged"]:
        lead = f"只看分數，<b>{esc(top['candidate_id'])}</b> 排第一。但 AI 在他的面試回答裡標出 <b>{top['pending']}</b> 項需要追問的做法，要由人逐項處理。"
    else:
        who = "、".join(r["candidate_id"] for r in flagged)
        n = sum(r["confirmed"] + r["pending"] for r in flagged)
        near = "前兩名的平均分相差不到 1 分，只看平均看不出問題。但 " if c["close"] and flagged[0] in rows[:2] else ""
        lead = f"{near}<b>{esc(who)}</b> 的面試回答裡有 <b>{n}</b> 項需要追問的做法，系統單獨標出來，不讓它被平均掉。"

    score = lambda r: f"{r['score']:.1f} / 5" if r["score"] is not None else "證據不足"  # noqa: E731
    plain = "".join(f"<li><b>{esc(r['candidate_id'])}</b>　{score(r)}</li>" for r in rows)
    ours = "".join(
        f"<li><b>{esc(r['candidate_id'])}</b>　{score(r)}" + (f"　{tag(f'{r['pending']} 項疑慮待處理', 'man')}" if r["pending"] else "") + "</li>"
        for r in rows if r["order"]
    )
    ours = f"<ol>{ours}</ol>" if ours else ""
    linked = "".join(
        f'<p style="margin-top:8px"><b>{esc(r["candidate_id"])}</b>　引用這些話的分數：{esc("、".join(f"{n} {v} 分" for n, v in r["linked"]))}</p>'
        for r in flagged if r["linked"]
    )
    out = "".join(f'<p style="margin-top:6px"><b>{esc(r["candidate_id"])}</b>　不列入順序　{tag(f"{r['confirmed']} 項已確認的疑慮", "bad")}</p>' for r in rows if not r["order"])
    body = (
        f'<div class="vs"><div><h4>只看平均分</h4><ol>{plain}</ol></div>'
        f'<div class="ours"><h4>加上合規檢查</h4>{ours}{out}{linked}</div></div>'
    )
    if decisions:
        kind = {"hire": "ok", "hold": "man", "reject": ""}
        made = "　".join(f"<b>{esc(c)}</b> {tag(ui.DECISION[d['decision']], kind[d['decision']])}" for c, d in decisions.items())
        body += f'<p style="margin-top:12px"><b>最後由人決定</b>　{made}</p>'
    label = {None: ("待處理", "man"), "confirmed": ("人已確認", "bad"), "cleared": ("追問後已釐清", "ok"), "dismissed": ("AI 誤判", "")}
    for r in flagged:
        for x in r["concerns"]:
            if x["status"] in (None, "confirmed"):
                body += (
                    f'<div class="alert concern" style="margin-top:12px"><b>{esc(r["candidate_id"])} 說</b>　{tag(*label[x["status"]])}'
                    + ui.quote(x["quote"], f"面試{ui.turn_label(x['turn_id'])}") + ui.context(x["turn_id"], x["quote"], r["record"])
                    + f'<div class="note"><b>為什麼要留意</b>　{esc(x["reason"])}</div></div>'
                )
    quotes, scored = sum(r["quotes"] for r in rows), sum(r["scored"] for r in rows)
    body += f'<p class="mute" style="margin-top:12px">{scored} 個分數共附 {quotes} 則原句，全部由程式逐字核對；找不到原句的分數不會保留。疑慮一經確認，引用同一段話的分數必須重新檢查。</p>'
    return _card(4, "評估：平均分蓋不過合規疑慮", lead, body)


def defenses(s: dict[str, Any]) -> str:
    cols = []
    for d in s["defenses"]:
        items = "".join(f'<dt>{esc(k)}</dt><dd class="{"" if v else "zero"}">{v} {u}</dd>' for k, v, u in d["items"])
        notes = "".join(f'<p class="mute">{esc(n)}</p>' for n in d.get("notes", []))
        cols.append(f'<div><h4>{d["name"]}　{esc(d["who"])}</h4><p class="mute">{esc(d["what"])}</p><dl>{items}</dl>{notes}</div>')
    lead = "借用金融業「三道防線」的分工：做事的自己先查，獨立的一方再查，最後由人負責並留下紀錄。下面是這個案件裡，每一道實際擋下的東西。"
    return _card(5, "三道檢查：誰擋下了什麼", lead, f'<div class="lines">{"".join(cols)}</div>')


def drills(run: dict[str, Any]) -> str:
    rows = []
    for r in run["results"]:
        detail = "".join(f"<div>{esc(d)}</div>" for d in r["detail"])
        rows.append([
            tag("擋下了", "ok") if r["passed"] else tag("沒擋下", "bad"), f"<b>{esc(r['title'])}</b><div class='mute'>應該：{esc(r['expect'])}</div>",
            f'<div class="mute" style="min-width:16em">{detail}</div>',
        ])
    return ui.table(["結果", "故意製造的狀況", "系統實際的反應（取自稽核日誌）"], rows)
