from __future__ import annotations

import os
import statistics
from typing import Any

from ..schemas import ConcernReview, EvaluationAnalysis
from .base import Agent


def usable_answers(record: dict[str, Any]) -> list[dict[str, Any]]:
    """把問答紀錄展開成評估用的格式，排除人工標為不可用的發言。"""
    turns = {t["id"]: t for t in record["turns"]}
    skip = set(record["unusable_turn_ids"])

    def pick(ids: list[str], speaker: str) -> list[dict[str, str]]:
        return [
            {"turn_id": i, "text": turns[i]["text"]}
            for i in ids
            if i not in skip and turns[i]["speaker"] == speaker
        ]

    return [
        {
            "question_id": p["question_id"],
            "competency_ids": p["competency_ids"],
            "questions": pick(p["question_turn_ids"], "interviewer"),
            "answers": pick(p["answer_turn_ids"], "candidate"),
        }
        for p in record["pairs"]
    ]


def candidate_turns(record: dict[str, Any]) -> dict[str, str]:
    skip = set(record["unusable_turn_ids"])
    return {t["id"]: t["text"] for t in record["turns"] if t["speaker"] == "candidate" and t["id"] not in skip}


def concern_items(concerns: list[dict[str, Any]], record: dict[str, Any]) -> list[dict[str, str]]:
    """label 是疑慮在清單中的位置，方便找出沒有根據的那一則。"""
    said = candidate_turns(record)
    return [{"label": str(i), "source": said.get(c["turn_id"], ""), "quote": c["quote"]} for i, c in enumerate(concerns)]


def evidence_items(report: dict[str, Any], record: dict[str, Any], resume_text: str) -> list[dict[str, str]]:
    """每則引用與它應該出自的原文；引用面試官或不可用的發言時，原文視為空白。"""
    said = candidate_turns(record)
    return [
        {
            "label": s["competency_id"],
            "source": resume_text if e["source"] == "resume" else said.get(e["turn_id"] or "", ""),
            "quote": e["quote"],
        }
        for s in report["scores"]
        for e in s["evidence"]
    ]


def linked_scores(report: dict[str, Any]) -> dict[int, list[str]]:
    """合規疑慮引用的那段發言，同時也是哪些分數的證據。回傳 {疑慮的位置: [職能編號]}。

    疑慮與分數是分開產生的，可能出現「有疑慮的那句話反而替相關職能加分」；找出來交給人重新確認。
    """
    out = {}
    for i, c in enumerate(report.get("concerns", [])):
        ids = [
            s["competency_id"] for s in report["scores"]
            if s["score"] is not None and any(e["turn_id"] == c["turn_id"] for e in s["evidence"])
        ]
        if ids:
            out[i] = ids
    return out


def combine_runs(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """把多次獨立評分合成一份：每項職能取中位數，並保留每一次的分數讓人看到波動。

    半數以上認為證據不足時不給分。證據與評語取自分數等於結果的那一次，維持「分數對得上引用」。
    """
    if len(runs) == 1:
        return runs[0]
    picked = []
    for first in runs[0]["scores"]:
        entries = [next(s for s in r["scores"] if s["competency_id"] == first["competency_id"]) for r in runs]
        given = [e["score"] for e in entries]
        scored = sorted(g for g in given if g is not None)
        value = None if len(scored) * 2 <= len(given) else statistics.median_low(scored)
        picked.append({**next(e for e in entries if e["score"] == value), "runs": given})
    # 摘要取自和結果最接近的那一次
    distance = lambda r: sum(a["score"] != b["score"] for a, b in zip(r["scores"], picked))  # noqa: E731
    return {**min(runs, key=distance), "scores": picked}


CONCERN_PROMPT = """你協助面試官檢視面試內容，找出候選人描述「自己做過，或表示會這樣做」，而且可能違反法規、公司內控或專業倫理的做法，供面試官追問。

規則：
1. 只看做法是否適當，不看能力。經驗不足、回答含糊、不熟悉、業績普通、與人意見不同，都不是疑慮。
2. 候選人拒絕、制止、通報，或只是轉述別人的不當做法時，不是他的疑慮。
3. quote 必須逐字引用候選人的一段原句，並標明 turn_id。
4. reason 說明可能涉及的問題，使用「可能」「需確認」等措辭；不可斷定違法、不可評論人品，也不可引用你不確定的法條。
5. follow_up 是一個中性、開放的追問，讓候選人有機會說明，不可預設他有錯。
6. 逐句檢查每一段回答。同一段回答可能有不只一種做法需要追問，不同的做法必須分開列；同一件事只列一次。沒有疑慮就回傳空清單，不要為了有內容而湊數。
7. 性別、年齡、婚育、宗教等與職務無關的資訊不可作為疑慮。"""


class EvaluationAgent(Agent):
    name = "evaluation"
    description = "依已核准 JD 的職能標準，從問答紀錄整理證據、分數、優劣勢與不確定處，並另外標示需要追問的合規疑慮"
    system_prompt = """你是評估專員，依 JD 的 rubric 整理候選人各項職能的表現，供 HR 與面試官覆核。

規則：
1. JD 的每項職能各一筆，不可新增「潛力」等 JD 沒有的面向。
2. 先找證據再給分。每項分數至少一則逐字引用：面試回答標 source=interview 與 turn_id，履歷標 source=resume。
3. 沒有足夠證據時 score 為 null，並在 uncertainty 說明缺什麼。不可用推測補足，也不可因為沒問到就給低分。
4. 只有履歷自述、面試未驗證的內容，需在 uncertainty 註明。
5. 分數須與 rubric 描述一致；回答長短、口語流暢度、自信程度不是評分依據。
6. 不做錄用、淘汰或排名建議。"""

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        jd = task["jd"]
        payload = {
            "candidate_id": task["candidate_id"],
            "jd": jd,
            "scoring_guides": [
                {k: q[k] for k in ("id", "competency_ids", "scoring_guide")} for q in task["plan"]["questions"]
            ],
            "qa": usable_answers(task["record"]),
            "resume_text": task["resume_text"],
            "corrections": self.tool("get_corrections", kind="evaluation", query=f"{jd['title']} {jd['summary']}")["results"],
            "feedback": task["feedback"],
        }
        runs, fixed = [], []
        for _ in range(self.repeats()):
            output = self.ask("evaluation", payload, EvaluationAnalysis)
            # 交件前自我檢查引用，有問題只自行修正一次；Coordinator 收件時仍會獨立再查
            if missing := self._missing_quotes(output, task):
                notes = [f"{k}：引用在候選人回答或履歷中找不到，請改用原句或將 score 設為 null" for k in missing]
                output = self.ask("evaluation", {**payload, "feedback": [*task["feedback"], *notes]}, EvaluationAnalysis)
                fixed += missing
            runs.append(output)
        output = combine_runs(runs)
        output["concerns"] = self.find_concerns(jd, task["record"], task["feedback"])
        return {"output": output, "context": {"self_corrected": sorted(set(fixed))}}

    def repeats(self) -> int:
        """同一份面試重複評分的次數。LLM 每次給分會有波動，多評幾次才看得出哪些項目不穩定。"""
        if getattr(self.llm, "deterministic", False):  # 離線規則每次結果相同，不必重複
            return 1
        return max(1, int(os.getenv("EVAL_RUNS") or 3))

    def find_concerns(self, jd: dict[str, Any], record: dict[str, Any], feedback: list[str] = ()) -> list[dict[str, Any]]:
        """獨立於評分的另一次詢問：評分看表現好壞，這裡只看做法是否需要追問，兩者不互相影響。"""
        payload = {
            "candidate_id": record["candidate_id"], "job": {"title": jd["title"], "summary": jd["summary"]},
            "qa": usable_answers(record), "feedback": list(feedback),
        }
        return self.ask("concern_review", payload, ConcernReview, CONCERN_PROMPT)["concerns"]

    def _missing_quotes(self, output: dict[str, Any], task: dict[str, Any]) -> list[str]:
        items = evidence_items(output, task["record"], task["resume_text"])
        return sorted(set(self.tool("check_quotes", items=items)["missing"])) if items else []
