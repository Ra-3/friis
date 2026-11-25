"""Liveness, readiness and version probes."""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request, Response
from psycopg_pool import AsyncConnectionPool

from friis import __version__
from friis.agents.budgets import load_budgets
from friis.api.deps import AppSettings, MetricsDep
from friis.db.failover import DatabaseChoice
from friis.db.migrate import discover
from friis.policy import load_policy
from friis.prompts import load_prompts
from friis.retrieval.query import load_glossary
from friis.schemas import HealthStatus, ReadinessStatus, VersionInfo

router = APIRouter(tags=["health"])

READINESS_CHECKS: dict[str, Callable[[], Any]] = {
    "policy_limits": load_policy,
    "agent_budgets": load_budgets,
    "prompts": load_prompts,
    "glossary": load_glossary,
}
# Which database serves requests: "primary: Neon (…)" or "fallback: … (the primary did
# not answer at startup)". Reported, never a failure: the fallback is a working database.
DATABASE_IN_USE = "database_in_use"
# Where traces go ("langfuse", or "log only") and whether document search is ready
# ("ready (astra-db)", or "not ready: …" while the vector database wakes). They inform:
# FRIIS serves without either, sending document questions to a person meanwhile (E9).
TRACING, SEARCH_INDEX = "tracing", "search_index"
INFORMS = {DATABASE_IN_USE, TRACING, SEARCH_INDEX}


@router.get("/health", operation_id="getHealth", summary="Liveness probe")
def health() -> HealthStatus:
    return HealthStatus()


@router.get(
    "/ready",
    operation_id="getReadiness",
    summary="Readiness probe: config loads; the database answers and is migrated",
    description=(
        "With tickets in PostgreSQL, `checks.database_in_use` says which database serves "
        "requests: the primary (Neon), or the fallback PostgreSQL when Neon did not answer "
        "at startup. FRIIS logs a warning before it switches, and stays on that database "
        "until it restarts. `checks.search_index` says whether document search is ready "
        "and on which vector store, and `checks.tracing` where traces go; neither fails "
        "the probe."
    ),
    responses={503: {"model": ReadinessStatus, "description": "A dependency failed to load"}},
)
async def ready(request: Request, response: Response) -> ReadinessStatus:
    checks: dict[str, str] = {}
    for name, load in READINESS_CHECKS.items():
        try:
            # The file as it is now, not the copy cached at startup (CR-07): a file
            # broken while running shows here, before a restart would fail on it.
            getattr(load, "__wrapped__", load)()
            checks[name] = "ok"
        except Exception as exc:  # report, never raise, from a probe
            checks[name] = f"failed: {type(exc).__name__}"
    pool: AsyncConnectionPool | None = request.app.state.db_pool
    database: DatabaseChoice | None = request.app.state.database
    if pool is None or database is None:
        checks["database"] = "not used (FRIIS_TICKET_STORE=memory)"
    else:
        checks["database"] = await _database_check(pool)
        checks[DATABASE_IN_USE] = database.summary  # informs; never fails the probe
    retriever = request.app.state.retriever
    if retriever is not None:
        checks[SEARCH_INDEX] = retriever.status
    checks[TRACING] = "langfuse" if request.app.state.langfuse is not None else "log only"
    ok = all(v == "ok" or v.startswith("not used") for k, v in checks.items() if k not in INFORMS)
    if not ok:
        response.status_code = 503
    return ReadinessStatus(status="ready" if ok else "not_ready", checks=checks)


@router.get(
    "/metrics",
    operation_id="getMetrics",
    summary="Prometheus metrics for the SLO dashboard",
    description=(
        "Request counts and latency by route template and status, requests in flight, "
        "escalations by trigger and decisions by outcome, in the Prometheus text format. "
        "Meant for an internal scraper; keep it off the public network in the cloud."
    ),
    response_class=Response,
    responses={200: {"content": {"text/plain": {"schema": {"type": "string"}}}}},
)
def metrics(metrics: MetricsDep) -> Response:
    body, content_type = metrics.render()
    return Response(body, media_type=content_type)


async def _database_check(pool: AsyncConnectionPool) -> str:
    """The database answers within 2 s and every migration on disk is applied."""
    try:
        async with pool.connection(timeout=2) as conn:
            cur = await conn.execute("SELECT coalesce(max(version), 0) FROM schema_migrations")
            row = await cur.fetchone()
        missing = len(discover()) - (row[0] if row else 0)
    except Exception as exc:  # report, never raise, from a probe
        return f"failed: {type(exc).__name__}"
    return "ok" if missing == 0 else f"failed: {missing} migration(s) pending"


version_router = APIRouter(tags=["health"])


@version_router.get(
    "/version", operation_id="getVersion", summary="Service name, version and environment"
)
def version(settings: AppSettings) -> VersionInfo:
    return VersionInfo(
        name="friis",
        version=__version__,
        environment=settings.environment,
        api_prefix=settings.api_prefix,
    )
