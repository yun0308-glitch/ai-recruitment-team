"""Agent 的共同介面：run(task) 收 JSON、回 JSON，因此可在本機或透過 A2A 執行。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from ..errors import AgentError
from ..gateway import ToolGateway
from ..llm import LLM


class Agent:
    name: str = ""
    description: str = ""
    system_prompt: str = ""

    def __init__(self, llm: LLM, gateway: ToolGateway):
        self.llm = llm
        self._gateway = gateway

    def tool(self, name: str, **args: Any) -> dict[str, Any]:
        return self._gateway.call(self.name, name, **args)

    def ask(self, task: str, payload: dict[str, Any], schema: type[BaseModel]) -> dict[str, Any]:
        """呼叫 LLM 並立即驗證格式，確保後續計算拿到的一定是合法資料。"""
        output = self.llm.generate(task, self.system_prompt, payload, schema)
        try:
            return schema.model_validate(output).model_dump()
        except ValidationError as e:
            detail = "；".join(f"{'.'.join(map(str, x['loc']))}：{x['msg']}" for x in e.errors()[:5])
            raise AgentError(f"輸出不符合 {schema.__name__} 格式：{detail}") from e

    def run(self, task: dict[str, Any]) -> dict[str, Any]:
        """回傳 {"output": 正式輸出, "context": 供後續檢查使用的附帶資料}。"""
        raise NotImplementedError
