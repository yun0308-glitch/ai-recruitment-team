"""派工：Coordinator 呼叫專責 Agent 的唯一入口，可切換本機執行或 A2A。"""
from __future__ import annotations

import time
from typing import Any

from .agents import SPECIALISTS
from .config import Settings
from .errors import AgentError
from .gateway import ToolGateway
from .llm import LLM


class Dispatcher:
    def __init__(self, settings: Settings, llm: LLM, gateway: ToolGateway):
        if settings.agent_backend not in ("local", "a2a"):
            raise ValueError(f"AGENT_BACKEND 只能是 local 或 a2a，收到 {settings.agent_backend!r}")
        self.gateway = gateway
        self._remote = None
        self._agents = {}
        if settings.agent_backend == "a2a":
            from .a2a_layer.client import A2AAgentClient

            self._remote = A2AAgentClient(settings.a2a_base_url)
        else:
            self._agents = {name: cls(llm, gateway) for name, cls in SPECIALISTS.items()}

    def run(self, agent: str, case_id: str, unit: str, task: dict[str, Any]) -> dict[str, Any]:
        """執行一次任務。錯誤轉成資料回傳，由 Coordinator 決定重試或轉交。"""
        start = time.perf_counter()
        try:
            if self._remote:
                result = self._remote.run(agent, case_id, unit, task)
            else:
                result = self._agents[agent].execute(task)
        except AgentError as e:
            result = {"error": str(e), "retryable": e.retryable}
        except Exception as e:  # 未預期的錯誤也不可讓整個招募案中斷
            result = {"error": f"{type(e).__name__}: {e}", "retryable": True}
        # 原始逐字稿與檔案路徑可能含個資，稽核只記其餘輸入
        inputs = {k: v for k, v in task.items() if k not in ("interview", "resume_path")}
        self.gateway.call(
            "coordinator", "write_audit", case_id=case_id, actor=agent, event="agent_run", unit=unit,
            payload={"input": inputs, "result": result, "seconds": round(time.perf_counter() - start, 3)},
        )
        return result

    def close(self) -> None:
        if self._remote:
            self._remote.close()
