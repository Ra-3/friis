"""Application factory: the one place that wires settings, middleware, errors and routers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from friis import __version__
from friis.agents.budgets import load_budgets
from friis.api.errors import register_error_handlers
from friis.api.middleware import REQUEST_ID_HEADER, RESPONSE_TIME_HEADER, RequestContextMiddleware
from friis.api.routers import escalations, health, policy, queries, tools
from friis.escalation.repository import InMemoryEscalationRepository
from friis.policy import load_policy
from friis.prompts import load_prompts
from friis.retrieval.query import load_glossary
from friis.settings import Settings, get_settings

DESCRIPTION = """
Cited, SLO-bound answers to portfolio-risk and investment-policy questions.
Every number comes from a deterministic tool, every claim cites its source, and
every high-risk or uncertain case goes to a person. FRIIS approves nothing.

Synthetic data only; advisory, not investment advice.
"""

OPENAPI_TAGS = [
    {"name": "health", "description": "Liveness, readiness and version probes."},
    {"name": "queries", "description": "Ask a question; get a cited answer or a handoff."},
    {"name": "escalations", "description": "Human sign-off queue (reviewer roles only)."},
    {"name": "policy", "description": "Policy limits and triggers, each with its clause."},
    {"name": "tools", "description": "The deterministic tools the agents call."},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Fail fast: refuse to start with a broken policy, budget, prompt or glossary file.
    load_policy()
    load_budgets()
    load_prompts()
    load_glossary()
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="FRIIS API",
        version=__version__,
        description=DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.escalations = InMemoryEscalationRepository()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-FRIIS-Role", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER, RESPONSE_TIME_HEADER],
    )
    app.add_middleware(RequestContextMiddleware)  # outermost: every response gets an ID
    register_error_handlers(app)

    app.include_router(health.router)
    for router in (
        health.version_router,
        queries.router,
        escalations.router,
        policy.router,
        tools.router,
    ):
        app.include_router(router, prefix=settings.api_prefix)
    return app
