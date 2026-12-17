from __future__ import annotations

from typing import Any

from ..schemas import ScreeningAnalysis
from .base import Agent

VALUE = {"matched": 1.0, "partial": 0.5, "not_mentioned": 0.0}


def compute_fit(matches: list[dict[str, Any]]) -> int:
    """適配度 = 必要技能 80% + 加分技能 20%；沒有加分技能時全看必要技能。

    以公式計算而非讓 LLM 給分，HR 才能重現並理解分數的來源。
    """

    def ratio(required: bool) -> float | None:
        vals = [VALUE[m["status"]] for m in matches if m["required"] is required]
        return sum(vals) / len(vals) if vals else None

    req, pref = ratio(True), ratio(False)
    if req is None or pref is None:
        return round(100 * (req if req is not None else pref or 0.0))
    return round(100 * (0.8 * req + 0.2 * pref))


class ResumeScreeningAgent(Agent):
    name = "resume_screening"
    description = "解析並去識別化履歷，對照已核准 JD 整理優勢、能力缺口與資料缺漏"
    system_prompt = """你是履歷分析專員，依已核准的 JD 整理候選人資料，供 HR 決定是否邀請面試。

規則：
1. JD 的每項必要與加分技能都要有一筆 skill_matches，名稱與 JD 完全相同。
2. matched 或 partial 必須附履歷原句；skill_hints 是工具找到的可能相關段落，請自行判斷是否真的成立。
3. 履歷沒寫不代表不會：一律標為 not_mentioned，gaps 的措辭用「履歷未提及，待確認」，不可寫「不具備」。
4. 不可推測履歷沒有的經歷。strengths 每項都要附原句。
5. 不可評論姓名、性別、年齡、學校、空窗期等與職務無關的資訊，也不可猜測「已遮蔽」的內容。
6. 不做錄取或淘汰建議。"""

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        jd = task["jd"]
        parsed = self.tool("parse_resume", path=task["resume_path"])
        text = parsed["redacted_text"]
        skills = [s["name"] for s in jd["required_skills"] + jd["preferred_skills"]]
        output = self.ask(
            "resume_screening",
            {
                "candidate_id": task["candidate_id"],
                "jd": jd,
                "resume_text": text,
                "skill_hints": self.tool("match_skills", skills=skills, text=text)["hints"],
                "corrections": self.tool("get_corrections", kind="screening")["results"],
                "feedback": task["feedback"],
            },
            ScreeningAnalysis,
        )
        output["fit_score"] = compute_fit(output["skill_matches"])
        output["security_flags"] = parsed["security_flags"]
        return {"output": output, "context": {"resume_text": text, "redactions": parsed["redactions"]}}
