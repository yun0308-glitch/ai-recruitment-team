"""Agent 之間傳遞的資料契約（Pydantic）。

設計重點：
- 名稱含 Analysis / Alignment / Draft 的是「LLM 要產生的部分」；
  Report / Record 是 Agent 以程式補上可計算欄位後的正式輸出。
- 不用 dict 型別欄位，因為結構化輸出要求 schema 的欄位名稱固定。
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── 1. Job Requirement Agent ─────────────────────────────────────────
class SkillRequirement(Strict):
    name: str = Field(min_length=1, description="技能的標準名稱")
    source_quote: str = Field(description="HR 原始需求或追問回覆中的原句，需逐字引用")


class RubricLevel(Strict):
    score: int = Field(ge=1, le=5)
    description: str = Field(min_length=1, description="此分數的可觀察行為")


class Competency(Strict):
    id: str = Field(pattern=r"^K\d+$", description="K1、K2…")
    name: str = Field(min_length=1)
    description: str
    weight: float = Field(gt=0, le=1, description="所有職能權重總和為 1")
    rubric: list[RubricLevel] = Field(min_length=3)


class JobDescription(Strict):
    title: str = Field(min_length=1)
    summary: str
    required_skills: list[SkillRequirement]
    preferred_skills: list[SkillRequirement]
    min_years: Optional[float] = Field(description="最低年資；HR 未說明時為 null，不可猜測")
    competencies: list[Competency] = Field(min_length=1, max_length=8)
    clarification_questions: list[str] = Field(description="關鍵資訊缺漏時要問 HR 的問題，沒有則為空")
    warnings: list[str] = Field(description="例如已排除的歧視性條件")


# ── 2. Resume Screening Agent ────────────────────────────────────────
class SkillMatch(Strict):
    skill: str
    required: bool
    # 刻意沒有「不具備」：履歷沒寫不等於不會，只能是 not_mentioned
    status: Literal["matched", "partial", "not_mentioned"]
    evidence_quote: str = Field(description="履歷原句；not_mentioned 時為空字串")


class Claim(Strict):
    text: str
    evidence_quote: str = Field(description="支持此結論的原句")


class ScreeningAnalysis(Strict):
    candidate_id: str
    skill_matches: list[SkillMatch]
    years_experience: Optional[float] = Field(description="相關年資；無法判斷時為 null")
    strengths: list[Claim]
    gaps: list[str] = Field(description="能力缺口，措辭須為『履歷未提及／待確認』而非『不具備』")
    missing_info: list[str] = Field(description="履歷資料缺漏或需面試確認處")


class ScreeningReport(ScreeningAnalysis):
    fit_score: Optional[int] = Field(ge=0, le=100, description="履歷已佐證的職缺條件比例，由固定公式計算；條件不完整時為 null")
    security_flags: list[str]


# ── 3. Interview Planner Agent ───────────────────────────────────────
class InterviewQuestion(Strict):
    id: str = Field(pattern=r"^Q\d+$")
    type: Literal["technical", "situational", "clarification"]
    question: str = Field(min_length=5)
    competency_ids: list[str] = Field(min_length=1)
    follow_ups: list[str] = Field(min_length=1)
    scoring_guide: str = Field(min_length=5, description="高分與低分回答的差異")
    purpose: str = Field(description="為何問這位候選人這題，需連結到缺口或待確認處")


class InterviewPlan(Strict):
    candidate_id: str
    questions: list[InterviewQuestion] = Field(min_length=1)


# ── 4. Interview Recorder Agent ──────────────────────────────────────
class Turn(Strict):
    id: str = Field(pattern=r"^T\d+$")
    speaker: Literal["interviewer", "candidate", "unknown"]
    text: str
    confidence: float = Field(ge=0, le=1)


class QAPairAlignment(Strict):
    """LLM 只回傳發言編號，不重打文字，因此無法補寫候選人沒說過的話。"""

    question_id: Optional[str] = Field(description="對應題庫編號；面試官臨場提問則為 null")
    competency_ids: list[str]
    question_turn_ids: list[str]
    answer_turn_ids: list[str]


class AlignmentAnalysis(Strict):
    pairs: list[QAPairAlignment]


class TranscriptDoubt(Strict):
    turn_id: str
    reason: str


class FlaggedQuestion(Strict):
    """面試官實際說出口、可能與職務無關的提問；是否排除由人決定。"""

    turn_id: str
    category: str
    matched: str
    answer_turn_ids: list[str] = Field(description="候選人對這個提問的回答；人工選擇不採用時一併排除")


class InterviewRecord(Strict):
    candidate_id: str
    turns: list[Turn]
    pairs: list[QAPairAlignment]
    doubts: list[TranscriptDoubt]
    unusable_turn_ids: list[str] = Field(default_factory=list)
    flagged_questions: list[FlaggedQuestion] = Field(default_factory=list)


# ── 5. Evaluation Agent ──────────────────────────────────────────────
class Evidence(Strict):
    source: Literal["interview", "resume"]
    turn_id: Optional[str] = Field(description="source 為 interview 時必填，例如 T4")
    quote: str = Field(min_length=2, description="逐字引用原文")


class CompetencyScore(Strict):
    competency_id: str
    evidence: list[Evidence]
    strengths: str
    gaps: str
    uncertainty: str = Field(description="不確定處；score 為 null 時必填")
    score: Optional[int] = Field(ge=1, le=5, description="依 rubric 評分；證據不足時為 null")

    @model_validator(mode="after")
    def _null_needs_reason(self):
        if self.score is None and not self.uncertainty.strip():
            raise ValueError("score 為 null 時必須在 uncertainty 說明原因")
        return self


class EvaluationAnalysis(Strict):
    candidate_id: str
    scores: list[CompetencyScore]
    summary_strengths: list[str]
    summary_gaps: list[str]


class Concern(Strict):
    """候選人自己說出口、值得追問的做法。只是提示，不是違規的認定。"""

    turn_id: str = Field(description="候選人發言編號，例如 T4")
    quote: str = Field(min_length=2, description="逐字引用候選人的原句")
    reason: str = Field(min_length=2, description="可能涉及什麼問題；不可斷定違法")
    follow_up: str = Field(min_length=5, description="一個中性、開放的追問")


class ConcernReview(Strict):
    concerns: list[Concern] = Field(description="沒有疑慮時為空清單")


class HandledConcern(Concern):
    status: Optional[Literal["confirmed", "cleared", "dismissed"]] = Field(default=None, description="人工處理結果")
    note: str = Field(default="", description="人工處理的理由")


class ReportedScore(CompetencyScore):
    runs: list[Optional[int]] = Field(default_factory=list, description="重複評分時每一次的分數；只評一次時為空")


class EvaluationReport(EvaluationAnalysis):
    scores: list[ReportedScore]
    concerns: list[HandledConcern] = Field(default_factory=list, description="合規疑慮，與分數分開，不計入加權")


# ── 6. Coordinator Agent ─────────────────────────────────────────────
class QualityVerdict(Strict):
    acceptable: bool
    issues: list[str] = Field(description="評語與證據矛盾之處；沒有則為空")


class RankedCandidate(Strict):
    candidate_id: str
    suggested_order: Optional[int] = Field(description="有人工確認的合規疑慮時為 null，不列入順序")
    weighted_score: Optional[float] = Field(description="已評職能的加權平均（1-5）")
    evidence_coverage: float = Field(ge=0, le=1, description="有證據可評分的職能權重占比")
    fit_score: Optional[int]
    notes: list[str]


class FinalReport(Strict):
    job_title: str
    ranking: list[RankedCandidate]
    escalation_count: int
    disclaimer: str


SCHEMAS: dict[str, type[BaseModel]] = {
    "jd": JobDescription,
    "screening": ScreeningReport,
    "plan": InterviewPlan,
    "record": InterviewRecord,
    "evaluation": EvaluationReport,
    "final": FinalReport,
}
