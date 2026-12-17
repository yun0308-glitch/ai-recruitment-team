"""示範案例與模擬人工審核者。

SimulatedReviewer 只為了讓 demo 與自動化測試能無人值守地走完流程；
正式使用時，這些決定由真人在網頁介面填寫。
"""
from __future__ import annotations

from typing import Any

from .config import ROOT

SAMPLES = ROOT / "data/samples"
NOTE = "（模擬審核）"


def sample_case() -> tuple[str, dict[str, dict[str, str]]]:
    files = sorted((SAMPLES / "resumes").glob("resume_*"))
    resumes = {f"C{i:02d}": {"path": str(p), "filename": p.name} for i, p in enumerate(files, 1)}
    return (SAMPLES / "request.txt").read_text(encoding="utf-8"), resumes


class SimulatedReviewer:
    def __init__(self, transcripts: dict[str, str] | None = None, interviewees: set[str] | None = None):
        self.transcripts = transcripts or {
            p.stem: p.read_text(encoding="utf-8") for p in (SAMPLES / "transcripts").glob("*.txt")
        }
        self.interviewees = interviewees or set(self.transcripts)

    def respond(self, gate: dict[str, Any]) -> dict[str, Any]:
        return getattr(self, gate["gate"])(gate["view"])

    def clarify_jd(self, v):
        return {"answers": ["需要 4 年以上相關經驗" if "年資" in q else "依原始需求即可" for q in v["questions"]]}

    def gate_jd(self, v):
        return {"action": "approve", "reason": f"內容符合需求{NOTE}"}

    def gate_screening(self, v):
        return {
            c: {"interview": c in self.interviewees, "reason": f"依適配度與缺口判斷{NOTE}"} for c in v["reports"]
        }

    def gate_plan(self, v):
        return {c: {"action": "approve", "reason": f"題目涵蓋所有職能{NOTE}"} for c in v["plans"]}

    def interview(self, v):
        return {c: {"consent": True, "transcript": self.transcripts[c]} for c in v["plans"]}

    def gate_record(self, v):
        out: dict[str, Any] = {}
        for c, rec in v["records"].items():
            turns = {t["id"]: t for t in rec["turns"]}
            out[c] = {}
            for d in rec["doubts"]:
                t = turns[d["turn_id"]]
                a = {"action": "confirm"}
                if "[聽不清]" in t["text"]:
                    a = {"action": "correct", "text": t["text"].replace("[聽不清]", "資料庫連線數用盡")}
                if t["speaker"] == "unknown":
                    a["speaker"] = "candidate"
                out[c][t["id"]] = a
        return out

    def gate_evaluation(self, v):
        return {c: {"action": "approve", "reason": f"已核對引用與逐字稿{NOTE}"} for c in v["evaluations"]}

    def gate_final(self, v):
        return {
            r["candidate_id"]: {
                "decision": "hire" if (r["weighted_score"] or 0) >= 4 else "hold",
                "reason": f"依職能證據判斷{NOTE}",
            }
            for r in v["report"]["ranking"]
        }

    def escalation(self, v):
        return {
            u: {"action": "withdraw", "reason": f"資料無法處理{NOTE}"} for u in v
        }
