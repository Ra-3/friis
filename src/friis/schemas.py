"""Request and response models for the API (approach doc section 7, response format)."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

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
    # Not a route the agents take: the input guardrail refused the question before any
    # agent ran (a prompt injection or a request for buy/sell advice). No ticket opens.
    REFUSED = "refused"


class RiskLevel(StrEnum):
    """The five FRIIS-DOC-007 §2 tier levels."""

    LOW = "low"
    MODERATE = "moderate"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# Text a person typed: no control characters (tab, newline and carriage return aside).
# PostgreSQL cannot store NUL; found by fuzzing the API on Postgres, where it caused a
# 500. A pattern, so the contract says it too; Pydantic already refuses unpaired
# surrogates (string_unicode).
PlainText = Annotated[str, Field(pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]*$")]


# The four specialists the supervisor can send out (orchestration/plan.py, SPECIALISTS).
Specialist = Literal[
    "document_retrieval", "portfolio_analytics", "risk_assessment", "compliance_validation"
]


# How hard the model is asked to reason before it answers (llm/usage.py, EFFORTS).
Effort = Literal["minimal", "low", "medium"]


class Reasoning(BaseModel):
    """The reasoning effort a question asks of the model, for each side of a run. Every
    SLO was measured at minimal, the default: more effort costs more and takes longer.
    The plan itself is always made at minimal, whatever is set here."""

    orchestrator: Effort = "minimal"  # A1's summary and A8's check of it; never A2's plan
    specialists: Effort = "minimal"  # A3's rewrite, A4's choice of a query


class QueryRequest(BaseModel):
    question: PlainText = Field(min_length=3, max_length=2000)
    # The same rule as GET /threads/{thread_id}, so every thread can be read back.
    thread_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$"
    )
    # Specialists the asker adds after reading the plan (previewPlan). A plan only grows:
    # none is removed, so a question never skips a check the rules or the model's own
    # plan give it.
    also: list[Specialist] = Field(default_factory=list, max_length=4)
    reasoning: Reasoning = Field(default_factory=Reasoning)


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


class ThreadTurn(BaseModel):
    turn: int
    speaker: Literal["user", "assistant"]
    text: str
    created_at: datetime


class ThreadHistory(BaseModel):
    thread_id: str
    turns: list[ThreadTurn]
    in_prompt: int = Field(description="Turns the next answer sees (the memory window)")
    omitted: int = Field(description="Earlier turns outside the window")


class SummarySentence(BaseModel):
    text: str
    sources: list[str] = Field(
        description="The clauses and tools the sentence rests on, each one cited in `answer`",
        examples=[["FRIIS-DOC-002 §4"]],
    )


class Summary(BaseModel):
    """A short reading aid above the evidence (the hybrid answer, ADR-013).

    GPT-5 Mini writes it from the evidence in `answer`; A8 checks it against that
    evidence and has it rewritten once. It adds no fact: every number and every source
    in it is in `answer`. A summary that fails its check is not sent at all.
    """

    sentences: list[SummarySentence]
    writer: str = Field(description="The model that wrote it", examples=["gpt-5-mini-2025-08-07"])


class QueryResponse(BaseModel):
    answer: str
    route: Route
    risk_level: RiskLevel | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    citations: list[Citation] = Field(default_factory=list)
    data_provenance: list[DataProvenance] = Field(default_factory=list)
    escalation: Escalation
    summary: Summary | None = Field(
        None,
        description=(
            "Written only for an answer from the documents that is released as it stands:"
            " never for a lookup, a refusal or a question passed to a person."
        ),
    )
    scope: str | None = Field(
        None,
        description=(
            "Set when the rows behind the answer were limited to the portfolios the caller"
            " manages (a portfolio manager who has logged in): it names them. None when"
            " nothing was limited."
        ),
    )
    reasoning: Reasoning | None = Field(
        None,
        description=(
            "Set when the asker raised the model's reasoning effort for this question. None"
            " at the default, minimal, which is what every SLO was measured with."
        ),
    )


# ---- Escalation tickets (A7) ----------------------------------------------


class PlannedSpecialist(BaseModel):
    agent: str = Field(examples=["A3"])
    specialist: Specialist
    runs: bool  # whether the supervisor sends it out for this question
    stage: int | None = None  # the specialists of one stage run at the same time
    # Who put it into the plan: the model (or the offline stand-in), a routing rule,
    # another specialist that needs it, or the asker. None when it is left out.
    by: Literal["model", "stand_in", "rule", "needed", "asker"] | None = None
    why: str  # why it runs, or why it is left out, in a sentence
    will: list[str] = Field(default_factory=list)  # what it will do, in order


class FollowUp(BaseModel):
    """Something the question leaves unsaid, where saying it changes what is read."""

    ask: str
    options: list[str]
    # Added to the question when an option is picked; "{option}" stands for the choice.
    phrase: str
    needed: bool  # without an answer, the question goes to a person


class PlanPreview(BaseModel):
    """How FRIIS read a question and what a run would do, before anything runs."""

    question: str
    # "answer": specialists work on it. "refused": a guard stops it. "person": it is
    # passed to a person without an answer (an override request, or nothing could route it).
    outcome: Literal["answer", "refused", "person"]
    says: str  # the plan in one or two sentences
    route: Route
    intent: str | None = None
    use_case: str | None = None
    decided_by: str | None = None  # who decided the route: rule, model, stand_in, ...
    rules: list[str] = Field(default_factory=list)  # the routing rules that matched
    names: dict[str, Any] = Field(default_factory=dict)  # what the question names
    specialists: list[PlannedSpecialist] = Field(default_factory=list)
    model_calls: list[str] = Field(default_factory=list)  # every call a run makes to the model
    follow_ups: list[FollowUp] = Field(default_factory=list)
    cost_usd: float = 0.0  # what this preview cost (one planning call, or none)


class IngestionRequest(BaseModel):
    # "preview" reads the PDFs and writes nothing. "run" also stores the chunks and
    # their vectors.
    mode: Literal["preview", "run"] = "preview"


class IngestedDocument(BaseModel):
    doc_id: str = Field(examples=["FRIIS-DOC-001"])
    file: str
    pages: int
    sections: int
    clauses: int
    table_rows: int
    chunks: int


class IngestionStage(BaseModel):
    key: Literal["read", "tables", "chunk", "signs", "store", "embed"]
    name: str
    says: str  # what the stage did, in numbers; or what a run would do
    done: bool  # False for the two writing stages of a preview, or a stage that failed


class ChunkSample(BaseModel):
    """One chunk as it is stored: what an answer quotes, and where it is from."""

    chunk_id: str
    doc_id: str
    section: str
    section_title: str
    page: int
    kind: str
    text: str


class IngestionReport(BaseModel):
    """The ingestion pipeline, stage by stage, for the seven policy PDFs."""

    mode: Literal["preview", "run"]
    corpus_version: str  # a hash of the PDFs
    stored_version: str | None  # what the database held before; None without one
    changes: bool  # whether these PDFs differ from what was stored
    documents: list[IngestedDocument]
    stages: list[IngestionStage]
    samples: list[ChunkSample]  # a clause and a table row
    chunks: int
    took_ms: float


class TicketStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class DecisionRequest(BaseModel):
    outcome: Literal["approved", "rejected"]
    note: PlainText = Field(min_length=3, max_length=2000)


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
    # The request's details and the six-part context packet a reviewer decides from:
    # conversation, clauses, SQL results, risk tier, confidence and reasoning trace
    # (escalation/packet.py, SLO 19).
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


class LoginRequest(BaseModel):
    """An administrator creates each account (python -m friis.auth create-user)."""

    email: str = Field(min_length=3, max_length=254, examples=["risk.manager@example.com"])
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Seconds until the token expires; then log in again")
    role: Role


class Auth0Config(BaseModel):
    """What a web client needs to send a user to Auth0. None of it is secret."""

    domain: str = Field(examples=["dev-abc123.us.auth0.com"])
    client_id: str = Field(description="The web client's application ID at Auth0")
    audience: str = Field(
        description="This API's identifier at Auth0", examples=["https://friis-api"]
    )


class LoginConfig(BaseModel):
    """How this service expects a caller to prove who they are."""

    mode: Literal["header", "jwt", "auth0"]
    auth0: Auth0Config | None = Field(None, description="Set only when mode is auth0")


class CallerInfo(BaseModel):
    """Who the service takes the caller to be, from the token (or, in header mode, the header)."""

    role: Role
    user_id: str | None = Field(None, description="None in header mode: there are no users")
    email: str | None = None
    manages: str | None = Field(
        None,
        description=(
            "The portfolio manager this login is, as the data names them. A portfolio"
            " manager who has logged in reads those portfolios' rows only; None manages none"
        ),
    )
