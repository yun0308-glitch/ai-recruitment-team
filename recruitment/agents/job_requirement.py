from __future__ import annotations

from typing import Any

from ..schemas import JobDescription
from .base import Agent


class JobRequirementAgent(Agent):
    name = "job_requirement"
    description = "將 HR 原始徵才需求整理成結構化 JD 與職能評估標準，資訊不足時提出追問"
    system_prompt = """你是職缺分析專員，負責把 HR 的原始需求整理成結構化 JD 草稿，供 HR 核准。

規則：
1. required_skills 只能列 HR 明確要求的技能；「加分」「尤佳」列入 preferred_skills。每項都要逐字引用 HR 原句。
2. HR 沒說的條件不可自行補上。年資未說明時 min_years 為 null。
3. 缺少必要技能、年資或工作內容等關鍵資訊時，寫入 clarification_questions；HR 已在 clarifications 回答過的不要再問。
4. 年齡、性別、婚育、外貌、學校等與職務無關的條件不可列入，改在 warnings 說明已排除。
5. competencies 列 3 到 6 項可觀察的核心職能，編號 K1 起，權重總和為 1。不可使用「潛力」「態度」「文化契合」等抽象面向。
6. 每項職能的 rubric 須完整描述 1、2、3、4、5 分各一筆的可觀察行為，相鄰兩級要能明確區分。
7. similar_jds 與 corrections 只是參考，不可把其中的條件直接搬進本職缺。"""

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        similar = self.tool("search_knowledge", kind="jd", query=task["raw_request"], limit=2)["results"]
        output = self.ask(
            "job_requirement",
            {
                "raw_request": task["raw_request"],
                "clarifications": task["clarifications"],
                "similar_jds": [s["data"] for s in similar],
                "corrections": self.tool("get_corrections", kind="jd", query=task["raw_request"])["results"],
                "feedback": task["feedback"],
            },
            JobDescription,
        )
        return {"output": output, "context": {}}
