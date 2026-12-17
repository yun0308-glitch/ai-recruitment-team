"""MCP 與 A2A：以真實的子程序／HTTP 伺服器測試，不使用假物件。"""
import socket
import threading
import time
from dataclasses import replace

import httpx
import pytest
import uvicorn

from recruitment.agents import SPECIALISTS
from recruitment.config import ROOT
from recruitment.errors import AgentError
from recruitment.faults import FaultyLLM
from recruitment.gateway import ToolGateway
from recruitment.graph import RecruitmentSystem
from recruitment.mock_llm import MockLLM
from recruitment.tools.store import read_audit
from tests.test_flow import ALL_GATES, drive


def test_mcp_full_flow(settings):
    s = RecruitmentSystem(replace(settings, tool_backend="mcp"))
    try:
        seen, _ = drive(s)
        assert seen == ALL_GATES
        assert set(s.gateway._mcp._connections) == {"resume_parser", "hr_knowledge", "speech_align", "audit_schema"}
    finally:
        s.close()


def test_mcp_blocks_paths_outside_allowed_folders():
    gw = ToolGateway("mcp")
    try:
        with pytest.raises(AgentError, match="不在允許的資料夾") as e:
            gw.call("resume_screening", "parse_resume", path=str(ROOT.parent / "x.pdf"))
        assert e.value.retryable is False
    finally:
        gw.close()


@pytest.fixture
def a2a_server(settings):
    from recruitment.a2a_layer.server import build_app

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    running = []

    def start(llm=None):
        app = build_app(settings, url, llm=llm or MockLLM())
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.05)
        running.append(server)
        return url

    yield start
    for server in running:
        server.should_exit = True


def test_agent_cards(a2a_server):
    url = a2a_server()
    for name in SPECIALISTS:
        card = httpx.get(f"{url}/agents/{name}/.well-known/agent-card.json").json()
        assert card["name"] == name and card["skills"]


def test_a2a_full_flow_with_clarification(settings, a2a_server):
    s = RecruitmentSystem(replace(settings, agent_backend="a2a", a2a_base_url=a2a_server()))
    seen, _ = drive(s)
    s.close()
    assert seen == ALL_GATES
    runs = [r["payload"]["result"]["a2a"] for r in read_audit("t") if r["event"] == "agent_run"]
    assert runs[0]["states"][-1] == "input_required"
    assert runs[1]["states"][-1] == "completed" and runs[1]["task_id"] == runs[0]["task_id"]


def test_a2a_failure_is_reported_and_retried(settings, a2a_server):
    url = a2a_server(FaultyLLM(MockLLM(), "always_fail"))
    s = RecruitmentSystem(replace(settings, agent_backend="a2a", a2a_base_url=url))
    _, gate = drive(s, until="escalation")
    s.close()
    assert gate["view"]["plan:C02"]["issues"] == ["模擬外部 API 中斷"]


def test_a2a_server_down_escalates(settings):
    s = RecruitmentSystem(replace(settings, agent_backend="a2a", a2a_base_url="http://127.0.0.1:1"))
    _, gate = drive(s, until="escalation")
    s.close()
    assert "無法連線" in gate["view"]["jd:case"]["issues"][0]
