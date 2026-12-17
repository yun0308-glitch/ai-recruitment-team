"""系統設定：全部由環境變數（或 .env）讀取。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass
class Settings:
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER") or "mock")
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL") or "")
    tool_backend: str = field(default_factory=lambda: os.getenv("TOOL_BACKEND") or "local")
    agent_backend: str = field(default_factory=lambda: os.getenv("AGENT_BACKEND") or "local")
    a2a_base_url: str = field(
        default_factory=lambda: os.getenv("A2A_BASE_URL") or "http://127.0.0.1:9100"
    )
    max_retries: int = field(default_factory=lambda: int(os.getenv("MAX_RETRIES") or 2))
    var_dir: Path = field(default_factory=lambda: Path(os.getenv("VAR_DIR") or ROOT / "var"))

    def __post_init__(self) -> None:
        if not self.llm_model and self.llm_provider == "anthropic":
            self.llm_model = "claude-sonnet-5-5"
        self.var_dir = Path(self.var_dir)
        self.var_dir.mkdir(parents=True, exist_ok=True)

    @property
    def checkpoint_db(self) -> Path:
        return self.var_dir / "checkpoints.sqlite"

    @property
    def model_label(self) -> str:
        return "mock（離線規則引擎）" if self.llm_provider == "mock" else f"{self.llm_provider}:{self.llm_model}"
