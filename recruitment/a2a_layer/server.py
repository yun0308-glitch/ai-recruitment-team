"""A2A 伺服器：把五個專責 Agent 各自包成獨立的 A2A Agent。

每個 Agent 有自己的 Agent Card：
    http://127.0.0.1:9100/agents/<名稱>/.well-known/agent-card.json
"""
from __future__ import annotations

import asyncio

from a2a.helpers import get_data_parts, new_data_part, new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types.a2a_pb2 import AgentCapabilities, AgentCard, AgentExtension, AgentInterface, AgentSkill
from google.protobuf.json_format import ParseDict
from starlette.applications import Starlette
from starlette.routing import Mount

from ..agents import SPECIALISTS, Agent
from ..config import Settings
from ..contracts import CONTRACT_URI, check_task, describe
from ..errors import AgentError
from ..gateway import ToolGateway
from ..llm import build_llm

JSON = "application/json"


class SpecialistExecutor(AgentExecutor):
    """Task 狀態：submitted → working → completed；資料不足為 input-required；失敗為 failed。"""

    def __init__(self, agent: Agent):
        self.agent = agent

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task = context.current_task
        if task is None:
            task = new_task_from_user_message(context.message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.start_work()
        try:
            parts = get_data_parts(context.message.parts)
            if len(parts) != 1 or not isinstance(parts[0], dict):
                raise AgentError("A2A 訊息必須包含一個 JSON data part", retryable=False)
            check_task(self.agent.name, parts[0])
            result = await asyncio.to_thread(self.agent.execute, parts[0])
        except Exception as e:
            known = isinstance(e, AgentError)
            message = updater.new_agent_message(
                [new_text_part(str(e) if known else f"{type(e).__name__}: {e}")],
                metadata={"retryable": e.retryable if known else True},
            )
            await updater.failed(message)
            return
        await updater.add_artifact([new_data_part(result, media_type=JSON)], name=f"{self.agent.name}_result")
        questions = result["output"].get("clarification_questions")
        if questions:  # 雙向澄清：Task 保持開啟，等 Coordinator 帶著 HR 的回答接續
            await updater.requires_input(updater.new_agent_message([new_text_part("\n".join(questions))]))
        else:
            await updater.complete()

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await TaskUpdater(event_queue, context.task_id, context.context_id).cancel()


def build_card(agent: Agent, base_url: str) -> AgentCard:
    contract = AgentExtension(
        uri=CONTRACT_URI, description="輸入 Task 與輸出 Artifact 的 JSON Schema；不符合輸入契約的委派會被拒絕",
    )
    ParseDict(describe(agent.name), contract.params)
    return AgentCard(
        name=agent.name,
        description=agent.description,
        version="1.0.0",
        supported_interfaces=[
            AgentInterface(
                url=f"{base_url}/agents/{agent.name}/", protocol_binding="JSONRPC", protocol_version="1.0"
            )
        ],
        capabilities=AgentCapabilities(streaming=True, extensions=[contract]),
        default_input_modes=[JSON],
        default_output_modes=[JSON],
        skills=[AgentSkill(id=agent.name, name=agent.name, description=agent.description, tags=["recruitment"])],
    )


def build_app(settings: Settings, base_url: str, llm=None, gateway: ToolGateway | None = None) -> Starlette:
    llm = llm or build_llm(settings)
    gateway = gateway or ToolGateway(settings.tool_backend)
    mounts = []
    for name, cls in SPECIALISTS.items():
        agent = cls(llm, gateway)
        card = build_card(agent, base_url)
        handler = DefaultRequestHandler(
            agent_executor=SpecialistExecutor(agent), task_store=InMemoryTaskStore(), agent_card=card
        )
        mounts.append(
            Mount(f"/agents/{name}", routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")])
        )
    return Starlette(routes=mounts)


def serve(host: str, port: int) -> None:
    import uvicorn

    settings = Settings()
    base_url = f"http://{host}:{port}"
    print(f"A2A Agents 啟動於 {base_url}/agents/<名稱>｜模型 {settings.model_label}｜工具 {settings.tool_backend}")
    for name in SPECIALISTS:
        print(f"  {base_url}/agents/{name}/.well-known/agent-card.json", flush=True)
    uvicorn.run(build_app(settings, base_url), host=host, port=port, log_level="warning")
