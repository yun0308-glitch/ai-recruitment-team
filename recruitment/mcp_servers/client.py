"""MCP 用戶端：每個 Server 第一次使用時以 stdio 啟動，之後重複使用同一條連線。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from mcp import Client, StdioServerParameters

from ..aio import LoopThread
from ..config import ROOT
from ..errors import AgentError
from .server import INVALID

TIMEOUT = 600  # 語音轉錄可能需要數分鐘
# 子程序只取得需要的環境變數，不把 LLM 金鑰傳給工具層
PASS_ENV = ("PATH", "HOME", "LANG", "VAR_DIR", "ALLOWED_DIRS", "EMBEDDING_MODEL", "SYSTEMROOT", "HF_HOME")


class _Connection:
    def __init__(self, name: str):
        self.name = name
        self.ready: asyncio.Future[Client] = asyncio.get_running_loop().create_future()
        self._stop = asyncio.Event()
        # 連線的開啟與關閉必須在同一個 task 內完成
        self._task = asyncio.create_task(self._hold())

    async def _hold(self) -> None:
        env = {k: os.environ[k] for k in PASS_ENV if k in os.environ}
        if os.getenv("EMBEDDING_MODEL", "").startswith("openai:") and "OPENAI_API_KEY" in os.environ:
            env["OPENAI_API_KEY"] = os.environ["OPENAI_API_KEY"]
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "recruitment.mcp_servers.server", self.name], env=env, cwd=str(ROOT)
        )
        try:
            async with Client(params) as client:
                self.ready.set_result(client)
                await self._stop.wait()
        except Exception as e:
            if not self.ready.done():
                self.ready.set_exception(e)

    async def close(self) -> None:
        self._stop.set()
        await asyncio.gather(self._task, return_exceptions=True)


class MCPToolClient:
    def __init__(self) -> None:
        self._loop = LoopThread()
        self._connections: dict[str, _Connection] = {}

    async def _call(self, server: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        conn = self._connections.get(server)
        if conn is None or conn._task.done():  # Server 當掉後，下一次呼叫會重新啟動
            conn = self._connections[server] = _Connection(server)
        client = await conn.ready
        result = await client.call_tool(tool, args)
        text = "".join(getattr(b, "text", "") for b in result.content)
        if result.is_error:
            invalid = INVALID in text
            raise AgentError(text.split(INVALID)[-1], retryable=not invalid)
        return result.structured_content if result.structured_content is not None else json.loads(text)

    def call(self, server: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._loop.run(self._call(server, tool, args), TIMEOUT)
        except AgentError:
            raise
        except Exception as e:
            raise AgentError(f"MCP 工具 {tool} 呼叫失敗：{type(e).__name__}: {e}") from e

    def close(self) -> None:
        async def stop() -> None:
            await asyncio.gather(*(c.close() for c in self._connections.values()))

        self._loop.run(stop(), 15)
        self._loop.close()
