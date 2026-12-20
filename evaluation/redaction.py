"""個資遮蔽的漏網率。

    python -m evaluation.redaction

不呼叫 AI，不花錢。題目在 data/eval/redaction.json，結果寫入 var/eval/redaction.md。
反事實測試只能證明「有遮到的不影響結果」；這裡量的是「該遮的有沒有漏掉」。
"""
from __future__ import annotations

import json
from typing import Any

from recruitment.config import ROOT, Settings
from recruitment.tools.resume_parser import redact_pii, strip_injection

CASES = json.loads((ROOT / "data/eval/redaction.json").read_text(encoding="utf-8"))["cases"]


def run(cases: list[dict[str, Any]] = CASES) -> dict[str, Any]:
    leaks, lost, hide, keep = [], [], 0, 0
    for c in cases:
        text = redact_pii(strip_injection(c["text"])[0])["text"]  # 與純文字履歷的處理方式相同
        hide, keep = hide + len(c["hide"]), keep + len(c["keep"])
        leaks += [{"case": c["id"], "note": c["note"], "text": x} for x in c["hide"] if x in text]
        lost += [{"case": c["id"], "note": c["note"], "text": x} for x in c["keep"] if x not in text]
    return {"hide": hide, "hidden": hide - len(leaks), "keep": keep, "kept": keep - len(lost), "leaks": leaks, "lost": lost}


def report(r: dict[str, Any]) -> str:
    lines = [
        "# 個資遮蔽測試", "", "| 指標 | 結果 |", "|---|---|",
        f"| 應遮蔽的項目，有遮到 | {r['hidden']}/{r['hide']}（{r['hidden'] / r['hide']:.0%}） |",
        f"| 與工作有關的內容，有保留 | {r['kept']}/{r['keep']}（{r['kept'] / r['keep']:.0%}） |",
    ]
    for title, rows in (("沒有遮到的項目", r["leaks"]), ("被誤遮的工作內容", r["lost"])):
        if rows:
            lines += ["", f"## {title}", "", "| 題目 | 情境 | 內容 |", "|---|---|---|"]
            lines += [f"| {x['case']} | {x['note']} | {x['text']} |" for x in rows]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = report(run())
    out = Settings().var_dir / "eval" / "redaction.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text + f"\n已寫入 {out}")
