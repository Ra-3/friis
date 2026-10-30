"""Request and response models for the API (approach doc section 7, response format)."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Role(StrEnum):
    PORTFOLIO_MANAGER = "portfolio_manager"
    RISK_MANAGER = "risk_manager"
    COMPLIANCE_OFFICER = "compliance_officer"
    CIO = "cio"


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
    thread_id: str | None = None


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


class QueryResponse(BaseModel):
    answer: str
    route: Route
    risk_level: RiskLevel | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    citations: list[Citation] = Field(default_factory=list)
    data_provenance: list[DataProvenance] = Field(default_factory=list)
    escalation: Escalation
