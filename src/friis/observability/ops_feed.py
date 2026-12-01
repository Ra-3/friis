"""The live operations feed behind GET /api/v1/ops/stream (SSE), for reviewers.

A view, not a store: it fans out what happens on this replica, redacted. Langfuse
keeps the traces and Prometheus scrapes /metrics; SLO reports come from those.
Each subscriber has a bounded queue, so a slow client loses events (counted in
`dropped`) instead of slowing requests down. Across replicas, Postgres
LISTEN/NOTIFY takes over (ADR-005, cloud provision 2).

Redaction: no question text, no reviewer notes, no names. Requests are reported by
route template, so not even a ticket ID in a path reaches the feed that way.
"""

import asyncio
import math
import threading
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from friis.escalation.repository import EscalationRepository
from friis.observability.metrics import Metrics
from friis.schemas import Decision, EscalationTicket, TicketStatus


def _now() -> datetime:
    return datetime.now(UTC)


class RequestDone(BaseModel):
    kind: Literal["request"] = "request"
    at: datetime = Field(default_factory=_now)
    method: str
    route: str = Field(description="Path template, never the raw path or query string")
    status: int
    duration_ms: float
    request_id: str


class TicketOpened(BaseModel):
    kind: Literal["ticket_opened"] = "ticket_opened"
    at: datetime = Field(default_factory=_now)
    ticket_id: str
    triggers: list[str]
    assigned_to: str


class TicketDecided(BaseModel):
    kind: Literal["ticket_decided"] = "ticket_decided"
    at: datetime = Field(default_factory=_now)
    ticket_id: str
    outcome: str
    decided_by: str = Field(description="The reviewer's role; never a name or the note")


READINESS_ROUTE = "/ready"


def not_ready(route: str, status: int) -> bool:
    """The readiness probe answering "not yet" (503).

    That answer is about the service: it is not ready to take requests, which is what a
    load balancer asks. No request has failed. So it is counted on its own, beside the
    server errors and never among them (the owner's decision D16). /metrics counts it
    like every other answer.
    """
    return route == READINESS_ROUTE and status == 503


class SloSnapshot(BaseModel):
    kind: Literal["slo"] = "slo"
    at: datetime = Field(default_factory=_now)
    window_s: float
    requests: int
    server_errors: int = Field(description="Answers of 500 and above, a not-ready probe excepted")
    not_ready: int = Field(
        default=0,
        description="Times GET /ready answered 503: not ready yet, and no request failed",
    )
    error_rate: float = Field(description="server_errors over requests")
    p95_ms: float | None = Field(description="Nearest-rank P95 over the window; null if idle")
    escalations: int
    dropped: int = Field(description="Events this subscriber missed by reading too slowly")


OpsEvent = Annotated[
    RequestDone | TicketOpened | TicketDecided | SloSnapshot, Field(discriminator="kind")
]
Published = RequestDone | TicketOpened | TicketDecided


@dataclass(eq=False)
class _Subscriber:
    queue: asyncio.Queue[Published]
    dropped: int = field(default=0)


class OpsFeed:
    def __init__(
        self,
        window_s: float = 60.0,
        queue_size: int = 1000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.window_s = window_s
        self._queue_size = queue_size
        self._clock = clock
        self._subscribers: set[_Subscriber] = set()
        # (time, ms, status, whether it was a not-ready probe)
        self._requests: deque[tuple[float, float, int, bool]] = deque()
        self._escalations: deque[float] = deque()
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def subscribers(self) -> int:
        return len(self._subscribers)

    def publish(self, event: Published) -> None:
        """Record the event for the SLO window and hand it to every subscriber.

        Safe from any thread: sync endpoints run in a thread pool.
        """
        now = self._clock()
        with self._lock:
            if isinstance(event, RequestDone):
                self._requests.append(
                    (now, event.duration_ms, event.status, not_ready(event.route, event.status))
                )
            elif isinstance(event, TicketOpened):
                self._escalations.append(now)
            self._trim(now)
        loop = self._loop
        if loop is None or not self._subscribers:
            return
        try:
            running: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._fan_out(event)
        else:
            try:
                loop.call_soon_threadsafe(self._fan_out, event)
            except RuntimeError:  # the loop has closed: nobody is listening any more
                pass

    def snapshot(self, dropped: int = 0) -> SloSnapshot:
        now = self._clock()
        with self._lock:
            self._trim(now)
            durations = sorted(ms for _, ms, _, _ in self._requests)
            unready = sum(1 for *_, probe in self._requests if probe)
            errors = sum(1 for _, _, status, probe in self._requests if status >= 500 and not probe)
            escalations = len(self._escalations)
        n = len(durations)
        return SloSnapshot(
            window_s=self.window_s,
            requests=n,
            server_errors=errors,
            not_ready=unready,
            error_rate=round(errors / n, 4) if n else 0.0,
            p95_ms=durations[math.ceil(0.95 * n) - 1] if n else None,
            escalations=escalations,
            dropped=dropped,
        )

    async def subscribe(self, snapshot_every: float) -> AsyncIterator[OpsEvent]:
        """The current snapshot, then every event, with a fresh snapshot every interval."""
        loop = asyncio.get_running_loop()
        self._loop = loop
        subscriber = _Subscriber(asyncio.Queue(self._queue_size))
        self._subscribers.add(subscriber)
        try:
            yield self.snapshot()
            next_snapshot = loop.time() + snapshot_every
            while True:
                try:
                    event = await asyncio.wait_for(
                        subscriber.queue.get(), max(0.0, next_snapshot - loop.time())
                    )
                except TimeoutError:
                    yield self.snapshot(subscriber.dropped)
                    next_snapshot = loop.time() + snapshot_every
                else:
                    yield event
        finally:
            self._subscribers.discard(subscriber)

    def _fan_out(self, event: Published) -> None:
        for subscriber in list(self._subscribers):
            try:
                subscriber.queue.put_nowait(event)
            except asyncio.QueueFull:
                subscriber.dropped += 1

    def _trim(self, now: float) -> None:
        horizon = now - self.window_s
        while self._requests and self._requests[0][0] < horizon:
            self._requests.popleft()
        while self._escalations and self._escalations[0] < horizon:
            self._escalations.popleft()


class ObservedEscalations:
    """The ticket repository, reporting each ticket and decision to the feed and metrics."""

    def __init__(self, inner: EscalationRepository, feed: OpsFeed, metrics: Metrics) -> None:
        self._inner = inner
        self._feed = feed
        self._metrics = metrics

    async def create(
        self, triggers: list[str], assigned_to: str, context: dict[str, Any]
    ) -> EscalationTicket:
        ticket = await self._inner.create(
            triggers=triggers, assigned_to=assigned_to, context=context
        )
        for trigger in ticket.triggers:
            self._metrics.escalations.labels(trigger=trigger).inc()
        self._feed.publish(
            TicketOpened(
                ticket_id=ticket.ticket_id,
                triggers=ticket.triggers,
                assigned_to=ticket.assigned_to,
            )
        )
        return ticket

    async def get(self, ticket_id: str, raised_by: str | None = None) -> EscalationTicket:
        return await self._inner.get(ticket_id, raised_by)

    async def list_tickets(
        self,
        status: TicketStatus | None = None,
        limit: int | None = None,
        raised_by: str | None = None,
    ) -> list[EscalationTicket]:
        return await self._inner.list_tickets(status, limit, raised_by)

    async def decide(self, ticket_id: str, decision: Decision) -> EscalationTicket:
        ticket = await self._inner.decide(ticket_id, decision)
        self._metrics.decisions.labels(outcome=decision.outcome).inc()
        self._feed.publish(
            TicketDecided(
                ticket_id=ticket_id,
                outcome=decision.outcome,
                decided_by=decision.decided_by.value,
            )
        )
        return ticket
