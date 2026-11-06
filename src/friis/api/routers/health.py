"""Liveness, readiness and version probes."""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Response

from friis import __version__
from friis.agents.budgets import load_budgets
from friis.api.deps import AppSettings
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


@router.get("/health", operation_id="getHealth", summary="Liveness probe")
def health() -> HealthStatus:
    return HealthStatus()


@router.get(
    "/ready",
    operation_id="getReadiness",
    summary="Readiness probe: config, budgets and prompts load",
    responses={503: {"model": ReadinessStatus, "description": "A dependency failed to load"}},
)
def ready(response: Response) -> ReadinessStatus:
    checks: dict[str, str] = {}
    for name, load in READINESS_CHECKS.items():
        try:
            load()
            checks[name] = "ok"
        except Exception as exc:  # report, never raise, from a probe
            checks[name] = f"failed: {type(exc).__name__}"
    ok = all(v == "ok" for v in checks.values())
    checks["database"] = "not checked until the schema is loaded (Sprint 4)"
    if not ok:
        response.status_code = 503
    return ReadinessStatus(status="ready" if ok else "not_ready", checks=checks)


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
