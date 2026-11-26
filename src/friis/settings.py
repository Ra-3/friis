"""Runtime settings, read from FRIIS_* environment variables or .env."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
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

    # Short-term memory (Task 18, docs/architecture.md, section 7).
    memory_window_exchanges: int = 5
    memory_max_chars: int = 6000  # about 1,500 tokens
    memory_retention_days: int = 30

    # Logs (Task 20): JSON lines on stderr by default; text is easier to read locally.
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"

    # Login (ADR-005 step 6, Task 43). "header": the role is the X-FRIIS-Role header a
    # caller writes, for tests and local demos only (CR-06). "auth0": the user logs in
    # at Auth0 and every request carries its access token (auth/auth0.py). "jwt": FRIIS's
    # own users table and tokens (POST /api/v1/auth/token), where there is no Auth0.
    auth_mode: Literal["header", "jwt", "auth0"] = "header"
    jwt_secret: SecretStr | None = None  # FRIIS_JWT_SECRET: from the environment only
    token_minutes: int = Field(30, ge=5, le=480)
    # Auth0 (FRIIS_AUTH_MODE=auth0). None of these is a secret: the tenant's domain, this
    # API's identifier there (the token's audience), the web client's application ID
    # (the API hands all three to the web client), and the claim an Auth0 Action writes
    # the user's FRIIS role into.
    auth0_domain: str | None = None  # e.g. dev-abc123.us.auth0.com
    auth0_audience: str | None = None  # e.g. https://friis-api
    auth0_client_id: str | None = None
    auth0_role_claim: str = "https://friis.example/role"
    # The claim holding the portfolio manager a user is, by the name in the data
    # (portfolios.portfolio_manager): which portfolios they may read (Task 44).
    auth0_manager_claim: str = "https://friis.example/portfolio_manager"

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

    @model_validator(mode="after")
    def _login_needs_a_key_and_users(self) -> "Settings":
        """JWT mode refuses to start without a strong key or a users table to check."""
        if self.auth_mode == "jwt":
            key = self.jwt_secret.get_secret_value() if self.jwt_secret else ""
            if len(key) < 32:
                raise ValueError("FRIIS_AUTH_MODE=jwt needs FRIIS_JWT_SECRET, 32+ characters")
            if self.ticket_store != "postgres":
                raise ValueError("FRIIS_AUTH_MODE=jwt needs FRIIS_TICKET_STORE=postgres (users)")
        if self.auth_mode == "auth0":
            needed = {
                "FRIIS_AUTH0_DOMAIN": self.auth0_domain,
                "FRIIS_AUTH0_AUDIENCE": self.auth0_audience,
                "FRIIS_AUTH0_CLIENT_ID": self.auth0_client_id,
            }
            missing = [name for name, value in needed.items() if not value]
            if missing:
                raise ValueError(f"FRIIS_AUTH_MODE=auth0 needs {', '.join(missing)}")
            # A bare host: the issuer and the keys' address are built from it.
            if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", self.auth0_domain or ""):
                raise ValueError(
                    "FRIIS_AUTH0_DOMAIN is the tenant's host only, e.g. dev-abc123.us.auth0.com"
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
