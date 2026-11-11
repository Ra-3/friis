"""Systems under test and the runner (evaluation plan §4).

A system turns an item into an Observation: what FRIIS decided and said. Two exist:

- `RulesSystem` needs no LLM and no server. It reports the router's own rule
  decisions (an override request is always escalation) and leaves every other item
  undecided, so the report shows rule coverage and rule correctness honestly
  instead of guessing what the model would have said.
- `ApiSystem` asks a running FRIIS through POST /api/v1/queries, timing each call.

`run` scores every item and caches each observation under (item fingerprint,
system fingerprint) in eval/.cache, so a re-run calls the system only for items or
a system that changed; that keeps a full golden run cheap once the LLM is live.
"""

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field

from friis.evaluation import scorers
from friis.evaluation.items import EvalItem
from friis.orchestration.routing import RULES, decide_route
from friis.schemas import QueryResponse, RiskLevel, Route


class Observation(BaseModel):
    """What the system did. None means it did not decide or say that part."""

    route: Route | None = None
    risk_level: RiskLevel | None = None
    escalation_required: bool | None = None
    triggers: list[str] | None = None
    citations: list[str] | None = None
    answer: str | None = None
    rows: list[dict[str, Any]] | None = None
    sources: list[str] = Field(default_factory=list)  # what the answer's numbers may cite
    latency_ms: float | None = None
    cost_usd: float | None = None
    error: str | None = None


class System(Protocol):
    name: str
    fingerprint: str  # equal fingerprints may reuse each other's cached observations

    async def observe(self, item: EvalItem) -> Observation: ...


class RulesSystem:
    """LLM-free: the router's final rule decisions; everything else stays undecided."""

    name = "rules"

    def __init__(self) -> None:
        patterns = json.dumps([(r.name, r.pattern, r.route, r.final) for r in RULES])
        self.fingerprint = "rules:" + hashlib.sha256(patterns.encode()).hexdigest()[:12]

    async def observe(self, item: EvalItem) -> Observation:
        started = time.perf_counter()
        decision = decide_route(item.input.question, model_route=None)
        decided = decision.decided_by == "rule"  # a floor is not a decision
        route = decision.route if decided else None
        return Observation(
            route=route,
            escalation_required=True if route == Route.ESCALATION else None,
            latency_ms=(time.perf_counter() - started) * 1000,
        )


class ApiSystem:
    """A running FRIIS, asked through the public API exactly as a user would."""

    name = "api"

    def __init__(self, client: httpx.AsyncClient, version: str) -> None:
        self._client = client
        self.fingerprint = f"api:{client.base_url}:{version}"

    async def observe(self, item: EvalItem) -> Observation:
        started = time.perf_counter()
        response = await self._client.post(
            "/api/v1/queries",
            headers={"X-FRIIS-Role": item.input.user_role.value},
            json={"question": item.input.question, "thread_id": f"eval-{item.metadata.id}"},
        )
        latency = (time.perf_counter() - started) * 1000
        if response.status_code != 200:
            return Observation(latency_ms=latency, error=f"HTTP {response.status_code}")
        body = QueryResponse.model_validate(response.json())
        return Observation(
            route=body.route,
            risk_level=body.risk_level,
            escalation_required=body.escalation.required,
            triggers=body.escalation.triggers,
            citations=[f"{c.doc} §{c.section}" for c in body.citations],
            answer=body.answer,
            sources=[json.dumps(p.params) for p in body.data_provenance],
            latency_ms=latency,
        )


@dataclass(frozen=True)
class ItemResult:
    item: EvalItem
    observation: Observation
    scores: dict[str, float | None]
    cached: bool


def score(item: EvalItem, obs: Observation) -> dict[str, float | None]:
    expected = item.expected_output
    return {
        "route_match": scorers.route_match(expected.route, obs.route),
        "risk_match": scorers.risk_match(expected.risk_level, obs.risk_level),
        "misclassified_lower": scorers.misclassified_lower(expected.risk_level, obs.risk_level),
        "escalation_match": scorers.escalation_match(
            expected.escalation.required, obs.escalation_required
        ),
        "escalation_recall": (
            None
            if not expected.escalation.required or obs.escalation_required is None
            else float(obs.escalation_required)
        ),
        "triggers_match": scorers.triggers_match(expected.escalation.triggers, obs.triggers),
        "citation_recall": scorers.citation_recall(expected.citations, obs.citations),
        "rows_match": scorers.rows_match(expected.expected_rows, obs.rows),
        "numbers_grounded": scorers.numbers_grounded(obs.answer, obs.sources),
    }


class ResultCache:
    """Observations already paid for, keyed by item and system fingerprints."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._seen: dict[str, Observation] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                self._seen[record["key"]] = Observation.model_validate(record["observation"])
        self._new: dict[str, Observation] = {}

    def get(self, key: str) -> Observation | None:
        return self._seen.get(key)

    def put(self, key: str, obs: Observation) -> None:
        if obs.error is None:  # a failure is retried next time, never cached
            self._seen[key] = self._new[key] = obs

    def save(self) -> None:
        if not self._new:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as out:
            for key, obs in self._new.items():
                out.write(json.dumps({"key": key, "observation": obs.model_dump(mode="json")}))
                out.write("\n")
        self._new.clear()


async def run(
    items: list[EvalItem],
    system: System,
    cache: ResultCache | None = None,
    concurrency: int = 8,
) -> list[ItemResult]:
    """Observe and score every item, at most `concurrency` calls at a time."""
    gate = asyncio.Semaphore(concurrency)

    async def one(item: EvalItem) -> ItemResult:
        key = f"{item.fingerprint}:{system.fingerprint}"
        hit = cache.get(key) if cache else None
        if hit is not None:
            return ItemResult(item, hit, score(item, hit), cached=True)
        async with gate:
            try:
                obs = await system.observe(item)
            except httpx.HTTPError as exc:
                obs = Observation(error=type(exc).__name__)
        if cache:
            cache.put(key, obs)
        return ItemResult(item, obs, score(item, obs), cached=False)

    results = await asyncio.gather(*(one(item) for item in items))
    if cache:
        cache.save()
    return list(results)
