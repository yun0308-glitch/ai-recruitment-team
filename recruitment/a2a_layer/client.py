"""Coordinator 端的 A2A 用戶端：讀取 Agent Card、委派 Task、取回 Artifact。"""
from __future__ import annotations

import uuid
from typing import Any

import httpx
from a2a.client import A2AClientError, Client, ClientConfig, ClientFactory
from a2a.helpers import get_data_parts, get_message_text, new_data_message
from a2a.types.a2a_pb2 import Role, SendMessageRequest, TaskState
from google.protobuf.json_format import MessageToDict

from ..agents import SPECIALISTS
from ..aio import LoopThread
from ..errors import AgentError

TIMEOUT = 600


def fetch_cards(base_url: str, timeout: float = 2) -> dict[str, dict[str, Any]]:
    """讀取各 Agent 的 Agent Card；連不上的不會出現在結果中。"""
    cards = {}
    with httpx.Client(timeout=timeout) as http:
        for name in SPECIALISTS:
            try:
                r = http.get(f"{base_url.rstrip('/')}/agents/{name}/.well-known/agent-card.json")
                r.raise_for_status()
                cards[name] = r.json()
            except (httpx.HTTPError, ValueError):
                continue
    return cards


class A2AAgentClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self._loop = LoopThread()
        self._http: httpx.AsyncClient | None = None
        self._clients: dict[str, Client] = {}
        # 等待補充資料的 Task：(案件, 單位) -> (task_id, context_id)
        self._open_tasks: dict[tuple[str, str], tuple[str, str]] = {}

    async def _client(self, agent: str) -> Client:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=TIMEOUT)
        if agent not in self._clients:
            factory = ClientFactory(ClientConfig(httpx_client=self._http, streaming=True))
            self._clients[agent] = await factory.create_from_url(f"{self.base_url}/agents/{agent}")
        return self._clients[agent]

    async def _run(self, agent: str, case_id: str, unit: str, task: dict[str, Any]) -> dict[str, Any]:
        client = await self._client(agent)
        key = (case_id, unit)
        task_id, context_id = self._open_tasks.pop(key, (None, None))
        message = new_data_message(
            task, media_type="application/json", role=Role.ROLE_USER,
            task_id=task_id, context_id=context_id or str(uuid.uuid4()),
        )
        result, states, final = None, [], None
        async for event in client.send_message(SendMessageRequest(message=message)):
            kind = event.WhichOneof("payload")
            if kind == "artifact_update":
                result = get_data_parts(event.artifact_update.artifact.parts)[0]
            elif kind == "task":
                task_id, context_id = event.task.id, event.task.context_id
                final = event.task.status
                for a in event.task.artifacts:
                    result = get_data_parts(a.parts)[0]
            elif kind == "status_update":
                final = event.status_update.status
            if final:
                name = TaskState.Name(final.state).removeprefix("TASK_STATE_").lower()
                if not states or states[-1] != name:
                    states.append(name)

        if final is None:
            raise AgentError("A2A Agent 沒有回報 Task 狀態")
        if final.state == TaskState.TASK_STATE_FAILED:
            meta = MessageToDict(final.message.metadata)
            raise AgentError(get_message_text(final.message), retryable=bool(meta.get("retryable", True)))
        if result is None:
            raise AgentError(f"A2A Task 結束但沒有 Artifact（狀態 {states[-1]}）")
        if final.state == TaskState.TASK_STATE_INPUT_REQUIRED:
            self._open_tasks[key] = (task_id, context_id)
        result["a2a"] = {"task_id": task_id, "states": states}
        return result

    def run(self, agent: str, case_id: str, unit: str, task: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._loop.run(self._run(agent, case_id, unit, task), TIMEOUT)
        except AgentError:
            raise
        except (A2AClientError, httpx.HTTPError, TimeoutError) as e:
            raise AgentError(f"無法連線到 A2A Agent {agent}（{self.base_url}）：{type(e).__name__}: {e}") from e

    def close(self) -> None:
        async def stop() -> None:
            if self._http:
                await self._http.aclose()

        self._loop.run(stop(), 10)
        self._loop.close()
