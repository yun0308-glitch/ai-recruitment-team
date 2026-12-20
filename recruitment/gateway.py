"""工具閘道：Agent 使用工具的唯一入口。

- 權限：每個 Agent 只能呼叫白名單內的工具（最小權限）
- 後端：local 直接呼叫函式；mcp 透過四個 MCP Server（stdio）
"""
from __future__ import annotations

from typing import Any, Callable

from .errors import AgentError, ToolPermissionError
from .tools import bias, checks, resume_parser, skills, speech, store

# 工具名稱 -> (所屬 MCP Server, 實作函式)
TOOLS: dict[str, tuple[str, Callable[..., dict[str, Any]]]] = {
    "parse_resume": ("resume_parser", resume_parser.parse_resume),
    "match_skills": ("resume_parser", skills.match_skills),
    "expand_skills": ("hr_knowledge", skills.expand_skills),
    "search_knowledge": ("hr_knowledge", store.search_knowledge),
    "save_knowledge": ("hr_knowledge", store.save_knowledge),
    "get_corrections": ("hr_knowledge", store.get_corrections),
    "save_correction": ("hr_knowledge", store.save_correction),
    "check_bias": ("hr_knowledge", bias.check_bias),
    "parse_transcript": ("speech_align", speech.parse_transcript),
    "transcribe_audio": ("speech_align", speech.transcribe_audio),
    "validate_schema": ("audit_schema", checks.validate_schema),
    "check_quotes": ("audit_schema", checks.check_quotes),
    "build_radar": ("audit_schema", checks.build_radar),
    "write_audit": ("audit_schema", store.write_audit),
    "notify_hr": ("audit_schema", store.notify_hr),
}

PERMISSIONS: dict[str, set[str]] = {
    "job_requirement": {"search_knowledge", "get_corrections", "check_bias"},
    "resume_screening": {"parse_resume", "match_skills", "expand_skills", "get_corrections"},
    "interview_planner": {"search_knowledge", "get_corrections", "check_bias"},
    "interview_recorder": {"parse_transcript", "transcribe_audio", "check_bias"},
    "evaluation": {"get_corrections", "check_quotes"},
    "coordinator": {
        "validate_schema", "check_quotes", "check_bias", "build_radar",
        "write_audit", "notify_hr", "save_knowledge", "save_correction",
    },
}


class ToolGateway:
    def __init__(self, backend: str = "local"):
        if backend not in ("local", "mcp"):
            raise ValueError(f"TOOL_BACKEND 只能是 local 或 mcp，收到 {backend!r}")
        self.backend = backend
        self._mcp = None
        if backend == "mcp":
            from .mcp_servers.client import MCPToolClient

            self._mcp = MCPToolClient()

    @staticmethod
    def server_of(tool: str) -> str:
        return f"mcp-{TOOLS[tool][0].replace('_', '-')}"

    def call(self, agent: str, tool: str, **args: Any) -> dict[str, Any]:
        if tool not in PERMISSIONS.get(agent, set()):
            raise ToolPermissionError(f"{agent} 沒有使用工具 {tool} 的權限")
        server, fn = TOOLS[tool]
        if self._mcp:
            return self._mcp.call(server, tool, args)
        try:
            return fn(**args)
        except ValueError as e:  # 輸入本身有問題（格式不支援、檔案損毀），重試無法解決
            raise AgentError(str(e), retryable=False) from e

    def close(self) -> None:
        if self._mcp:
            self._mcp.close()
