"""Runtime settings, read from FRIIS_* environment variables or .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FRIIS_", env_file=".env", extra="ignore")

    environment: str = "local"
    database_url: str = "postgresql://friis:friis@localhost:5432/finance_risk_db"
    policy_path: Path = REPO_ROOT / "config" / "policy_limits.yaml"
    agents_path: Path = REPO_ROOT / "config" / "agents.yaml"
    prompts_dir: Path = REPO_ROOT / "src" / "friis" / "prompts"
    glossary_path: Path = REPO_ROOT / "config" / "glossary.yaml"

    # API
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:8501"]

    # Provider and models are chosen in the Sprint 2 ADR.
    llm_provider: str | None = None
    classifier_model: str | None = None
    writer_model: str | None = None
    embedding_model: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
