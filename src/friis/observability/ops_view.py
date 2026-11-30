"""What the operations dashboard reads (GET /api/v1/ops/summary, /requests, /logs).

Three views over what this replica already holds, for reviewers:

- the summary: counters from the Prometheus registry (the same numbers /metrics
  exposes), the last minute's SLO window, and the latency of the recent questions;
- the recent requests: the tracer's finished root spans, each with its labels (who,
  which conversation, the route taken), its scores and what its model calls cost, and
  one request's steps as a timeline;
- the recent log lines.

Views, not stores: they show what is in memory since this process started. Langfuse
keeps the traces and Prometheus the history; each request row links to its Langfuse
trace. As in the log, no question, answer, prompt or clause text is here: a span's
`content` is never read.
"""

import json
import logging
import math
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import yaml
from pydantic import BaseModel, Field

from friis.agents.budgets import load_budgets
from friis.observability.metrics import Metrics
from friis.observability.ops_feed import SloSnapshot, not_ready
from friis.observability.tracing import Span, Tracer, current_request_id
from friis.policy import load_policy
from friis.settings import get_settings

QUESTION = "question"  # the trace name QueryService gives a question
Link = Callable[[str], str | None]  # a request ID to its trace's address in Langfuse


def targets() -> dict[str, float]:
    """What the dashboard measures against: the latency targets and the cost cap in
    config/agents.yaml and config/slos.yaml, and the confidence floor in the policy."""
    budget = load_budgets().graph
    with (get_settings().agents_path.parent / "slos.yaml").open(encoding="utf-8") as f:
        slos = {slo["name"]: slo["target"] for slo in yaml.safe_load(f)["slos"]}
    return {
        "single_route_s": budget.timeout_s.single_route,
        "multi_agent_s": budget.timeout_s.multi_agent,
        "cost_usd": float(slos["Cost per query"]["average"]),
        "confidence_floor": float(load_policy()["escalation"]["confidence_floor"]),
    }


SLOW_ROUTE = "route:multi_agent"  # its own latency target (6 s; the others 3 s)


class LogLine(BaseModel):
    at: datetime
    level: str
    logger: str
    message: str
    request_id: str | None = None


class RecentLogs(logging.Handler):
    """The last log lines, kept in memory for the dashboard.

    Span lines are left out: a request's steps are shown from its trace, and one line
    per span would push every warning out of the buffer within a few questions.
    """

    def __init__(self, keep: int = 500) -> None:
        super().__init__(level=logging.INFO)
        self._lines: deque[LogLine] = deque(maxlen=keep)

    def emit(self, record: logging.LogRecord) -> None:
        if hasattr(record, "span"):
            return
        self._lines.append(
            LogLine(
                at=datetime.fromtimestamp(record.created, UTC),
                level=record.levelname,
                logger=record.name,
                message=record.getMessage(),
                request_id=getattr(record, "request_id", None) or current_request_id.get(),
            )
        )

    def lines(self, limit: int, minimum: int = logging.INFO) -> list[LogLine]:
        """The newest lines first, at or above a level. Read from a copy, under the lock
        `logging` holds around `emit`: a line that arrives meanwhile would otherwise break
        the read (F130)."""
        self.acquire()
        try:
            lines = list(self._lines)
        finally:
            self.release()
        found = [line for line in lines if logging.getLevelName(line.level) >= minimum]
        return found[::-1][:limit]


RECENT_LOGS = RecentLogs()  # one per process, attached by configure_logging


class RequestRow(BaseModel):
    request_id: str
    at: datetime
    method: str | None
    route: str | None = Field(description="Path template, never the raw path")
    status: int | None
    duration_ms: float
    answer_ms: float | None = Field(
        default=None,
        description=(
            "For a question, the time to the checked answer, which SLO 4 measures: the "
            "stream sends it before the summary is written. The whole request when no "
            "summary was written; null for a request that is not a question"
        ),
    )
    name: str | None = Field(description="What the trace is filed as, e.g. `question`")
    user: str | None = Field(description="The caller's opaque ID, or `role:<role>` without login")
    session: str | None = Field(description="The conversation (thread) it belongs to")
    tags: list[str]
    scores: dict[str, float] = Field(description="confidence, verified, escalated")
    model_calls: int
    cost_usd: float = Field(description="Model and embedding spend of this request")
    langfuse_url: str | None = Field(
        description="The same trace in Langfuse, when connected: a question or a decision has one"
    )


class Step(BaseModel):
    name: str
    kind: str = Field(description="span, generation, embedding or tool")
    parent: str | None
    offset_ms: float = Field(description="When it started, from the start of the request")
    duration_ms: float
    status: str
    error: str | None
    decided: dict[str, Any] = Field(description="What the step decided; never text it read")


class RequestTrace(RequestRow):
    steps: list[Step]


class Latency(BaseModel):
    questions: int
    p50_ms: float | None = Field(description="To the checked answer (SLO 4)")
    p95_ms: float | None = Field(description="To the checked answer (SLO 4)")
    complete_p95_ms: float | None = Field(
        default=None, description="To the complete response, the summary included"
    )
    target_ms: float


class Spend(BaseModel):
    model_calls: int
    input_tokens: int
    output_tokens: int
    model_cost_usd: float
    embedding_tokens: int
    embedding_cost_usd: float
    model_errors: int


class OpsSummary(BaseModel):
    requests: int = Field(description="HTTP requests answered since this process started")
    server_errors: int = Field(
        description="Requests that failed: answers of 500 and above, a not-ready probe excepted"
    )
    not_ready: int = Field(
        description="Times GET /ready answered 503: not ready yet, and no request failed"
    )
    in_flight: int
    questions: int = Field(description="Questions among the recent requests held in memory")
    escalated: int
    refused: int
    single_route: Latency
    multi_agent: Latency
    mean_cost_usd: float | None
    cost_target_usd: float
    confidence_floor: float
    escalations: dict[str, int] = Field(description="Tickets opened since start, by trigger")
    decisions: dict[str, int] = Field(description="Reviewer decisions since start, by outcome")
    guardrail_blocks: dict[str, int]
    tool_calls: dict[str, dict[str, int]] = Field(description="tool -> outcome -> count")
    routes: dict[str, int] = Field(description="Recent questions by the route taken")
    spend: Spend
    window: SloSnapshot
    search_index: str | None
    tracing: str
    langfuse_url: str | None = Field(description="The project's traces in Langfuse")


def _percentile(values: list[float], share: float) -> float | None:
    """Nearest rank, as the evaluation report computes P95."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)] if ordered else None


def _plain(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


SUMMARY_STEP = "graph.summarise"  # written after the checked answer has gone out


def _answer_ms(root: Span, spans: list[Span]) -> float | None:
    """When a question's checked answer was out: the start of its summary, which is
    written after the stream has sent the answer (D14), or the whole request when no
    summary was written. None for a request that is not a question."""
    if root.labels.get("name") != QUESTION:
        return None
    summaries = [s.started_at for s in spans if s.name == SUMMARY_STEP]
    if not summaries:
        return root.duration_ms or 0.0
    return round((min(summaries) - root.started_at).total_seconds() * 1000, 1)


def _row(root: Span, spans: list[Span], trace_url: str | None) -> RequestRow:
    costs = [s.attributes.get("cost_details", {}).get("total", 0.0) for s in spans]
    return RequestRow(
        request_id=root.trace_id,
        at=root.started_at,
        method=root.attributes.get("method"),
        route=root.attributes.get("route"),
        status=root.attributes.get("status"),
        duration_ms=root.duration_ms or 0.0,
        answer_ms=_answer_ms(root, spans),
        name=root.labels.get("name"),
        user=root.labels.get("user_id"),
        session=root.labels.get("session_id"),
        tags=list(root.labels.get("tags") or []),
        scores=dict(root.scores),
        model_calls=sum(s.attributes.get("observation_type") == "generation" for s in spans),
        cost_usd=round(sum(costs), 8),
        langfuse_url=trace_url,
    )


def _link(root: Span, url_of: Link | None) -> str | None:
    """Where the request's trace is in the trace store. Only a question or a decision is
    sent there (the middleware marks every other request `log_only`), so only they link."""
    if url_of is None or root.attributes.get("log_only"):
        return None
    return url_of(root.trace_id)


class OpsView:
    def __init__(self, metrics: Metrics, tracer: Tracer, logs: RecentLogs = RECENT_LOGS) -> None:
        self._metrics = metrics
        self._tracer = tracer
        self._logs = logs

    def requests(self, limit: int, url_of: Link | None = None) -> list[RequestRow]:
        """The latest requests, newest first. Liveness and metrics polls are left out, and
        so are the dashboard's own reads (both are marked `probe` by the middleware)."""
        rows = []
        for root in self._tracer.roots():
            if root.name != "http" or root.attributes.get("probe"):
                continue
            rows.append(_row(root, self._tracer.trace(root.trace_id), _link(root, url_of)))
            if len(rows) == limit:
                break
        return rows

    def trace(self, request_id: str, url_of: Link | None = None) -> RequestTrace | None:
        """One request's steps as a timeline; None once it has left the buffer."""
        spans = self._tracer.trace(request_id)
        root = next((s for s in spans if s.parent_id is None), None)
        if root is None:
            return None
        names = {s.span_id: s.name for s in spans}
        hidden = {"observation_type", "usage_known", "method", "probe", "log_only"}
        steps = [
            Step(
                name=s.name,
                kind=str(s.attributes.get("observation_type", "span")),
                parent=names.get(s.parent_id or ""),
                offset_ms=round((s.started_at - root.started_at).total_seconds() * 1000, 1),
                duration_ms=s.duration_ms or 0.0,
                status=s.status,
                error=s.error,
                decided=_plain({k: v for k, v in s.attributes.items() if k not in hidden}),
            )
            for s in spans
        ]
        return RequestTrace(**_row(root, spans, _link(root, url_of)).model_dump(), steps=steps)

    def logs(self, limit: int, level: str) -> list[LogLine]:
        return self._logs.lines(limit, logging.getLevelName(level.upper()))

    def summary(
        self,
        window: SloSnapshot,
        search_index: str | None,
        tracing: str,
        langfuse_url: str | None,
        targets: dict[str, float],
    ) -> OpsSummary:
        read = self._metrics.read
        http = read("friis_http_requests_total")
        questions = [r for r in self.requests(10_000) if r.name == QUESTION]
        # SLO 4 is the time to the checked answer (D14); the whole response is beside it.
        slow_rows = [r for r in questions if SLOW_ROUTE in r.tags]
        fast_rows = [r for r in questions if SLOW_ROUTE not in r.tags]
        slow = [r.answer_ms if r.answer_ms is not None else r.duration_ms for r in slow_rows]
        fast = [r.answer_ms if r.answer_ms is not None else r.duration_ms for r in fast_rows]
        routes: dict[str, int] = {}
        for row in questions:
            for tag in row.tags:
                if tag.startswith("route:"):
                    routes[tag.removeprefix("route:")] = (
                        routes.get(tag.removeprefix("route:"), 0) + 1
                    )
        tools: dict[str, dict[str, int]] = {}
        for labels, value in read("friis_tool_calls_total"):
            tools.setdefault(labels["tool"], {})[labels["outcome"]] = int(value)
        tokens = {labels["direction"]: int(v) for labels, v in read("friis_llm_tokens_total")}

        def by(name: str, label: str) -> dict[str, int]:
            return {labels[label]: int(value) for labels, value in read(name)}

        def total(name: str) -> float:
            return sum(value for _, value in read(name))

        # The readiness probe saying "not yet" is its own figure, never a server error.
        probes = sum(v for at, v in http if not_ready(at["route"], int(at["status"])))
        failed = sum(v for at, v in http if at["status"].startswith("5")) - probes

        return OpsSummary(
            requests=int(sum(value for _, value in http)),
            server_errors=int(failed),
            not_ready=int(probes),
            in_flight=int(total("friis_http_requests_in_flight")),
            questions=len(questions),
            escalated=sum(r.scores.get("escalated") == 1.0 for r in questions),
            refused=sum("route:refused" in r.tags for r in questions),
            single_route=Latency(
                questions=len(fast),
                p50_ms=_percentile(fast, 0.5),
                p95_ms=_percentile(fast, 0.95),
                complete_p95_ms=_percentile([r.duration_ms for r in fast_rows], 0.95),
                target_ms=targets["single_route_s"] * 1000,
            ),
            multi_agent=Latency(
                questions=len(slow),
                p50_ms=_percentile(slow, 0.5),
                p95_ms=_percentile(slow, 0.95),
                complete_p95_ms=_percentile([r.duration_ms for r in slow_rows], 0.95),
                target_ms=targets["multi_agent_s"] * 1000,
            ),
            mean_cost_usd=(
                round(sum(r.cost_usd for r in questions) / len(questions), 8) if questions else None
            ),
            cost_target_usd=targets["cost_usd"],
            confidence_floor=targets["confidence_floor"],
            escalations=by("friis_escalations_total", "trigger"),
            decisions=by("friis_escalation_decisions_total", "outcome"),
            guardrail_blocks=by("friis_guardrail_blocks_total", "reason"),
            tool_calls=tools,
            routes=routes,
            spend=Spend(
                model_calls=int(total("friis_llm_calls_total")),
                input_tokens=tokens.get("input", 0),
                output_tokens=tokens.get("output", 0),
                model_cost_usd=round(total("friis_llm_cost_usd_total"), 8),
                embedding_tokens=int(total("friis_embedding_tokens_total")),
                embedding_cost_usd=round(total("friis_embedding_cost_usd_total"), 8),
                model_errors=int(total("friis_model_errors_total")),
            ),
            window=window,
            search_index=search_index,
            tracing=tracing,
            langfuse_url=langfuse_url,
        )
