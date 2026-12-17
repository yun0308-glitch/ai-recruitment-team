from .base import Agent
from .evaluation import EvaluationAgent
from .interview_planner import InterviewPlannerAgent
from .interview_recorder import InterviewRecorderAgent
from .job_requirement import JobRequirementAgent
from .resume_screening import ResumeScreeningAgent

# Coordinator 是 LangGraph 的 Supervisor 節點，見 recruitment/coordinator.py
SPECIALISTS: dict[str, type[Agent]] = {
    cls.name: cls
    for cls in (
        JobRequirementAgent,
        ResumeScreeningAgent,
        InterviewPlannerAgent,
        InterviewRecorderAgent,
        EvaluationAgent,
    )
}
