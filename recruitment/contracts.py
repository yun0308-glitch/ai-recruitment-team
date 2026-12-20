"""Agent 之間的輸入輸出契約：寫進 Agent Card，也用來實際檢查收到的 Task。"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError

from .errors import AgentError
from .schemas import (
    EvaluationReport, InterviewPlan, InterviewRecord, JobDescription, ScreeningReport, Strict,
)

CONTRACT_URI = "urn:ai-recruitment-team:data-contract:v1"


class Clarification(Strict):
    question: str
    answer: str


class Interview(Strict):
    consent: bool = Field(description="候選人是否同意錄音與 AI 整理；未同意不得處理")
    transcript: Optional[str] = None
    audio_path: Optional[str] = None
    interviewers: list[str] = Field(default_factory=list, description="逐字稿以姓名標示發言者時，哪些名字是面試官")
    supplement: Optional[str] = Field(default=None, description="補問的逐字稿，接在原本的面試內容之後")


class Task(Strict):
    feedback: list[str] = Field(default_factory=list, description="上一版被 Coordinator 退回的原因，首次委派為空")


class JobRequirementTask(Task):
    raw_request: str = Field(min_length=1, description="HR 的原始徵才需求")
    clarifications: list[Clarification] = Field(default_factory=list, description="HR 對追問的回答")


class CandidateTask(Task):
    candidate_id: str
    jd: JobDescription


class ScreeningTask(CandidateTask):
    resume_path: str


class PlanTask(CandidateTask):
    screening: ScreeningReport


class RecordTask(CandidateTask):
    plan: InterviewPlan
    interview: Interview


class EvaluationTask(CandidateTask):
    plan: InterviewPlan
    record: InterviewRecord
    resume_text: str = Field(description="已遮蔽個資的履歷文字")


# Agent 名稱 -> (輸入, 正式輸出)
CONTRACTS: dict[str, tuple[type[BaseModel], type[BaseModel]]] = {
    "job_requirement": (JobRequirementTask, JobDescription),
    "resume_screening": (ScreeningTask, ScreeningReport),
    "interview_planner": (PlanTask, InterviewPlan),
    "interview_recorder": (RecordTask, InterviewRecord),
    "evaluation": (EvaluationTask, EvaluationReport),
}


def describe(agent: str) -> dict[str, Any]:
    """供 Agent Card 使用的 JSON Schema。output 為 Artifact 中 output 欄位的格式。"""
    task, output = CONTRACTS[agent]
    return {"input": task.model_json_schema(), "output": output.model_json_schema()}


def check_task(agent: str, data: dict[str, Any]) -> None:
    try:
        CONTRACTS[agent][0].model_validate(data)
    except ValidationError as e:
        detail = "；".join(f"{'.'.join(map(str, x['loc']))}：{x['msg']}" for x in e.errors()[:5])
        raise AgentError(f"委派內容不符合 {agent} 的輸入契約：{detail}", retryable=False) from e
