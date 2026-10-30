"""Runtime settings, read from FRIIS_* environment variables or .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FRIIS_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://friis:friis@localhost:5432/finance_risk_db"
    policy_path: Path = REPO_ROOT / "config" / "policy_limits.yaml"

    # Provider and models are chosen in the Sprint 2 ADR.
    llm_provider: str | None = None
    classifier_model: str | None = None
    writer_model: str | None = None
    embedding_model: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
