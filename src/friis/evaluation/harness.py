"""Systems under test and the runner (evaluation plan §4).

A system turns an item into an Observation: what FRIIS decided and said. Three exist:

- `RulesSystem` needs no LLM and no server. It reports the router's own rule
  decisions (an override request is always escalation) and leaves every other item
  undecided, so the report shows rule coverage and rule correctness honestly
  instead of guessing what the model would have said.
- `ApiSystem` asks a running FRIIS through POST /api/v1/queries, timing each call.
- `GraphSystem` runs the agent graph in process on a database, with tickets kept in
  memory (an evaluation never writes a ticket). It also sees what the API does not
  return: the rows behind an answer (SLO 9) and the sources A8 checked the numbers
  against. Its fingerprint covers the code, config, prompts, data and corpus, so a
  cached observation is never reused after any of them changes.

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


# What decides a graph observation: change any of these and the cache misses.
_GRAPH_INPUTS = [
    "src/friis/orchestration",
    "src/friis/tools",
    "src/friis/retrieval",
    "src/friis/llm",
    "src/friis/agents",
    "src/friis/guardrails",
    "src/friis/escalation/triggers.py",
    "src/friis/prompts",
    "config",
]


def code_fingerprint(root: Path) -> str:
    digest = hashlib.sha256()
    for entry in _GRAPH_INPUTS:
        path = root / entry
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        for f in files:
            if f.is_file() and f.suffix in (".py", ".yaml") and "__pycache__" not in f.parts:
                digest.update(f.relative_to(root).as_posix().encode() + f.read_bytes())
    return digest.hexdigest()[:12]


class GraphSystem:
    """The agent graph in process: real data and documents, tickets in memory."""

    name = "graph"

    def __init__(self, graph: Any, fingerprint: str) -> None:
        self._graph = graph
        self.fingerprint = fingerprint

    async def observe(self, item: EvalItem) -> Observation:
        from friis.llm.usage import Usage  # noqa: PLC0415 - keeps the rules system light
        from friis.orchestration.graph import initial_state  # noqa: PLC0415

        usage = Usage()
        state = initial_state(
            item.input.question,
            item.input.user_role.value,
            f"eval-{item.metadata.id}",
            None,
            usage,
        )
        started = time.perf_counter()
        final = await self._graph.ainvoke(state)
        latency = (time.perf_counter() - started) * 1000
        body: QueryResponse = final["response"]
        findings = final.get("findings")
        hits = final.get("hits", [])
        return Observation(
            route=body.route,
            risk_level=body.risk_level,
            escalation_required=body.escalation.required,
            triggers=body.escalation.triggers,
            citations=[f"{c.doc} §{c.section}" for c in body.citations],
            answer=body.answer,
            rows=_plain(findings.rows)
            if findings is not None and findings.rows is not None
            else None,
            sources=list(final.get("sources", [])) + [h.goes_to for h in hits],
            latency_ms=latency,
            cost_usd=usage.cost_usd,
        )


def _plain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows as JSON values (dates and decimals as text), so the cache can store them."""
    plain: list[dict[str, Any]] = json.loads(json.dumps(rows, default=str))
    return plain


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
