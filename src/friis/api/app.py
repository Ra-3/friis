"""Application factory: the one place that wires settings, middleware, errors and routers."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import State

from friis import __version__
from friis.access.desk import AccessDesk
from friis.access.mail import ResendMailer
from friis.access.store import PostgresAccessStore
from friis.agents.budgets import load_budgets
from friis.api import examples
from friis.api.errors import PROBLEM_JSON, PROBLEM_RESPONSE, register_error_handlers
from friis.api.middleware import (
    CACHE_HEADER,
    REQUEST_ID_HEADER,
    RESPONSE_TIME_HEADER,
    RequestContextMiddleware,
)
from friis.api.routers import (
    access,
    admin,
    auth,
    documents,
    escalations,
    health,
    ingestions,
    ops,
    planned,
    policy,
    queries,
    threads,
    tools,
)
from friis.auth.auth0 import Auth0Verifier
from friis.auth.users import UserRepository
from friis.db.failover import choose_database
from friis.db.pool import make_pool
from friis.escalation.postgres import PostgresEscalationRepository
from friis.escalation.repository import EscalationRepository, InMemoryEscalationRepository
from friis.llm.client import client_from_environment
from friis.memory import InMemoryThreadMemory, PostgresThreadMemory, ThreadMemory
from friis.observability.langfuse_trace import observer_from_environment
from friis.observability.metrics import Metrics
from friis.observability.ops_feed import ObservedEscalations, OpsFeed
from friis.observability.ops_view import RECENT_LOGS, OpsView
from friis.observability.tracing import Tracer, configure_logging, log_span
from friis.orchestration.graph import GraphDeps, LazyRetriever, build_graph, web_context
from friis.policy import load_policy
from friis.prompts import load_prompts
from friis.retrieval.query import load_glossary
from friis.retrieval.uploads import remove_expired
from friis.retrieval.vector_store import VectorStoreUnavailable
from friis.settings import Settings, get_settings

log = logging.getLogger("friis.api")

DESCRIPTION = """
Cited, SLO-bound answers to portfolio-risk and investment-policy questions.
Every number comes from a deterministic tool, every claim cites its source, and
every high-risk or uncertain case goes to a person. FRIIS approves nothing.

Synthetic data only; advisory, not investment advice.

**Build status, Nov 21, 2026**

- **Live and tested:** probes and Prometheus metrics, login (Auth0, or FRIIS's own
  JWT), the human sign-off
  queue (tickets in PostgreSQL), the deterministic tools, the policy reference, the
  live operations feed and conversation history.
- **Questions** run through the agent graph with gpt-5-mini; without a model key, an
  offline stand-in classifies by keyword and every line quotes a cited clause or a
  tool result, and the answer says so.
- **To be completed:** the endpoints in the *to be completed* section (payments,
  document ingestion from the API). Each answers **501 Not Implemented** and names
  the step that builds it.

**Authorize:** with Auth0 login (`FRIIS_AUTH_MODE=auth0`), paste an access token
issued for this API under **Login**; `GET /api/v1/auth/config` says which tenant. With
FRIIS's own login (`FRIIS_AUTH_MODE=jwt`), get the token from `POST /api/v1/auth/token`.
In development (`FRIIS_AUTH_MODE=header`), choose a role under **CallerRole** instead
(`portfolio_manager`, `risk_manager`, `compliance_officer` or `cio`).
"""

OPENAPI_TAGS = [
    {"name": "health", "description": "Liveness, readiness, version and Prometheus metrics."},
    {
        "name": "login",
        "description": "How to log in (Auth0, or FRIIS's own JWT) and who the caller is (Task 43).",
    },
    {
        "name": "queries",
        "description": "Ask a question; get a cited answer or a handoff. "
        "The only endpoints that reach the LLM (gpt-5-mini).",
    },
    {"name": "threads", "description": "Conversation history: the short-term memory."},
    {"name": "escalations", "description": "Human sign-off queue (reviewer roles only)."},
    {"name": "policy", "description": "Policy limits and triggers, each with its clause."},
    {"name": "tools", "description": "The deterministic tools the agents call."},
    {
        "name": "ops",
        "description": "For reviewers: the live operations feed (SSE) and what the "
        "operations dashboard reads (summary, recent requests with their steps, log "
        "lines). No question or answer text.",
    },
    {
        "name": "admin",
        "description": "For reviewers: how FRIIS is configured (agents, budgets, prompts, "
        "tools, the plan, the targets, who may call what) and what its database holds, both "
        "read-only, and one action, reading the policy PDFs again (a preview, or the run "
        "that stores them). No key, no prompt text, no question or answer.",
    },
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
    CACHE_HEADER: {
        "description": "`no-store`: no browser or proxy may keep a response and replay it "
        "(`no-cache` on a stream)",
        "schema": {"type": "string"},
    },
}


VECTOR_STORE_WAKE_S = 180.0
# When an old upload could not be removed, how soon it is tried again.
EXPIRY_RETRY_S = 600.0

UNAUTHORISED = {
    "description": "With login on: no token, or an invalid or expired one; log in again",
    "content": {PROBLEM_JSON: {"schema": {"$ref": "#/components/schemas/ProblemDetail"}}},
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
    # Keep the retention period the documents state (review log F75): in the background,
    # so a slow database never delays the start.
    purge = asyncio.create_task(
        purge_old_turns(app.state.memory, app.state.settings.memory_retention_days)
    )
    # And the one for uploads nobody shared (ADR-021), where uploads are on.
    ends = app.state.settings.uploads == "on" and app.state.settings.uploads_keep_hours > 0
    app.state.old_uploads = asyncio.create_task(remove_old_uploads(app.state)) if ends else None
    try:
        yield
    finally:
        for task in (warm, purge, app.state.old_uploads):
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        if pool is not None:
            await pool.close()
        if app.state.langfuse is not None:
            # Close startup/request spans before flushing their buffered observations.
            await asyncio.to_thread(app.state.langfuse.shutdown)


async def purge_old_turns(memory: ThreadMemory, days: int) -> int | None:
    """Delete the conversation turns older than the retention period, once at each start
    and with one statement (review log F75; decided under the owner's delegation of
    Nov 27). Returns how many went. Zero days keeps every turn. A database that does not
    answer is a warning, never a failed start: the next start tries again."""
    if days <= 0:
        return None
    try:
        removed = await memory.purge(timedelta(days=days))
    except Exception as exc:  # startup never fails on this
        log.warning("old conversation turns not purged at startup: %s", type(exc).__name__)
        return None
    log.info("conversation turns older than %d days purged at startup: %d", days, removed)
    return removed


async def remove_old_uploads(
    state: State, nap: Callable[[float], Awaitable[object]] = asyncio.sleep
) -> None:
    """Remove each upload nobody shared within its hours (ADR-021), for as long as the
    service runs. It looks once at the start and again when the next one is due; with none
    held it waits for an upload. So a quiet site's database is asked nothing and can pause
    (review log F103). What does not answer is asked again later, and never ends the service."""
    hours = state.settings.uploads_keep_hours
    while True:
        state.upload_stored.clear()
        try:
            retriever = await state.retriever.get()
            if retriever is None:
                raise VectorStoreUnavailable("the search index is not built")
            removed, next_in_s = await remove_expired(state.db_pool, retriever, hours)
            if removed:
                log.info("uploads not shared within %d hours removed: %d", hours, removed)
        except Exception as exc:  # the kind of fault only: no name, no text
            log.warning("old uploads not removed: %s", type(exc).__name__)
            next_in_s = EXPIRY_RETRY_S
        if next_in_s is None:
            await state.upload_stored.wait()
            next_in_s = hours * 3600.0
        await nap(next_in_s)


async def _warm(retriever: LazyRetriever, tracer: Tracer) -> None:
    try:
        with tracer.span("retrieval.warmup", scope="startup") as span:
            span.content["input"] = {"scope": "startup"}
            # A hibernated vector database takes about a minute to wake: keep trying
            # here, in the background, so questions do not escalate while it does.
            built = await retriever.warm(wait_s=VECTOR_STORE_WAKE_S)
            span.attributes["index_ready"] = built is not None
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
    app.state.started_at = datetime.now(UTC)  # the Admin page says how long this has run
    app.state.metrics = metrics = Metrics()
    app.state.ops_feed = feed = OpsFeed()
    # Logging first: what follows says, in the log, whether tracing connected.
    configure_logging(settings.log_level, settings.log_format, also=(RECENT_LOGS,))
    # Traces also go to Langfuse when its keys are set and accepted (Task 20).
    app.state.langfuse = langfuse = observer_from_environment(
        environment=settings.environment.lower()
    )
    app.state.tracer = tracer = Tracer(
        sinks=[log_span, metrics.observe_span], observers=[langfuse] if langfuse else None
    )
    # What the operations dashboard reads: the same metrics and spans, as JSON.
    app.state.ops_view = OpsView(metrics, tracer)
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
        app.state.users = UserRepository(pool)
    else:
        app.state.database = None
        app.state.db_pool = None
        store = InMemoryEscalationRepository()
        app.state.memory = InMemoryThreadMemory()
        app.state.users = None  # no users table: login is off (header mode only)
    app.state.escalations = ObservedEscalations(store, feed, metrics)
    # Auth0 login: tokens are checked against the tenant's public keys (auth/auth0.py).
    app.state.auth0 = (
        Auth0Verifier(
            settings.auth0_domain or "",
            settings.auth0_audience or "",
            settings.auth0_role_claim,
            manager_claim=settings.auth0_manager_claim,
        )
        if settings.auth_mode == "auth0"
        else None
    )
    pool = app.state.db_pool
    # Approval by email (ADR-016): the seats, the requests and the owner's emails. Off,
    # there is no desk and the three calls answer 501.
    app.state.access = _access_desk(settings, pool)
    # Prototype 1 (Task 23): gpt-5-mini on Azure OpenAI or OpenAI, else the offline
    # stand-in. Half an Azure configuration stops startup here (llm.endpoint).
    # With uploads on a vector search carries its reader as a filter (ADR-018); off, it is
    # the request it always was.
    scoped = settings.uploads == "on"
    app.state.retriever = LazyRetriever(pool, scoped=scoped) if pool is not None else None
    # Set when an upload is stored that nobody has shared yet: `remove_old_uploads` waits
    # for it while none is held.
    app.state.upload_stored = asyncio.Event()
    # One model client: a question's graph asks it, and so does the document screener
    # for an upload whose subject its measure does not settle (ADR-019).
    app.state.llm = client_from_environment(settings.writer_model)
    graph_deps = GraphDeps(
        llm=app.state.llm,
        escalations=app.state.escalations,
        pool=pool,
        retriever=app.state.retriever,
        metrics=metrics,
        tracer=tracer,
        memory=app.state.memory,
        web_search=web_context if settings.external_tools else None,
        tool_timeout_s=settings.db_statement_timeout_ms / 1000,
    )
    app.state.graph = build_graph(graph_deps)
    # The same graph, built to stop after the plan: what previewPlan runs.
    app.state.planner = build_graph(graph_deps, plan_only=True)

    # Every response gets an ID, is timed and counted, and reaches the feed. An unhandled
    # error is answered here too, as the fail-closed 500.
    app.add_middleware(
        RequestContextMiddleware,
        metrics=metrics,
        feed=feed,
        tracer=tracer,
        polled=f"{settings.api_prefix}/ops/",
    )
    # CORS is added last, so it is outermost: it puts its headers on every response on
    # the way out, the fail-closed 500 included. Inside the request context, that 500
    # left without them and a browser hid it from the page (review log F50). A
    # preflight is answered here and never reaches the request context.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        # DELETE: removing an uploaded document (ADR-018), from a page at another address.
        allow_methods=["GET", "POST", "DELETE"],
        # Authorization: without it a browser's preflight refuses every call that
        # carries a login token.
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-FRIIS-Role",
            REQUEST_ID_HEADER,
            documents.NAME_HEADER,  # an uploaded file's name, which is never in an address
        ],
        expose_headers=[REQUEST_ID_HEADER, RESPONSE_TIME_HEADER],
    )
    register_error_handlers(app)

    app.include_router(health.router)
    for router in (
        health.version_router,
        auth.router,
        access.router,
        queries.router,
        threads.router,
        escalations.router,
        policy.router,
        tools.router,
        ops.router,
        admin.router,
        ingestions.router,
        documents.router,
        documents.changes_router,
        planned.router,
    ):
        app.include_router(router, prefix=settings.api_prefix)
    finish_openapi(app)
    return app


def _access_desk(settings: Settings, pool: Any) -> AccessDesk | None:
    """The desk the access calls work at, or None when approval by email is off. The
    settings have already refused to start without every value read here."""
    if settings.access_approval != "email" or pool is None:
        return None

    def secret(value: Any) -> str:
        return value.get_secret_value() if value is not None else ""

    return AccessDesk(
        PostgresAccessStore(pool),
        ResendMailer(secret(settings.mail_api_key), settings.mail_from),
        action_key=secret(settings.access_action_key),
        link_key=secret(settings.access_link_key),
        public_url=settings.public_url or "",
        owner_email=settings.owner_email or "",
        seats=settings.open_seats,
        most=settings.visitors_max,
    )


def finish_openapi(app: FastAPI) -> None:
    """Document what the middleware and error handlers really send."""
    generate = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            for operations in generate()["paths"].values():
                for operation in operations.values():
                    # JWT mode (Task 43) needs the Login token; header mode (development)
                    # takes an optional role header, and none means the least-privileged
                    # role. Both are in the contract, with JWT mode's 401.
                    if {"CallerRole": []} in operation.get("security", []):
                        operation["security"] = [{"Login": []}, {"CallerRole": []}, {}]
                        operation["responses"].setdefault("401", UNAUTHORISED)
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
