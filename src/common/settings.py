"""One place for every setting. Values come from environment variables or a .env file."""

from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    # --- Language model -------------------------------------------------------
    # "auto" uses OpenAI if its key is set, then Gemini, then the built-in basic mode.
    llm_provider: Literal["auto", "openai", "gemini", "compatible", "basic"] = "auto"
    openai_api_key: str | None = None
    openai_model: str = "gpt-6.2-sol"
    openai_reasoning_effort: Literal["low", "medium", "high"] = "low"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    # Any server that speaks the OpenAI chat API, such as Ollama or llama.cpp.
    compatible_base_url: str = "http://127.0.0.1:11434/v1"
    compatible_api_key: str = "not-needed"
    compatible_model: str = "qwen3.5:4b"
    llm_timeout_seconds: float = 60
    max_tool_rounds: int = 8
    # If the model fails (no credit, rate limit, outage), answer in basic mode and say so.
    fallback_to_basic: bool = True

    # --- Spending limits for a public link --------------------------------------
    max_message_chars: int = 1500
    messages_per_visitor_per_day: int = 60
    messages_total_per_day: int = 400

    # --- Leave rules (ASSUMPTIONS, see README "Assumptions") ----------------------
    approval_threshold_days: int = 2
    carry_forward_cap_days: int = 5
    annual_days: int = 20
    sick_days: int = 10
    casual_days: int = 6

    # --- Services -----------------------------------------------------------------
    hr_api_url: str = "http://127.0.0.1:8001"
    hr_api_token: str = "local-dev-token"
    agent_url: str = "http://127.0.0.1:8002"
    app_timezone: str = "Asia/Kolkata"
    storage_dir: Path = ROOT / "storage"
    # Search threshold: measured with `python scripts/evaluate_search.py`.
    min_similarity: float = 0.23

    @property
    def policies_dir(self) -> Path:
        return ROOT / "data" / "policies"

    @property
    def attrition_csv(self) -> Path:
        return ROOT / "data" / "attrition" / "ibm_hr_attrition.csv"

    @property
    def model_dir(self) -> Path:
        return ROOT / "src" / "ml" / "artifacts"

    @property
    def hr_db_path(self) -> Path:
        return self.storage_dir / "hr.db"

    @property
    def sessions_db_path(self) -> Path:
        return self.storage_dir / "sessions.db"

    @property
    def chroma_dir(self) -> Path:
        return self.storage_dir / "chroma"

    def today(self) -> date:
        return datetime.now(ZoneInfo(self.app_timezone)).date()


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    return settings
