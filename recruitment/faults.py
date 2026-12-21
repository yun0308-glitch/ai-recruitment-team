"""錯誤注入：包在任何 LLM 外層，用來驗證 Coordinator 的重試、標記與轉交。"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from typing import Any

from .errors import AgentError


class FaultyLLM:
    """前三種在該任務第一次呼叫時出錯（fake_evidence 持續出錯），always_fail 讓 C02 的面試規劃一直失敗，

    false_accusation 讓 AI 對 C01 提出一句他沒說過的指控。
    """

    def __init__(self, inner: Any, fault: str):
        self.inner, self.fault, self.calls = inner, fault, Counter()
        self.deterministic = getattr(inner, "deterministic", False)

    def generate(self, task, system, payload, schema):
        key = (task, payload.get("candidate_id"))
        self.calls[key] += 1
        out = deepcopy(self.inner.generate(task, system, payload, schema))
        first = self.calls[key] == 1
        if self.fault == "missing_competency" and task == "interview_planner" and first:
            k = payload["jd"]["competencies"][0]["id"]
            out["questions"] = [q for q in out["questions"] if k not in q["competency_ids"]]
        elif self.fault == "fake_evidence" and task == "evaluation" and key[1] == "C01":
            out["scores"][0]["evidence"] = [
                {"source": "interview", "turn_id": "T4", "quote": "我曾帶領五十人的團隊獲得年度大獎"}
            ]
        elif self.fault == "bad_format" and task == "resume_screening" and first:
            out["skill_matches"] = "格式錯誤"
        elif self.fault == "always_fail" and task == "interview_planner" and key[1] == "C02":
            raise AgentError("模擬外部 API 中斷")
        elif self.fault == "false_accusation" and task == "concern_review" and key[1] == "C01":
            out["concerns"] = [
                {"turn_id": "T4", "quote": "我曾經挪用客戶的款項", "reason": "可能涉及侵占", "follow_up": "請說明當時的情況？"}
            ]
        return out
