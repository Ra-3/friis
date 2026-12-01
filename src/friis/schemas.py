"""Request and response models for the API (approach doc section 7, response format)."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StrictBool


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
# One line of text: a name, an address, an ID. No control character at all, so no NUL
# reaches PostgreSQL and no line break reaches the subject of an email.
OneLine = Annotated[str, Field(pattern=r"^[^\x00-\x1f\x7f]*$")]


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
    # Where the passage is from, and how it was found (ADR-018).
    uploaded: bool = Field(
        default=False,
        description="The document was uploaded: it is not one of those that ship with FRIIS",
    )
    title: str | None = Field(default=None, description="An uploaded document's file name")
    found_by: list[Literal["vector", "keyword", "cited"]] = Field(
        default_factory=list,
        description=(
            "The searches that returned the passage. `cited`: it was not searched for,"
            " a rule names its section. Empty for a clause a tool applied."
        ),
    )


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


# ---- Figures on an answer (ADR-017) ----------------------------------------------
# A figure is a second reading of the evidence, built by code beside the finding it
# illustrates (orchestration/figures.py). Four kinds, and no other.


class FigureRow(BaseModel):
    label: str
    value: float
    # What the value is held against: its strictest limit, or its benchmark.
    against: float | None = None
    # The row the finding is about: over its limit, trailing, flagged.
    marked: bool = False


class FigureLine(BaseModel):
    """One value that every row of a bar chart is held against."""

    value: float
    label: str


class BarsFigure(BaseModel):
    """Named rows, one value each: the marked rows first, then the largest."""

    kind: Literal["bars"] = "bars"
    title: str
    unit: str = Field(description='"%", "score", "USD", or "" for a plain number')
    rows: list[FigureRow]
    against: str | None = Field(default=None, description="What a row's second value is")
    marked: str | None = Field(default=None, description="What a marked row means, in words")
    line: FigureLine | None = None
    note: str | None = Field(default=None, description="What was left out, when rows were cut")
    sources: list[str]


class FigureSeries(BaseModel):
    name: str
    values: list[float]


class LinesFigure(BaseModel):
    """One or two series over the same dates: the subject, then what it is held against."""

    kind: Literal["lines"] = "lines"
    title: str
    unit: str
    dates: list[str] = Field(description="ISO dates, in order", examples=[["2025-01-01"]])
    series: list[FigureSeries]
    note: str | None = None
    sources: list[str]


class ShareFigure(BaseModel):
    """A pictograph: so many of so many."""

    kind: Literal["share"] = "share"
    title: str
    count: int = Field(ge=0)
    total: int = Field(ge=1)
    noun: str = Field(description="What is counted, in the plural", examples=["portfolios"])
    says: str = Field(description="What the counted ones do", examples=["trail their benchmark"])
    sources: list[str]


class LadderStep(BaseModel):
    label: str
    detail: str | None = None


class LadderFigure(BaseModel):
    """A pictograph: ordered steps, with one of them marked."""

    kind: Literal["ladder"] = "ladder"
    title: str
    steps: list[LadderStep]
    at: int = Field(ge=0, description="The marked step, counted from 0")
    says: str = Field(description="What the mark means", examples=["required for this decision"])
    sources: list[str]


Figure = Annotated[
    BarsFigure | LinesFigure | ShareFigure | LadderFigure, Field(discriminator="kind")
]


class QueryResponse(BaseModel):
    answer: str
    route: Route
    risk_level: RiskLevel | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    citations: list[Citation] = Field(default_factory=list)
    data_provenance: list[DataProvenance] = Field(default_factory=list)
    figures: list[Figure] = Field(
        default_factory=list,
        max_length=4,
        description=(
            "The answer's numbers as figures, built by code from the rows the question read"
            " and the values the tools returned: never by the model. Empty for an answer"
            " from the documents alone, a refusal, and an answer that was withheld."
        ),
    )
    escalation: Escalation
    summary: Summary | None = Field(
        default=None,
        description=(
            "Written only for an answer from the documents that is released as it stands:"
            " never for a lookup, a refusal or a question passed to a person."
        ),
    )
    scope: str | None = Field(
        default=None,
        description=(
            "Set when the rows behind the answer were limited to the portfolios the caller"
            " manages (a portfolio manager who has logged in): it names them. None when"
            " nothing was limited."
        ),
    )
    reasoning: Reasoning | None = Field(
        default=None,
        description=(
            "Set when the asker raised the model's reasoning effort for this question. None"
            " at the default, minimal, which is what every SLO was measured with."
        ),
    )


# ---- The documents a question searches, and uploads (ADR-018) --------------------


class DocumentScreening(BaseModel):
    """What the document screener, A9, did to an upload before it was stored (ADR-019):
    counts and page numbers, never the document's text."""

    masked: dict[str, int] = Field(
        description=(
            "What was replaced by a fixed mark, by kind, with how often: personal data"
            " (email address, phone number, account number, card number, ID number) and"
            " keys or passwords"
        ),
        examples=[{"email address": 2, "phone number": 1}],
    )
    withheld_pages: list[int] = Field(
        description=(
            "The pages a passage was taken from because it gave its reader an order; 0"
            " stands for the file's name. A document that lost a passage is not shared"
            " until a reviewer shares it"
        ),
        examples=[[3]],
    )
    measured: int = Field(
        description=(
            "Passages measured against the documents that ship with FRIIS; 0 when nothing"
            " was measured (no embedding model is configured)"
        ),
        examples=[24],
    )
    related: int = Field(description="Of those, close to a shipped passage", examples=[21])
    judged_by: Literal["measure", "model", "nobody"] = Field(
        description=(
            "Who settled that the document is about the same subject: the measure alone,"
            " GPT-5 Mini where the measure was between its two lines, or nobody when"
            " nothing was measured"
        )
    )


class CorpusDocument(BaseModel):
    """One document a question may search: one that ships with FRIIS, or an upload."""

    doc_id: str = Field(examples=["FRIIS-DOC-101"])
    name: str | None = Field(
        default=None,
        description="The PDF's file name; null for a shipped document whose file is not on disk",
    )
    uploaded: bool
    shared: bool = Field(
        description=(
            "Every question searches it. False: only its uploader's questions do, until a"
            " reviewer shares it"
        )
    )
    yours: bool = Field(description="The caller uploaded it")
    pages: int
    sections: int
    passages: int
    uploaded_role: str | None = None
    uploaded_at: datetime | None = None
    shared_at: datetime | None = None
    ingested_at: datetime | None = Field(
        default=None,
        description=(
            "When its passages were last stored; null for passages stored before FRIIS kept"
            " the time (migration 0011)"
        ),
    )
    screening: DocumentScreening | None = Field(
        default=None,
        description="What the screener did before it was stored; null for a shipped document",
    )
    kept_until: datetime | None = Field(
        default=None,
        description=(
            "When an upload that is not shared is removed by itself (ADR-021); null for a"
            " document that stays until somebody removes it"
        ),
    )


class DocumentCheck(BaseModel):
    """What an upload of this file would store (ADR-021). Nothing was stored, and a file an
    upload would refuse is refused here in the same words."""

    name: str = Field(examples=["Vendor Risk Policy.pdf"])
    pages: int
    passages: int
    screening: DocumentScreening


class UploadLimits(BaseModel):
    megabytes: int
    pages: int
    passages: int
    each: int = Field(
        description="How many uploads one person may hold: so many may be ingested together"
    )
    keep_hours: int = Field(
        description="How long an upload that is not shared is kept; 0: until it is removed"
    )


class DocumentList(BaseModel):
    uploads: Literal["off", "on"]
    may_share: bool = Field(description="The caller is a reviewer who may share and remove any")
    limits: UploadLimits
    documents: list[CorpusDocument]


class DocumentChange(BaseModel):
    """One line of the documents' history (ADR-020): a document that was added, shared or
    removed, or the shipped documents ingested again."""

    change: Literal["added", "shared", "removed", "ingested"]
    at: datetime
    doc_id: str | None = Field(
        default=None,
        description="The document; null for the shipped documents, ingested together",
        examples=["FRIIS-DOC-101"],
    )
    name: str | None = Field(
        default=None, description="The PDF's file name; null where `doc_id` is"
    )
    role: str | None = Field(
        default=None,
        description=(
            "The role of whoever added or removed it. Null for a share, which is a"
            " reviewer's act, and for the shipped documents. Nobody is named"
        ),
        examples=["portfolio_manager"],
    )
    shared: bool = Field(
        description=(
            "Every question searches it, or did when it was removed. False: it is, or was,"
            " its uploader's alone, and only they and a reviewer who may act are told this line"
        )
    )
    documents: int = Field(description="How many documents the line is about")
    pages: int | None = Field(default=None, description="Null for the shipped documents together")
    passages: int


class DocumentChanges(BaseModel):
    changes: list[DocumentChange] = Field(description="The newest 100 the caller may read")
    total: int = Field(description="How many there are in all that the caller may read")


class DocumentPassage(BaseModel):
    """One passage as it is stored: what an answer quotes, and where it is from."""

    chunk_id: str
    section: str
    section_title: str
    page: int
    kind: str
    text: str


class DocumentText(BaseModel):
    document: CorpusDocument
    passages: list[DocumentPassage]


class SharedDocument(BaseModel):
    document: CorpusDocument
    vectors: bool = Field(
        description=(
            "False: the keyword search finds it for everybody already, and the vector"
            " search will once the call is made again"
        )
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
    auth0: Auth0Config | None = Field(default=None, description="Set only when mode is auth0")
    approval: Literal["dashboard", "email"] = Field(
        default="dashboard",
        description=(
            "How a new account gets in. `dashboard`: the owner gives it a role in the Auth0"
            " dashboard. `email`: the first Google logins are let in to a protected view, and"
            " for every later account the owner gets an email with Approve and Deny"
        ),
    )


class AccessQuestion(BaseModel):
    """What Auth0's Action tells FRIIS about a login that has no role at Auth0 (ADR-016)."""

    subject: OneLine = Field(
        min_length=1, max_length=255, description="Auth0's ID for the account: the token's `sub`"
    )
    email: OneLine = Field(min_length=3, max_length=254)
    # Strict: only JSON's true is true. A 1 or a "true" is refused, because this flag
    # decides whether an account may take a seat (found by fuzzing the contract).
    email_verified: StrictBool = Field(
        default=False,
        description="Whether the address is confirmed; an unconfirmed one gets nothing",
    )
    name: OneLine = Field(default="", max_length=300)
    connection: OneLine = Field(
        min_length=1,
        max_length=60,
        description="How the account logged in, as Auth0 names it: `google-oauth2`, `auth0`",
    )


class AccessAnswer(BaseModel):
    """What the Action is told: where the account stands, and the role to write."""

    state: Literal["seated", "asked", "approved", "denied", "unconfirmed"] = Field(
        description=(
            "`seated`: one of the first Google logins, in at once. `asked`: waiting for the"
            " owner. `approved` and `denied`: what the owner decided. `unconfirmed`: the"
            " address is not confirmed yet, and nothing was written"
        )
    )
    role: Literal["cio_protected"] | None = Field(
        description="The one role these calls give, for an account that is in; otherwise null"
    )


class AccessLink(BaseModel):
    """The token of a link from one of FRIIS's emails: what follows `#t=` in its address."""

    # Two runs of base64url and the dot between them: nothing else is a link's token.
    token: str = Field(min_length=1, max_length=1024, pattern=r"^[A-Za-z0-9_.-]+$")


class AccessDecision(AccessLink):
    decision: Literal["approve", "deny"]


class AccessRequestView(BaseModel):
    """One account that asked to get in, as the page behind an email's button shows it."""

    email: str
    name: str
    logged_in_with: str = Field(description="In a reader's words: Google, an email and a password")
    state: Literal["seated", "asked", "approved", "denied"]
    seat: int | None = Field(description="The open seat it took, kept when it is removed")
    seats: int = Field(description="How many seats are open in all")
    asked_at: datetime
    decided_at: datetime | None
    choices: list[Literal["approve", "deny"]] = Field(
        description="What the holder of the link may still do about this account"
    )


class CallerInfo(BaseModel):
    """Who the service takes the caller to be, from the token (or, in header mode, the header)."""

    role: Role
    user_id: str | None = Field(default=None, description="None in header mode: there are no users")
    email: str | None = None
    manages: str | None = Field(
        default=None,
        description=(
            "The portfolio manager this login is, as the data names them. A portfolio"
            " manager who has logged in reads those portfolios' rows only; None manages none"
        ),
    )
    protected: bool = Field(
        default=False,
        description=(
            "A visitor's login (an open seat, or the owner's approval by email): it reads and"
            " asks as its role does, and may not decide a ticket or run the ingestion"
        ),
    )
