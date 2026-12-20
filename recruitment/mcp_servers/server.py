"""四個 MCP Server 的共同啟動程式。

    python -m recruitment.mcp_servers.server resume_parser

工具實作只有一份（recruitment/tools/），這裡依 gateway.TOOLS 的歸屬註冊成 MCP 工具，
因此也能直接接到 Claude Desktop 等其他 MCP 用戶端。
"""
from __future__ import annotations

import functools
import os
import sys
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from ..config import ROOT
from ..gateway import TOOLS

SERVERS = {
    "resume_parser": "解析履歷、移除隱藏文字與提示注入、遮蔽個資、技能比對",
    "hr_knowledge": "歷史 JD 與題庫向量檢索、職能同義詞、人工修正紀錄、歧視性條件檢查",
    "speech_align": "逐字稿解析、語音轉文字、轉錄疑慮標記",
    "audit_schema": "Schema 驗證、證據引用檢查、雷達圖資料、稽核日誌、HR 通知",
}
INVALID = "[invalid-input] "  # 讓用戶端分辨「輸入有問題」與「暫時性錯誤」


def _allowed_dirs() -> list[Path]:
    extra = os.getenv("ALLOWED_DIRS", "")
    dirs = [ROOT / "data", Path(os.getenv("VAR_DIR") or ROOT / "var"), *filter(None, extra.split(os.pathsep))]
    return [Path(d).expanduser().resolve() for d in dirs]


def _wrap(fn):
    @functools.wraps(fn)  # 保留型別註記，MCP 依此產生輸入 schema
    def tool(**kwargs):
        if "path" in kwargs:  # Server 對外開放時，不可任意讀取主機上的檔案
            p = Path(kwargs["path"]).expanduser().resolve()
            if not any(p.is_relative_to(d) for d in _allowed_dirs()):
                raise ToolError(INVALID + "檔案不在允許的資料夾內（可用 ALLOWED_DIRS 設定）")
        try:
            return fn(**kwargs)
        except ValueError as e:
            raise ToolError(INVALID + str(e)) from e

    return tool


def build_server(name: str) -> MCPServer:
    server = MCPServer(f"mcp-{name.replace('_', '-')}", instructions=SERVERS[name])
    for tool_name, (owner, fn) in TOOLS.items():
        if owner == name:
            server.tool(name=tool_name, description=(fn.__doc__ or tool_name).strip())(_wrap(fn))
    return server


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in SERVERS:
        sys.exit(f"用法：python -m recruitment.mcp_servers.server [{'|'.join(SERVERS)}]")
    build_server(sys.argv[1]).run("stdio")
