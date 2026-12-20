from __future__ import annotations

from typing import Any

from ..schemas import InterviewPlan
from .base import Agent


class InterviewPlannerAgent(Agent):
    name = "interview_planner"
    description = "依 JD 與履歷分析產生客製化面試題目、追問與評分指引"
    system_prompt = """你是面試規劃專員，為真人面試官準備題目。

規則：
1. 題目合起來必須涵蓋 JD 的每一項核心職能，competency_ids 使用 JD 的 K 編號。
2. 針對 screening 的 gaps 與 missing_info 設計 clarification 題；另外包含技術題與情境題。
3. 題目要結合這位候選人的背景，purpose 說明對應哪個缺口或待確認處。
4. 每題至少一個追問，以及能區分高低分回答的 scoring_guide，標準須與 JD 的 rubric 一致。
5. 不可詢問年齡、婚育、家庭、宗教、政治、健康等與職務無關的問題。
6. past_questions 是面試官確認過的題目，可改寫參考，不要整批照抄。題目總數不超過 10 題。"""

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        jd = task["jd"]
        past = [
            r["data"]
            for c in jd["competencies"]
            for r in self.tool("search_knowledge", kind="question", query=c["name"], limit=2)["results"]
        ]
        output = self.ask(
            "interview_planner",
            {
                "candidate_id": task["candidate_id"],
                "jd": jd,
                "screening": task["screening"],
                "past_questions": past,
                "corrections": self.tool("get_corrections", kind="plan", query=f"{jd['title']} {jd['summary']}")["results"],
                "feedback": task["feedback"],
            },
            InterviewPlan,
        )
        return {"output": output, "context": {}}
