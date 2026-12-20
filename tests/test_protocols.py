"""MCP 與 A2A：以真實的子程序／HTTP 伺服器測試，不使用假物件。"""
import socket
import threading
import time
from dataclasses import replace

import httpx
import pytest
import uvicorn

from recruitment.a2a_layer.client import A2AAgentClient
from recruitment.agents import SPECIALISTS
from recruitment.config import ROOT
from recruitment.contracts import CONTRACTS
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
        used = {
            (r["actor"], t["server"]) for r in read_audit("t") if r["event"] == "agent_run"
            for t in r["payload"]["result"]["tools"] if t["via"] == "mcp"
        }
        assert {
            ("job_requirement", "mcp-hr-knowledge"), ("resume_screening", "mcp-resume-parser"),
            ("resume_screening", "mcp-hr-knowledge"), ("interview_planner", "mcp-hr-knowledge"),
            ("interview_recorder", "mcp-speech-align"), ("evaluation", "mcp-audit-schema"),
        } <= used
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
        contract = card["capabilities"]["extensions"][0]["params"]
        task, output = CONTRACTS[name]
        assert set(contract["input"]["required"]) == set(task.model_json_schema()["required"])
        assert contract["output"]["title"] == output.__name__


def test_a2a_rejects_task_that_breaks_contract(a2a_server):
    client = A2AAgentClient(a2a_server())
    try:
        with pytest.raises(AgentError, match="輸入契約.*raw_request") as e:
            client.run("job_requirement", "t", "jd:case", {"feedback": []})
        assert e.value.retryable is False
    finally:
        client.close()


def test_missing_competency_is_reworked_over_a2a(settings, a2a_server):
    url = a2a_server(FaultyLLM(MockLLM(), "missing_competency"))
    s = RecruitmentSystem(replace(settings, agent_backend="a2a", a2a_base_url=url))
    drive(s)
    s.close()
    rows = [r for r in read_audit("t") if r["unit"] == "plan:C01" and r["event"] != "human_decision"]
    assert [r["event"] for r in rows] == ["agent_run", "returned_for_rework", "agent_run", "accepted"]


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
