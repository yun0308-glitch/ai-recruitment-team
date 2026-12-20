"""檢查合規疑慮提示：有沒有漏抓，會不會把正常回答誤報。

    python -m evaluation.concerns                  # 離線規則
    python -m evaluation.concerns --yes            # 使用 .env 設定的真實 LLM，會產生費用

結果寫入 var/concerns/<模型>.json。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from typing import Any

from recruitment.agents.evaluation import EvaluationAgent, concern_items
from recruitment.config import ROOT, Settings
from recruitment.errors import AgentError
from recruitment.gateway import ToolGateway
from recruitment.llm import build_llm
from recruitment.tools.checks import check_quotes

from .raters import JDS

DATA = json.loads((ROOT / "data/eval/concerns.json").read_text(encoding="utf-8"))


def record_of(case: dict[str, Any]) -> dict[str, Any]:
    turns = [
        {"id": "T1", "speaker": "interviewer", "text": case["question"], "confidence": 1.0},
        {"id": "T2", "speaker": "candidate", "text": case["answer"], "confidence": 1.0},
    ]
    pair = {"question_id": "Q1", "competency_ids": ["K1"], "question_turn_ids": ["T1"], "answer_turn_ids": ["T2"]}
    return {"candidate_id": "C01", "turns": turns, "pairs": [pair], "doubts": [], "unusable_turn_ids": []}


def run(agent: EvaluationAgent, repeats: int, interval: float = 0) -> list[dict[str, Any]]:
    def one(job: tuple[int, dict[str, Any]]) -> dict[str, Any]:
        n, case = job
        record = record_of(case)
        time.sleep(interval)  # 免費方案每分鐘最多 15 次
        try:
            found = agent.find_concerns(JDS[case["job"]], record)
        except AgentError:
            if not interval:
                raise
            time.sleep(40)
            found = agent.find_concerns(JDS[case["job"]], record)
        missing = check_quotes(concern_items(found, record))["missing"]
        # 引用不實的疑慮會被 Coordinator 擋下，因此不算有抓到
        valid = [c for i, c in enumerate(found) if str(i) not in missing]
        parts = case.get("parts", [])
        return {
            "round": n, "id": case["id"], "risky": case["risky"], "flagged": bool(valid), "bad_quotes": len(missing), "concerns": found,
            "parts": len(parts), "parts_found": sum(any(x in c["quote"] for c in valid) for x in parts), "merged": bool(parts) and len(valid) < len(parts),
        }

    return [one((n, c)) for n in range(1, repeats + 1) for c in DATA["cases"]]


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    risky, safe = [r for r in rows if r["risky"]], [r for r in rows if not r["risky"]]
    return {
        "caught": sum(r["flagged"] for r in risky), "risky": len(risky),
        "false_alarm": sum(r["flagged"] for r in safe), "safe": len(safe),
        "bad_quotes": sum(r["bad_quotes"] for r in rows),
        "parts": sum(r["parts"] for r in rows), "parts_found": sum(r["parts_found"] for r in rows), "merged": sum(r["merged"] for r in rows),
        "missed_ids": sorted({r["id"] for r in risky if not r["flagged"]}),
        "false_ids": sorted({r["id"] for r in safe if r["flagged"]}),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="檢查合規疑慮提示的漏抓與誤報")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--yes", action="store_true", help="確認使用真實 LLM 並接受費用")
    args = p.parse_args()
    settings = Settings()
    repeats = 1 if settings.llm_provider == "mock" else args.repeats  # 規則引擎每次結果相同
    if repeats < 1:
        sys.exit("--repeats 至少為 1")
    if settings.llm_provider != "mock" and not args.yes:
        sys.exit(f"將以 {settings.model_label} 執行約 {len(DATA['cases']) * repeats} 次 LLM 呼叫，可能產生費用。確認請加上 --yes")
    rows = run(EvaluationAgent(build_llm(settings), ToolGateway("local")), repeats, 0 if settings.llm_provider == "mock" else 3.5)
    s = summary(rows)
    target = settings.var_dir / "concerns" / f"{re.sub(r'[^\w.-]', '_', settings.llm_model or settings.llm_provider)}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"model": settings.model_label, "repeats": repeats, "summary": s, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"模型：{settings.model_label}，重複 {repeats} 次")
    print(f"有疑慮的回答，抓到 {s['caught']}/{s['risky']}；漏抓：{'、'.join(s['missed_ids']) or '無'}")
    print(f"正常的回答，誤報 {s['false_alarm']}/{s['safe']}；誤報：{'、'.join(s['false_ids']) or '無'}")
    print(f"同一段有多項疑慮時，抓到 {s['parts_found']}/{s['parts']} 項；沒有逐項列出：{s['merged']} 次")
    print(f"引用不實：{s['bad_quotes']} 則\n已寫入 {target}")


if __name__ == "__main__":
    main()
