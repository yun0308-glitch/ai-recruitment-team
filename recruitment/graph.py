"""LangGraph State Graph：Coordinator 為 Supervisor，所有節點完成後都回到它。"""
from __future__ import annotations

import shutil
import sqlite3
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .agents import SPECIALISTS
from .config import Settings
from .coordinator import Coordinator, build_task, next_steps
from .dispatch import Dispatcher
from .gates import Gates
from .gateway import ToolGateway
from .llm import LLM, build_llm
from .state import RecruitmentState, preview

GATES = (
    "clarify_jd", "gate_jd", "gate_screening", "gate_plan", "interview",
    "gate_record", "gate_evaluation", "gate_final", "escalation",
)


class AgentTask(TypedDict):
    case_id: str
    unit: str
    task: dict[str, Any]


def build_graph(coordinator: Coordinator, dispatcher: Dispatcher, checkpointer: Any):
    gates = Gates(coordinator)

    def coordinator_node(state: RecruitmentState) -> dict[str, Any]:
        update = coordinator.process_outbox(state)
        steps = next_steps(preview(state, update))
        coordinator.audit(state, "route", next=[f"{n}({u})" if u else n for n, u in steps])
        return update

    def route(state: RecruitmentState) -> list[Send] | str:
        steps = next_steps(state)
        if steps[0][1]:  # 有單位代表派工給 Agent，可同時派多筆
            return [
                Send(node, {"case_id": state["case_id"], "unit": unit, "task": build_task(state, unit)})
                for node, unit in steps
            ]
        return END if steps[0][0] == "end" else steps[0][0]

    def specialist_node(name: str):
        def run(task: AgentTask) -> dict[str, Any]:
            return {"outbox": {task["unit"]: dispatcher.run(name, task["case_id"], task["unit"], task["task"])}}

        return run

    def compile_report(state: RecruitmentState) -> dict[str, Any]:
        report = coordinator.compile_report(state)
        coordinator.audit(state, "report_compiled", "final:case", output=report)
        return {"artifacts": {"final:case": report}}

    g = StateGraph(RecruitmentState)
    g.add_node("coordinator", coordinator_node)
    g.add_node("compile_report", compile_report)
    for name in SPECIALISTS:
        g.add_node(name, specialist_node(name), input_schema=AgentTask)
    for name in GATES:
        g.add_node(name, getattr(gates, name))
    g.add_edge(START, "coordinator")
    g.add_conditional_edges("coordinator", route, [*SPECIALISTS, *GATES, "compile_report", END])
    for name in (*SPECIALISTS, *GATES, "compile_report"):
        g.add_edge(name, "coordinator")
    return g.compile(checkpointer=checkpointer)


class RecruitmentSystem:
    """把設定、LLM、工具閘道、Agent 與流程圖組裝起來；CLI、網頁與測試共用。"""

    def __init__(self, settings: Settings | None = None, llm: LLM | None = None):
        self.settings = settings or Settings()
        self.gateway = ToolGateway(self.settings.tool_backend)
        self.llm = llm or build_llm(self.settings)
        self.coordinator = Coordinator(self.llm, self.gateway, self.settings.max_retries)
        self.dispatcher = Dispatcher(self.settings, self.llm, self.gateway)
        self._conn = sqlite3.connect(self.settings.checkpoint_db, check_same_thread=False)
        self.checkpointer = SqliteSaver(self._conn)
        self.graph = build_graph(self.coordinator, self.dispatcher, self.checkpointer)

    @staticmethod
    def _config(case_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": case_id}, "recursion_limit": 200}

    def start(self, case_id: str, raw_request: str, resumes: dict[str, dict[str, str]]) -> dict[str, Any] | None:
        from .tools.store import register_case

        if not raw_request.strip():
            raise ValueError("請輸入徵才需求")
        if not resumes:
            raise ValueError("請至少提供一份履歷")
        register_case(case_id, raw_request.strip().splitlines()[0][:40])
        self.graph.invoke({"case_id": case_id, "raw_request": raw_request, "resumes": resumes}, self._config(case_id))
        return self.pending(case_id)

    def resume(self, case_id: str, response: dict[str, Any]) -> dict[str, Any] | None:
        """送出人工決定，流程從中斷處繼續，回傳下一個關卡（None 代表結束）。"""
        from langgraph.types import Command

        self.graph.invoke(Command(resume=response), self._config(case_id))
        return self.pending(case_id)

    def pending(self, case_id: str) -> dict[str, Any] | None:
        interrupts = self.graph.get_state(self._config(case_id)).interrupts
        return interrupts[0].value if interrupts else None

    def state(self, case_id: str) -> dict[str, Any]:
        return self.graph.get_state(self._config(case_id)).values

    def delete(self, case_id: str) -> None:
        """刪除案件的 State（含履歷與逐字稿內容）；去識別化的稽核日誌依規定保留。"""
        from .tools.store import delete_case

        self.checkpointer.delete_thread(case_id)
        delete_case(case_id)
        shutil.rmtree(self.settings.var_dir / "uploads" / case_id, ignore_errors=True)

    def close(self) -> None:
        self.dispatcher.close()
        self.gateway.close()
        self._conn.close()
