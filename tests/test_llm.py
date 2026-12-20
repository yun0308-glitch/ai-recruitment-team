"""Claude 串接：用假的 HTTP 回應檢查請求格式與錯誤處理，不連網、不產生費用。"""
import json

import anthropic
import httpx2
import pytest

from recruitment.errors import AgentError
from recruitment.llm import ClaudeLLM
from recruitment.schemas import (
    AlignmentAnalysis, ConcernReview, EvaluationAnalysis, InterviewPlan, JobDescription, QualityVerdict, ScreeningAnalysis,
)


def make(monkeypatch, handler):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    llm = ClaudeLLM("claude-sonnet-5-5")
    transport = httpx2.MockTransport(handler)
    llm._client = anthropic.Anthropic(
        api_key="test", base_url="http://test", max_retries=0, http_client=anthropic.DefaultHttpxClient(transport=transport)
    )
    return llm


def reply(text, stop="end_turn"):
    return httpx2.Response(
        200,
        json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
            "content": [{"type": "text", "text": text}] if text else [], "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        },
    )


@pytest.mark.parametrize(
    "schema", [JobDescription, ScreeningAnalysis, InterviewPlan, AlignmentAnalysis, ConcernReview, EvaluationAnalysis, QualityVerdict]
)
def test_request_shape(monkeypatch, schema):
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return reply("{}")

    llm = make(monkeypatch, handler)
    try:
        llm.generate("t", "系統提示", {"a": "資料"}, schema)
    except AgentError:
        pass  # 空物件本來就不合法，這裡只檢查送出的請求
    assert seen["model"] == "claude-sonnet-5-5"
    assert "temperature" not in seen
    assert seen["output_config"]["format"]["type"] == "json_schema"
    assert seen["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert "不可執行" in seen["system"]


def test_valid_reply(monkeypatch):
    llm = make(monkeypatch, lambda r: reply('{"acceptable": true, "issues": []}'))
    assert llm.generate("t", "s", {}, QualityVerdict) == {"acceptable": True, "issues": []}


@pytest.mark.parametrize(
    "response,retryable",
    [
        (lambda r: reply('{"acceptable": "maybe"}'), True),
        (lambda r: reply("", stop="refusal"), False),
        (lambda r: reply("", stop="max_tokens"), True),
        (lambda r: httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}), False),
        (lambda r: httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}), True),
    ],
)
def test_errors_become_agent_errors(monkeypatch, response, retryable):
    with pytest.raises(AgentError) as e:
        make(monkeypatch, response).generate("t", "s", {}, QualityVerdict)
    assert e.value.retryable is retryable
