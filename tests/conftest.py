import pytest

from recruitment.config import Settings


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """每個測試使用獨立資料夾，且一律離線，不呼叫付費 API。"""
    monkeypatch.setenv("VAR_DIR", str(tmp_path))
    for key, value in {"LLM_PROVIDER": "mock", "TOOL_BACKEND": "local", "AGENT_BACKEND": "local", "MAX_RETRIES": "2"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)


@pytest.fixture
def settings():
    return Settings()
