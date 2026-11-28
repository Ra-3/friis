"""The context packet every escalation ticket carries (Tracker Task 26, FR-22, SLO 19).

A reviewer decides from the ticket alone, so each ticket holds six parts:

    conversation      the thread's turns, ending with the question that escalated
    clauses           the policy clauses the answer quoted, with page and text
    sql_results       each query's template, parameters and rows (the first ten)
    risk_tier         the risk level, and where it came from
    confidence        A8's score for the draft
    reasoning_trace   each step's outcome, ending with the triggers and why each fired

`build_packet` assembles them from a run. `packet_gaps` is SLO 19's schema check: it
lists what a ticket lacks, and an empty list means the packet is complete. A route
that reads documents or data may show none only when the ticket says why: something
could not be got (`missing`), or that part was not needed (`empty_because`). An empty
part is therefore never mistaken for a complete one.
"""

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from friis.escalation.triggers import EscalationFacts, TriggerHit
from friis.retrieval.search import Retrieved
from friis.schemas import DataProvenance, RiskLevel, Route

PARTS = ("conversation", "clauses", "sql_results", "risk_tier", "confidence", "reasoning_trace")
DOCUMENT_ROUTES = {Route.RAG, Route.HYBRID, Route.MULTI_AGENT}
DATA_ROUTES = {Route.SQL, Route.HYBRID, Route.MULTI_AGENT}
MAX_ROWS = 10  # rows of each query kept in a ticket; row_count says how many there were
MAX_CLAUSE_CHARS = 1000
NOT_ASSESSED = "not assessed: this answer needed no risk assessment"


class PacketTurn(BaseModel):
    speaker: Literal["user", "assistant"]
    text: str


class PacketClause(BaseModel):
    citation: str  # "FRIIS-DOC-001 §2"
    title: str
    page: int | None = None
    text: str
    # A passage of an uploaded document (ADR-018), and the file's name. A reviewer decides
    # from the ticket: an upload, a visitor's unshared one included, must not read there
    # as one of the policies that ship with FRIIS. A ticket written before uploads existed
    # has neither field.
    uploaded: bool = False
    document: str | None = None


class PacketSqlResult(BaseModel):
    template: str
    table: str
    params: dict[str, Any]
    row_count: int
    rows: list[dict[str, Any]]


class PacketRiskTier(BaseModel):
    level: RiskLevel | None
    basis: str  # where the level came from, or why there is none


class PacketStep(BaseModel):
    model_config = ConfigDict(extra="allow")  # each step adds what it decided

    step: str


class ContextPacket(BaseModel):
    conversation: list[PacketTurn] = Field(min_length=1)
    clauses: list[PacketClause]
    sql_results: list[PacketSqlResult]
    risk_tier: PacketRiskTier
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning_trace: list[PacketStep] = Field(min_length=1)


def packet_gaps(context: dict[str, Any]) -> list[str]:
    """What a ticket's packet lacks, as "<part>: <what is wrong>"; empty when complete."""
    absent = [f"{part}: absent" for part in PARTS if part not in context]
    if absent:
        return absent
    try:
        packet = ContextPacket.model_validate({part: context[part] for part in PARTS})
    except ValidationError as exc:
        return sorted({f"{error['loc'][0]}: {error['msg']}" for error in exc.errors()})
    gaps = []
    could_not_get = bool(context.get("missing"))
    not_needed = context.get("empty_because") or {}
    route = context.get("route")
    for part, routes, found in (
        ("clauses", DOCUMENT_ROUTES, packet.clauses),
        ("sql_results", DATA_ROUTES, packet.sql_results),
    ):
        if route in routes and not found and not could_not_get and part not in not_needed:
            gaps.append(f"{part}: none, and the ticket does not say why")
    return gaps


def trigger_reason(trigger: str, facts: EscalationFacts, limits: dict[str, Any]) -> str:
    """Why this trigger fired, in the facts' own numbers (limits: the policy's escalation)."""
    if trigger == "E2":
        why = []
        if facts.risk_score is not None and facts.risk_score > limits["notify_score_above"]:
            why.append(f"risk score {facts.risk_score} is above {limits['notify_score_above']}")
        if (facts.approval_tier_requested or 0) >= limits["human_only_from_tier"]:
            why.append(f"a Tier {facts.approval_tier_requested} approval was requested")
        return " and ".join(why)
    if trigger == "E3":
        return (
            f"the largest holding is {facts.max_holding_pct_of_nav:g}% of NAV,"
            f" above {limits['concentration_nav_pct']}%"
        )
    if trigger == "E9":
        why = ["required data is missing"] if facts.missing_data else []
        if facts.confidence is not None and facts.confidence < limits["confidence_floor"]:
            floor = limits["confidence_floor"]
            why.append(f"confidence {facts.confidence:.2f} is below {floor:.2f}")
        return " and ".join(why)
    return {
        "E1": "escalation_flag is set on the asset",
        "E4": "the drawdown limit is breached",
        "E5": "restricted jurisdiction, investigation, AML/KYC or sanctions exposure",
        "E6": "the request asks to override a limit or a flag",
        "E7": "a decision was requested without a current risk assessment",
        "E8": "the sources give different rules",
    }[trigger]


def build_packet(
    *,
    conversation: Sequence[dict[str, str]],
    clauses: Sequence[Retrieved],
    rows: dict[str, list[dict[str, Any]]],
    provenance: Sequence[DataProvenance],
    level: RiskLevel | None,
    level_basis: str,
    confidence: float,
    steps: Sequence[dict[str, Any]],
    hits: Sequence[TriggerHit],
    facts: EscalationFacts,
    limits: dict[str, Any],
) -> dict[str, Any]:
    """The six parts of a ticket, from what the run gathered."""
    results = []
    for source in provenance:
        template = str(source.params.get("template", ""))
        found = rows.get(template, [])
        results.append(
            {
                "template": template,
                "table": source.table,
                "params": {k: v for k, v in source.params.items() if k != "template"},
                "row_count": len(found),
                "rows": found[:MAX_ROWS],
            }
        )
    fired = [
        {
            "id": hit.id,
            "why": trigger_reason(hit.id, facts, limits),
            "goes_to": hit.goes_to,
            "source": hit.source,
        }
        for hit in hits
    ]
    return {
        "conversation": list(conversation),
        "clauses": [
            {
                "citation": clause.citation,
                "title": clause.section_title,
                "page": clause.page,
                "text": clause.text[:MAX_CLAUSE_CHARS],
                "uploaded": clause.doc_id >= "FRIIS-DOC-100",
                "document": clause.upload_name,
            }
            for clause in clauses
        ],
        "sql_results": results,
        "risk_tier": {"level": level, "basis": level_basis},
        "confidence": confidence,
        "reasoning_trace": [*steps, {"step": "triggers", "fired": fired}],
    }
