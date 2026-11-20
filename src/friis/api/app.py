"""Application factory: the one place that wires settings, middleware, errors and routers."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from friis import __version__
from friis.agents.budgets import load_budgets
from friis.api import examples
from friis.api.errors import PROBLEM_JSON, PROBLEM_RESPONSE, register_error_handlers
from friis.api.middleware import REQUEST_ID_HEADER, RESPONSE_TIME_HEADER, RequestContextMiddleware
from friis.api.routers import escalations, health, ops, planned, policy, queries, threads, tools
from friis.db.failover import choose_database
from friis.db.pool import make_pool
from friis.escalation.postgres import PostgresEscalationRepository
from friis.escalation.repository import EscalationRepository, InMemoryEscalationRepository
from friis.llm.client import client_from_environment
from friis.memory import InMemoryThreadMemory, PostgresThreadMemory
from friis.observability.langfuse_trace import observer_from_environment
from friis.observability.metrics import Metrics
from friis.observability.ops_feed import ObservedEscalations, OpsFeed
from friis.observability.tracing import Tracer, configure_logging, log_span
from friis.orchestration.graph import GraphDeps, LazyRetriever, build_graph, web_context
from friis.policy import load_policy
from friis.prompts import load_prompts
from friis.retrieval.query import load_glossary
from friis.settings import Settings, get_settings

log = logging.getLogger("friis.api")

DESCRIPTION = """
Cited, SLO-bound answers to portfolio-risk and investment-policy questions.
Every number comes from a deterministic tool, every claim cites its source, and
every high-risk or uncertain case goes to a person. FRIIS approves nothing.

Synthetic data only; advisory, not investment advice.

**Build status, Nov 12, 2026**

- **Live and tested:** probes and Prometheus metrics, the human sign-off queue
  (tickets in PostgreSQL), the deterministic tools, the policy reference, the live
  operations feed and conversation history.
- **Prototype 1 (Task 23):** questions run through the agent graph. Until the LLM key
  is added, an offline stand-in classifies by keyword and drafts extractively: every
  line quotes a cited clause or a tool result, and the answer says so.
- **To be completed:** the endpoints in the *to be completed* section (login, payments,
  document ingestion). Each answers **501 Not Implemented** and names the step that
  builds it.

Choose a role with **Authorize** (`portfolio_manager`, `risk_manager`,
`compliance_officer` or `cio`) until login exists.
"""

OPENAPI_TAGS = [
    {"name": "health", "description": "Liveness, readiness, version and Prometheus metrics."},
    {
        "name": "queries",
        "description": "Ask a question; get a cited answer or a handoff. "
        "The only endpoints that reach the LLM (gpt-5-mini).",
    },
    {"name": "threads", "description": "Conversation history: the short-term memory."},
    {"name": "escalations", "description": "Human sign-off queue (reviewer roles only)."},
    {"name": "policy", "description": "Policy limits and triggers, each with its clause."},
    {"name": "tools", "description": "The deterministic tools the agents call."},
    {"name": "ops", "description": "Live operations feed for reviewers (SSE), redacted."},
    {
        "name": planned.TAG,
        "description": "Designed, not built yet: each answers 501 Not Implemented and names "
        "the step that builds it (ADR-005).",
    },
]


# Every response carries these, a 500 included (api/middleware.py).
RESPONSE_HEADERS = {
    REQUEST_ID_HEADER: {
        "description": "The caller's X-Request-ID if it is safe, otherwise a new one",
        "schema": {"type": "string"},
    },
    RESPONSE_TIME_HEADER: {
        "description": "Time the service took, in milliseconds",
        "schema": {"type": "string"},
    },
}


BAD_REQUEST = {
    "description": "Bad Request: the body is not valid JSON",
    "content": {PROBLEM_JSON: {"schema": {"$ref": "#/components/schemas/ProblemDetail"}}},
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Fail fast: refuse to start with a broken policy, budget, prompt or glossary file.
    load_policy()
    load_budgets()
    load_prompts()
    load_glossary()
    pool = app.state.db_pool
    if pool is not None:
        # Do not wait: with the database down the service still starts, /ready says
        # why it is not ready, and requests that need the database get a 503.
        await pool.open(wait=False)
    # Build the search index now, in the background, so the first question after a
    # deploy does not pay for it (Task 29). A failure is retried by that question.
    retriever: LazyRetriever | None = app.state.retriever
    warm = (
        asyncio.create_task(_warm(retriever, app.state.tracer)) if retriever is not None else None
    )
    try:
        yield
    finally:
        if warm is not None:
            warm.cancel()
            with suppress(asyncio.CancelledError):
                await warm
        if pool is not None:
            await pool.close()
        if app.state.langfuse is not None:
            # Close startup/request spans before flushing their buffered observations.
            await asyncio.to_thread(app.state.langfuse.shutdown)


async def _warm(retriever: LazyRetriever, tracer: Tracer) -> None:
    try:
        with tracer.span("retrieval.warmup", scope="startup") as span:
            span.content["input"] = {"scope": "startup"}
            built = await retriever.warm()
            span.content["output"] = {"index_ready": built is not None}
    except Exception as exc:  # startup never fails on this; the first question retries
        log.warning("search index not built at startup: %s", type(exc).__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="FRIIS API",
        version=__version__,
        description=DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
        responses={500: PROBLEM_RESPONSE | examples.SERVER_PROBLEMS[500]},
        swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True},
    )
    app.state.settings = settings
    app.state.metrics = metrics = Metrics()
    app.state.ops_feed = feed = OpsFeed()
    # Traces also go to Langfuse when its keys are set and accepted (Task 20).
    app.state.langfuse = langfuse = observer_from_environment()
    app.state.tracer = tracer = Tracer(
        sinks=[log_span, metrics.observe_span], observers=[langfuse] if langfuse else None
    )
    configure_logging(settings.log_level, settings.log_format)
    store: EscalationRepository
    if settings.ticket_store == "postgres":
        # Neon first; the fallback only if Neon does not answer now. The warning is
        # logged before the pool exists, so it always precedes the switch.
        app.state.database = database = choose_database(settings)
        if database.warning:
            log.warning(database.warning)
        app.state.db_pool = pool = make_pool(settings, database.url)
        store = PostgresEscalationRepository(pool)
        app.state.memory = PostgresThreadMemory(pool)
    else:
        app.state.database = None
        app.state.db_pool = None
        store = InMemoryEscalationRepository()
        app.state.memory = InMemoryThreadMemory()
    app.state.escalations = ObservedEscalations(store, feed, metrics)
    # Prototype 1 (Task 23): gpt-5-mini on Azure OpenAI or OpenAI, else the offline
    # stand-in. Half an Azure configuration stops startup here (llm.endpoint).
    pool = app.state.db_pool
    app.state.retriever = LazyRetriever(pool) if pool is not None else None
    app.state.graph = build_graph(
        GraphDeps(
            llm=client_from_environment(settings.writer_model),
            escalations=app.state.escalations,
            pool=pool,
            retriever=app.state.retriever,
            metrics=metrics,
            tracer=tracer,
            memory=app.state.memory,
            web_search=web_context if settings.external_tools else None,
            tool_timeout_s=settings.db_statement_timeout_ms / 1000,
        )
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-FRIIS-Role", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER, RESPONSE_TIME_HEADER],
    )
    # Outermost: every response gets an ID, is timed and counted, and reaches the feed.
    app.add_middleware(RequestContextMiddleware, metrics=metrics, feed=feed, tracer=tracer)
    register_error_handlers(app)

    app.include_router(health.router)
    for router in (
        health.version_router,
        queries.router,
        threads.router,
        escalations.router,
        policy.router,
        tools.router,
        ops.router,
        planned.router,
    ):
        app.include_router(router, prefix=settings.api_prefix)
    finish_openapi(app)
    return app


def finish_openapi(app: FastAPI) -> None:
    """Document what the middleware and error handlers really send."""
    generate = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            for operations in generate()["paths"].values():
                for operation in operations.values():
                    # The role header is optional (the least-privileged role is the default),
                    # so anonymous access is part of the contract until JWT login (CR-06).
                    if operation.get("security") == [{"CallerRole": []}]:
                        operation["security"].append({})
                    # A body that is not valid JSON is refused with a 400 before validation.
                    if "requestBody" in operation:
                        operation["responses"].setdefault("400", BAD_REQUEST)
                    for status, response in operation["responses"].items():
                        content = response.get("content", {})
                        if status.startswith(("4", "5")) and content:
                            # FastAPI files errors under the route's own media type (JSON,
                            # or text/event-stream for SSE); they are problem JSON.
                            merged: dict[str, Any] = {}
                            for entry in content.values():
                                merged |= entry
                            response["content"] = {PROBLEM_JSON: merged}
                        response["headers"] = RESPONSE_HEADERS
        if app.openapi_schema is None:  # generate() always sets it
            raise RuntimeError("OpenAPI schema was not generated")
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]


def openapi_document() -> str:
    """The contract as committed in docs/openapi.json: default settings, no .env file."""
    app = create_app(Settings(_env_file=None))
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"
