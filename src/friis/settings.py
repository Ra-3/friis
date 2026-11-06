"""Runtime settings, read from FRIIS_* environment variables or .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FRIIS_", env_file=".env", extra="ignore")

    environment: str = "local"
    database_url: str = "postgresql://friis:friis@localhost:5432/finance_risk_db"
    # Tickets: "memory" for tests and running without a database; "postgres" to share
    # them across replicas and keep them across restarts (CR-05).
    ticket_store: Literal["memory", "postgres"] = "memory"
    db_pool_min: int = 1
    db_pool_max: int = 10
    db_wait_timeout_s: float = 5.0  # longest wait for a free connection, then 503
    db_statement_timeout_ms: int = 5000
    policy_path: Path = REPO_ROOT / "config" / "policy_limits.yaml"
    agents_path: Path = REPO_ROOT / "config" / "agents.yaml"
    prompts_dir: Path = REPO_ROOT / "src" / "friis" / "prompts"
    glossary_path: Path = REPO_ROOT / "config" / "glossary.yaml"

    # API
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:8501"]

    # LLM (ADR-004): every LLM call goes to OpenAI gpt-5-mini, pinned to its snapshot.
    # Both tiers use it. The embedding model is not chosen yet.
    llm_provider: str = "openai"
    classifier_model: str = "gpt-5-mini-2025-08-07"
    writer_model: str = "gpt-5-mini-2025-08-07"
    embedding_model: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
