"""Runtime settings, read from FRIIS_* environment variables or .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FRIIS_", env_file=".env", extra="ignore")

    environment: str = "local"
    # The primary database: Neon, through its direct URL (.env). The fallback is a
    # PostgreSQL used only when the primary does not answer at startup; FRIIS warns
    # before it switches (db/failover.py). Unset: no failover, nothing is probed.
    database_url: str = "postgresql://friis:friis@localhost:5432/finance_risk_db"
    fallback_database_url: str | None = None
    db_probe_timeout_s: float = 10.0  # long enough for a Neon compute waking from zero
    # Tickets: "memory" for tests and running without a database; "postgres" to share
    # them across replicas and keep them across restarts (CR-05).
    ticket_store: Literal["memory", "postgres"] = "memory"
    db_pool_min: int = 1
    db_pool_max: int = 10
    db_wait_timeout_s: float = 5.0  # longest wait for a free connection, then 503
    db_statement_timeout_ms: int = 5000
    # A pooled connection unused this long is tested before use (Neon drops idle ones).
    db_check_idle_after_s: float = 30.0
    policy_path: Path = REPO_ROOT / "config" / "policy_limits.yaml"
    agents_path: Path = REPO_ROOT / "config" / "agents.yaml"
    prompts_dir: Path = REPO_ROOT / "src" / "friis" / "prompts"
    glossary_path: Path = REPO_ROOT / "config" / "glossary.yaml"

    # Short-term memory (Task 18, docs/memory-strategy.md).
    memory_window_exchanges: int = 5
    memory_max_chars: int = 6000  # about 1,500 tokens
    memory_retention_days: int = 30

    # Logs (Task 20): JSON lines on stderr by default; text is easier to read locally.
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"

    # API
    api_prefix: str = "/api/v1"
    # The web client's origins, named one by one (never "*"). The default is the React
    # client's dev server (frontend/, Vite); set FRIIS_CORS_ORIGINS to the deployed
    # site, for example '["https://<user>.github.io"]'.
    cors_origins: list[str] = ["http://localhost:5173"]

    # LLM (ADR-004): every LLM call goes to gpt-5-mini, pinned to its snapshot, on Azure
    # OpenAI or OpenAI (llm.endpoint reads their keys). Both tiers use it. These are
    # FRIIS's names for prices and reports; Azure deployment names are set apart.
    llm_provider: str = "openai"
    classifier_model: str = "gpt-5-mini-2025-08-07"
    writer_model: str = "gpt-5-mini-2025-08-07"
    embedding_model: str | None = None
    # External context for the agents (ADR-008): web search for A6. Off by default, so
    # FRIIS answers from its own documents and data unless this is set.
    external_tools: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
