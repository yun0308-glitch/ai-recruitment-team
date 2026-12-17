from __future__ import annotations

import os
from typing import Any

from ..errors import AgentError
from ..schemas import AlignmentAnalysis
from .base import Agent


def split_by_speaker(pair: dict[str, Any], speakers: dict[str, str]) -> dict[str, Any]:
    """發言者以逐字稿標示為準，不採用 LLM 的判斷；只有 unknown 才沿用 LLM 放的位置。

    實測 Gemini 常把面試官的追問一起放進回答欄，且退回重做仍重複同樣錯誤。
    """
    asked, answered = [], []
    for field in ("question_turn_ids", "answer_turn_ids"):
        for t in pair[field]:
            is_question = {"interviewer": True, "candidate": False}.get(speakers.get(t), field == "question_turn_ids")
            (asked if is_question else answered).append(t)
    return {**pair, "question_turn_ids": asked, "answer_turn_ids": answered}


class InterviewRecorderAgent(Agent):
    name = "interview_recorder"
    description = "整理面試逐字稿，區分發言者並將回答對應到題目與職能，標記轉錄疑慮"
    system_prompt = """你是面試紀錄專員，把逐字稿的發言對應到題庫。

規則：
1. 只回傳發言編號（T1、T2…），不要重寫或補充任何發言內容。
2. question_turn_ids 放面試官的發言，answer_turn_ids 放候選人的發言。
3. 面試官的追問併入原題；題庫以外的提問 question_id 為 null，但仍標註相關職能。
4. speaker 為 unknown 的發言，依前後文放入最可能的問答，系統會另外請人工確認。
5. 寒暄等與職能無關的發言不必列入。"""

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        interview = task["interview"]
        if not interview.get("consent"):
            raise AgentError("尚未取得候選人同意，不得處理面試紀錄", retryable=False)
        threshold = float(os.getenv("MIN_CONFIDENCE") or 0.7)
        if interview.get("audio_path"):
            parsed = self.tool("transcribe_audio", path=interview["audio_path"], min_confidence=threshold)
        else:
            parsed = self.tool("parse_transcript", text=interview["transcript"], min_confidence=threshold)
        turns = parsed["turns"]
        alignment = self.ask(
            "interview_recorder",
            {
                "turns": turns,
                "questions": [
                    {k: q[k] for k in ("id", "question", "follow_ups", "competency_ids")}
                    for q in task["plan"]["questions"]
                ],
                "competencies": [{k: c[k] for k in ("id", "name", "description")} for c in task["jd"]["competencies"]],
                "feedback": task["feedback"],
            },
            AlignmentAnalysis,
        )
        speakers = {t["id"]: t["speaker"] for t in turns}
        pairs = [split_by_speaker(p, speakers) for p in alignment["pairs"]]
        # 候選人的發言沒被對應到任何題目時，也送人工確認，避免內容默默遺失
        used = {t for p in pairs for t in p["answer_turn_ids"]}
        doubts = parsed["doubts"] + [
            {"turn_id": t["id"], "reason": "無法對應到任何題目"}
            for t in turns
            if t["speaker"] == "candidate" and t["id"] not in used and len(t["text"]) >= 15
        ]
        output = {
            "candidate_id": task["candidate_id"],
            "turns": turns,
            "pairs": pairs,
            "doubts": doubts,
            "unusable_turn_ids": [],
        }
        return {"output": output, "context": {"security_flags": parsed["security_flags"]}}
