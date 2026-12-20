"""Agent 的共同介面：run(task) 收 JSON、回 JSON，因此可在本機或透過 A2A 執行。"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from pydantic import BaseModel, ValidationError

from ..errors import AgentError
from ..gateway import ToolGateway
from ..llm import LLM


# 以 ContextVar 記錄，平行執行的任務才不會混在一起
_tool_calls: ContextVar[list[dict[str, str]] | None] = ContextVar("tool_calls", default=None)


class Agent:
    name: str = ""
    description: str = ""
    system_prompt: str = ""

    def __init__(self, llm: LLM, gateway: ToolGateway):
        self.llm = llm
        self._gateway = gateway

    def tool(self, name: str, **args: Any) -> dict[str, Any]:
        calls = _tool_calls.get()
        if calls is not None:
            calls.append({"tool": name, "server": self._gateway.server_of(name), "via": self._gateway.backend})
        return self._gateway.call(self.name, name, **args)

    def ask(self, task: str, payload: dict[str, Any], schema: type[BaseModel], system: str = "") -> dict[str, Any]:
        """呼叫 LLM 並立即驗證格式，確保後續計算拿到的一定是合法資料。"""
        output = self.llm.generate(task, system or self.system_prompt, payload, schema)
        try:
            return schema.model_validate(output).model_dump()
        except ValidationError as e:
            detail = "；".join(f"{'.'.join(map(str, x['loc']))}：{x['msg']}" for x in e.errors()[:5])
            raise AgentError(f"輸出不符合 {schema.__name__} 格式：{detail}") from e

    def execute(self, task: dict[str, Any]) -> dict[str, Any]:
        """執行 run 並附上這次用過的工具，供稽核與介面顯示。"""
        token = _tool_calls.set([])
        try:
            return {**self.run(task), "tools": _tool_calls.get()}
        finally:
            _tool_calls.reset(token)

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        """回傳 {"output": 正式輸出, "context": 供後續檢查使用的附帶資料}。"""
        raise NotImplementedError
