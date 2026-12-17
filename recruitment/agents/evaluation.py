from __future__ import annotations

from typing import Any

from ..schemas import EvaluationReport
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


class EvaluationAgent(Agent):
    name = "evaluation"
    description = "依已核准 JD 的職能標準，從問答紀錄整理證據、分數、優劣勢與不確定處"
    system_prompt = """你是評估專員，依 JD 的 rubric 整理候選人各項職能的表現，供 HR 與面試官覆核。

規則：
1. JD 的每項職能各一筆，不可新增「潛力」等 JD 沒有的面向。
2. 先找證據再給分。每項分數至少一則逐字引用：面試回答標 source=interview 與 turn_id，履歷標 source=resume。
3. 沒有足夠證據時 score 為 null，並在 uncertainty 說明缺什麼。不可用推測補足，也不可因為沒問到就給低分。
4. 只有履歷自述、面試未驗證的內容，需在 uncertainty 註明。
5. 分數須與 rubric 描述一致；回答長短、口語流暢度、自信程度不是評分依據。
6. 不做錄用、淘汰或排名建議。"""

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        output = self.ask(
            "evaluation",
            {
                "candidate_id": task["candidate_id"],
                "jd": task["jd"],
                "scoring_guides": [
                    {k: q[k] for k in ("id", "competency_ids", "scoring_guide")} for q in task["plan"]["questions"]
                ],
                "qa": usable_answers(task["record"]),
                "resume_text": task["resume_text"],
                "corrections": self.tool("get_corrections", kind="evaluation")["results"],
                "feedback": task["feedback"],
            },
            EvaluationReport,
        )
        return {"output": output, "context": {}}
