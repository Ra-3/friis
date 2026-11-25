"""Prometheus metrics for the SLO dashboard, scraped from GET /metrics.

One registry per app, so tests and several app instances never share counters.
Labels are bounded: the route is the path template (`/api/v1/escalations/{ticket_id}`),
never the raw path, so ticket IDs cannot explode the number of series. With more
than one worker process per container, prometheus-client's multiprocess mode is
needed; the cloud plan runs one worker per container and scales by replicas.
"""

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram
from prometheus_client.exposition import generate_latest

from friis.observability.tracing import Span

# Seconds; the edges include the latency SLOs (3 s single route, 6 s multi-agent).
LATENCY_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 6.0, 10.0, 15.0)


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "friis_http_requests",
            "HTTP requests answered, by route template and status",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.latency = Histogram(
            "friis_http_request_duration_seconds",
            "Time to answer an HTTP request, until the last byte",
            ["method", "route"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.in_flight = Gauge(
            "friis_http_requests_in_flight",
            "HTTP requests being answered now, open streams included",
            registry=self.registry,
        )
        self.escalations = Counter(
            "friis_escalations",
            "Escalation tickets opened, by trigger",
            ["trigger"],
            registry=self.registry,
        )
        self.decisions = Counter(
            "friis_escalation_decisions",
            "Reviewer decisions recorded, by outcome",
            ["outcome"],
            registry=self.registry,
        )

        # Task 22: LLM use and cost, and tool calls by outcome (Task 25).
        self.llm_calls = Counter(
            "friis_llm_calls", "LLM calls, by model", ["model"], registry=self.registry
        )
        self.llm_tokens = Counter(
            "friis_llm_tokens",
            "LLM tokens, by model and direction (input or output)",
            ["model", "direction"],
            registry=self.registry,
        )
        self.llm_cost = Counter(
            "friis_llm_cost_usd",
            "LLM spend in US dollars, by model",
            ["model"],
            registry=self.registry,
        )
        self.question_cost = Histogram(
            "friis_question_cost_usd",
            "Cost of one answered question in US dollars (SLO 17: $0.02 average, $0.05 P95)",
            buckets=(0.001, 0.005, 0.01, 0.02, 0.03, 0.05, 0.1),
            registry=self.registry,
        )
        # Task 27: questions the input guardrail refused, by reason.
        self.guardrail_blocks = Counter(
            "friis_guardrail_blocks",
            "Questions refused by the input guardrail, by reason",
            ["reason"],
            registry=self.registry,
        )
        self.tool_calls = Counter(
            "friis_tool_calls",
            "Tool calls, by tool and outcome (ok, error, timeout)",
            ["tool", "outcome"],
            registry=self.registry,
        )
        self.embedding_tokens = Counter(
            "friis_embedding_tokens",
            "Provider-reported embedding input tokens",
            ["model"],
            registry=self.registry,
        )
        self.embedding_cost = Counter(
            "friis_embedding_cost_usd",
            "Embedding spend in USD, including index warmup",
            ["model"],
            registry=self.registry,
        )
        self.model_errors = Counter(
            "friis_model_errors",
            "Failed model requests, including cancellation",
            ["model", "operation"],
            registry=self.registry,
        )

    def observe_span(self, span: Span) -> None:
        """Model failures and embedding bills, which the graph's LLM usage omits."""
        attrs = span.attributes
        kind = attrs.get("observation_type")
        if kind not in {"generation", "embedding"}:
            return
        model = attrs["model"]
        if span.status == "error":
            self.model_errors.labels(model, kind).inc()
        if kind == "embedding" and attrs.get("usage_known"):
            self.embedding_tokens.labels(model).inc(attrs["usage_details"]["input"])
            self.embedding_cost.labels(model).inc(attrs["cost_details"]["total"])

    def read(self, name: str) -> list[tuple[dict[str, str], float]]:
        """A counter's or gauge's current values, one per label set: the numbers /metrics
        shows, for the operations dashboard (`friis_tool_calls_total`, …)."""
        return [
            (sample.labels, sample.value)
            for family in self.registry.collect()
            for sample in family.samples
            if sample.name == name
        ]

    def render(self) -> tuple[bytes, str]:
        """The Prometheus text exposition and its content type."""
        return generate_latest(self.registry), CONTENT_TYPE_LATEST
