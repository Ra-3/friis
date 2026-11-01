"""Request and response models for the API (approach doc section 7, response format)."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Role(StrEnum):
    PORTFOLIO_MANAGER = "portfolio_manager"
    RISK_MANAGER = "risk_manager"
    COMPLIANCE_OFFICER = "compliance_officer"
    CIO = "cio"


# Roles allowed to see and decide escalation tickets (DOC-003 §4-5, DOC-007 §3-4).
REVIEWER_ROLES = frozenset({Role.RISK_MANAGER, Role.COMPLIANCE_OFFICER, Role.CIO})


class Route(StrEnum):
    RAG = "rag"
    SQL = "sql"
    HYBRID = "hybrid"
    MULTI_AGENT = "multi_agent"
    ESCALATION = "escalation"


class RiskLevel(StrEnum):
    """The five FRIIS-DOC-007 §2 tier levels."""

    LOW = "low"
    MODERATE = "moderate"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    thread_id: str | None = Field(default=None, max_length=64)


class Citation(BaseModel):
    doc: str
    section: str
    page: int | None = None


class DataProvenance(BaseModel):
    tool: str
    table: str
    params: dict[str, Any] = Field(default_factory=dict)


class Escalation(BaseModel):
    required: bool
    triggers: list[str] = Field(default_factory=list)
    assigned_to: str | None = None
    ticket_id: str | None = None


class QueryResponse(BaseModel):
    answer: str
    route: Route
    risk_level: RiskLevel | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    citations: list[Citation] = Field(default_factory=list)
    data_provenance: list[DataProvenance] = Field(default_factory=list)
    escalation: Escalation


# ---- Escalation tickets (A7) ----------------------------------------------


class TicketStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class DecisionRequest(BaseModel):
    outcome: Literal["approved", "rejected"]
    note: str = Field(min_length=3, max_length=2000)


class Decision(BaseModel):
    outcome: Literal["approved", "rejected"]
    note: str
    decided_by: Role
    decided_at: datetime


class EscalationTicket(BaseModel):
    ticket_id: str
    created_at: datetime
    status: TicketStatus = TicketStatus.PENDING
    triggers: list[str]
    assigned_to: str
    # Context packet: conversation, clauses, SQL results, risk tier, confidence and
    # reasoning trace. Until the agent graph exists only the conversation is filled.
    context: dict[str, Any]
    decision: Decision | None = None


# ---- Service metadata --------------------------------------------------------


class HealthStatus(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessStatus(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, str]


class VersionInfo(BaseModel):
    name: str
    version: str
    environment: str
    api_prefix: str


class ProblemDetail(BaseModel):
    """RFC 9457 error body, returned as application/problem+json."""

    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None
    instance: str | None = None
    request_id: str | None = None
    errors: list[dict[str, Any]] | None = None
