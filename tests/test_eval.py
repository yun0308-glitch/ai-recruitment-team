"""評估程式：額度用完時停止且不產生報告，續跑時不重複呼叫。"""
import sys

import pytest

from evaluation import run_eval
from recruitment.errors import AgentError, QuotaError
from recruitment.llm import LangChainLLM
from recruitment.mock_llm import MockLLM


class Limited(MockLLM):
    left = 0
    calls = 0

    def generate(self, *args):
        if Limited.left == 0:
            raise QuotaError("每日額度已用完")
        Limited.left -= 1
        Limited.calls += 1
        return super().generate(*args)


def test_stops_on_quota_then_resumes(tmp_path, monkeypatch):
    # 每次執行結束後 VAR_DIR 會被程式改掉，因此每輪重新指定
    def run(quota):
        Limited.left = quota
        monkeypatch.setenv("VAR_DIR", str(tmp_path))
        monkeypatch.setenv("LLM_PROVIDER", "fake")
        monkeypatch.setenv("LLM_MODEL", "m1")
        run_eval.main()

    monkeypatch.setattr(run_eval, "build_llm", lambda s: Limited())
    monkeypatch.setattr(sys, "argv", ["run_eval", "--yes", "--repeats", "2"])
    monkeypatch.setattr(run_eval, "exp_robustness", lambda s, o: [])
    out = tmp_path / "eval/m1"
    with pytest.raises(SystemExit, match="續跑"):
        run(20)
    assert not (out / "report.md").exists()
    run(1000)
    assert (out / "report.md").exists()
    total = Limited.calls
    run(0)  # 全部取自 cache，不需要額度
    assert Limited.calls == total == len((out / "cache.jsonl").read_text().splitlines())


@pytest.mark.parametrize("quota_id,kind", [("RequestsPerDayPerProject", QuotaError), ("RequestsPerMinutePerProject", AgentError)])
def test_daily_quota_is_not_retried(monkeypatch, quota_id, kind):
    class Model:
        def with_structured_output(self, schema):
            return self

        def invoke(self, messages):
            raise RuntimeError(f"429 RESOURCE_EXHAUSTED {quota_id}")

    llm = LangChainLLM.__new__(LangChainLLM)
    llm.name, llm._model = "m", Model()
    with pytest.raises(kind) as e:
        llm.generate("t", "s", {}, dict)
    assert e.value.retryable is (kind is AgentError)


def test_identical_retry_asks_again(tmp_path):
    """重試輸入相同時仍要重新詢問；續跑時則依次序取回各自的答案。"""

    class Counter:
        n = 0

        def generate(self, *args):
            self.n += 1
            return {"n": self.n}

    inner, path = Counter(), tmp_path / "cache.jsonl"
    ask = lambda llm: llm.generate("t", "s", {"feedback": ["同樣的錯"]}, dict)["n"]  # noqa: E731
    first = run_eval.ResumableLLM(inner, path)
    assert [ask(first), ask(first)] == [1, 2]
    again = run_eval.ResumableLLM(inner, path)
    assert [ask(again), ask(again)] == [1, 2] and inner.n == 2
