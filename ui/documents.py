"""可下載的文件：評估報告、面試題本、候選人告知書、給候選人的結果說明、匯出表格。"""
from __future__ import annotations

import csv
import io
from typing import Any

from recruitment.coordinator import JD

from . import components as ui
from .components import esc


def _page(title: str, body: str, extra: str = "") -> str:
    return f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{esc(title)}</title><style>{ui.CSS}
body{{font-family:'PingFang TC','Microsoft JhengHei','Noto Sans TC',sans-serif;max-width:960px;margin:0 auto;padding:32px 20px}}
h1{{font-size:30px;line-height:1.3;margin:0 0 4px}}h2{{font-size:21px;margin:32px 0 12px}}{extra}
@media print{{.comp,tr,.box{{break-inside:avoid}}body{{padding:0}}}}
</style></head><body class="ui">{body}</body></html>"""


def report(case_id: str, state: dict[str, Any], decisions: dict[str, Any], model: str) -> str:
    """可列印、可離線開啟的單檔報告；內容只含去識別化資料。"""
    art, jd = state["artifacts"], state["artifacts"][JD]
    evs = {c: art[f"evaluation:{c}"] for c in decisions}
    parts = [f"<section><h2>{esc(c)}</h2>{ui.evaluation(evs[c], jd)}</section>" for c in decisions]
    final = art["final:case"]
    return _page(
        f"{jd['title']}評估報告",
        f"""<h1>{esc(jd['title'])}</h1><p class="mute">評估報告　{esc(case_id)}　模型：{esc(model)}</p>
<h2>決策與建議順序</h2>{ui.ranking(final, decisions)}<p class="mute" style="margin-top:10px">{esc(final['disclaimer'])}</p>
<h2>職能評分比較</h2>{ui.score_matrix(evs, jd)}{''.join(parts)}""",
    )


def interview_kit(cid: str, plan: dict[str, Any], jd: dict[str, Any]) -> str:
    """面試官帶進面試的題本：題目、追問、評分標準與筆記欄。"""
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    questions = "".join(f'<div class="box">{ui.question(q, names)}<div class="lines">筆記</div></div>' for q in plan["questions"])
    rubrics = "".join(
        f'<div class="box"><h3>{esc(c["name"])}（權重 {c["weight"]:.0%}）</h3>{ui.rubric(c)}'
        '<p class="pick">我的評分　□ 1　□ 2　□ 3　□ 4　□ 5　□ 證據不足</p></div>'
        for c in jd["competencies"]
    )
    return _page(
        f"{cid} 面試題本",
        f"""<h1>{esc(jd['title'])}面試題本</h1><p class="mute">候選人 {esc(cid)}　面試日期＿＿＿＿＿＿　面試官＿＿＿＿＿＿</p>
<h2>開始前</h2><ul><li>告知候選人：面試會錄音，由 AI 協助整理內容與評分建議，錄用由人決定。</li>
<li>候選人不同意時，不要錄音，也不要把內容交給系統處理。</li><li>不詢問年齡、婚育、宗教、政黨等與工作無關的事。</li></ul>
<h2>題目</h2>{questions}<h2>評分標準</h2><p>請先寫下自己的評分，再看系統的建議。</p>{rubrics}""",
        ".lines{border:1px solid var(--line);border-radius:6px;min-height:110px;padding:6px 10px;color:var(--mute);font-size:13px;margin-bottom:18px}"
        "h3{font-size:17px;margin:18px 0 4px}.pick{margin:8px 0 18px!important;font-size:16px}",
    )


def notice(title: str) -> str:
    """面試前交給候選人的告知書範本；公司資料需由 HR 填寫。"""
    return _page(
        "AI 輔助招募告知書",
        f"""<h1>AI 輔助招募告知書</h1><p class="mute">應徵職務：{esc(title)}</p>
<div class="alert note" style="margin-top:14px">範本：請填寫底線處，並由公司法務或個資窗口確認後再使用。</div>
<h2>AI 會做什麼</h2><ul><li>整理你的履歷，對照這份職缺需要的技能。</li><li>準備面試題目。</li>
<li>把面試內容整理成文字，列出與工作能力有關的原句，並提出評分建議。</li></ul>
<h2>AI 不會做什麼</h2><ul><li>不會代替真人面試你。</li><li>不會自動淘汰你，也不會決定是否錄用。每個決定都由人確認並寫下理由。</li></ul>
<h2>你的資料</h2><ul><li>姓名、年齡、性別、畢業學校等資訊，會先以程式遮蔽再交給 AI；遮蔽不保證完全沒有遺漏。</li>
<li>遮蔽後的內容可能傳送到外部的 AI 服務：＿＿＿＿＿＿（服務名稱與所在地）。</li>
<li>資料保存到＿＿＿＿＿＿為止，之後刪除。為了能夠查證，去識別化的處理紀錄會另外保留到＿＿＿＿＿＿。</li></ul>
<h2>你可以要求</h2><ul><li>不同意錄音或 AI 整理，改用其他方式進行：＿＿＿＿＿＿。</li>
<li>查詢、更正或刪除你的個人資料。</li><li>對結果提出意見，並要求由人重新審查。</li></ul>
<p style="margin-top:14px">聯絡窗口：＿＿＿＿＿＿　電話／Email：＿＿＿＿＿＿</p>
<h2>同意</h2><p>□ 我了解以上說明，同意錄音並由 AI 協助整理。　□ 我不同意。</p><p style="margin-top:18px">簽名：＿＿＿＿＿＿　日期：＿＿＿＿＿＿</p>""",
    )


def candidate_summary(cid: str, state: dict[str, Any], decision: dict[str, Any]) -> str:
    """給候選人本人的說明：AI 做了什麼、依據他說過的哪些話、決定由誰做。

    不含分數、合規疑慮與其他候選人的資料；這些是否提供，由公司決定。
    """
    art, jd = state["artifacts"], state["artifacts"][JD]
    ev = art.get(f"evaluation:{cid}")
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    basis = ""
    for s in ev["scores"] if ev else []:
        quotes = "".join(ui.quote(e["quote"], "面試" if e["turn_id"] else "履歷") for e in s["evidence"])
        basis += f'<div class="comp"><header><b>{esc(names[s["competency_id"]])}</b></header>{quotes or "<p class=mute>面試中沒有談到，這一項沒有評分。</p>"}</div>'
    said = f"<h2>評估時參考了你的這些話</h2><p class='mute'>以下是你在履歷或面試中的原句，由程式逐字核對過。</p>{basis}" if basis else ""
    return _page(
        "招募結果說明",
        f"""<h1>招募結果說明</h1><p class="mute">應徵職務：{esc(jd['title'])}　編號：{esc(cid)}</p>
<div class="alert note" style="margin-top:14px">範本：請由公司確認內容後再提供給候選人。</div>
<h2>結果</h2><p><b>{esc(ui.DECISION[decision['decision']])}</b></p>
<p class="mute">這個決定由人資與面試官做出，並留有書面理由。AI 沒有決定權，也沒有自動淘汰任何人。</p>
<h2>AI 在過程中做了什麼</h2><ul><li>整理你的履歷，對照職缺需要的技能。履歷沒寫到的只標成「未提及」，不會當成不具備。</li>
<li>把面試內容整理成文字，找出與各項工作能力有關的原句，並提出評分建議。</li>
<li>你的姓名、年齡、性別、學校等資訊，在交給 AI 之前已先遮蔽。</li></ul>
<h2>人做了什麼</h2><ul><li>核准職缺條件與面試題目。</li><li>對照你的原句，逐項檢查並可修改 AI 的評分建議。</li><li>做出最後決定。</li></ul>
{said}
<h2>如果你有不同意見</h2><p>你可以要求由人重新審查，也可以查詢、更正或刪除你的個人資料。</p>
<p style="margin-top:14px">聯絡窗口：＿＿＿＿＿＿　電話／Email：＿＿＿＿＿＿</p>""",
    )


def _cell(x: Any) -> Any:
    """避免試算表把外部文字當成公式執行。"""
    return f"'{x}" if isinstance(x, str) and x.lstrip()[:1] in ("=", "+", "-", "@") else x


def export_csv(state: dict[str, Any], decisions: dict[str, Any]) -> bytes:
    """一列一位候選人，供匯入人資系統或試算表。"""
    art, jd = state["artifacts"], state["artifacts"][JD]
    rank = {r["candidate_id"]: r for r in art["final:case"]["ranking"]}
    names = {c["id"]: c["name"] for c in jd["competencies"]}
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["案件編號", "職缺", "候選人", "履歷檔名", "決定", "理由", "加權分數", "證據涵蓋率", "履歷適配度", "已確認的合規疑慮", *map(_cell, names.values())])
    for c, d in decisions.items():
        ev, r = art[f"evaluation:{c}"], rank[c]
        got = {s["competency_id"]: s["score"] for s in ev["scores"]}
        w.writerow([_cell(x) for x in (
            state["case_id"], jd["title"], c, state["resumes"][c].get("filename", ""), ui.DECISION[d["decision"]], d["reason"],
            r["weighted_score"], r["evidence_coverage"], r["fit_score"],
            sum(x["status"] == "confirmed" for x in ev.get("concerns", [])), *(got.get(k) for k in names),
        )])
    return out.getvalue().encode("utf-8-sig")  # 加上 BOM，Excel 才能正確顯示中文
