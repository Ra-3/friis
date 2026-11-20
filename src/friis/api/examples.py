"""Swagger examples, attached to the routes in api/routers/.

Inputs come from the starter data. Tool results, the fail-closed answer and the
tickets are what the code returns today, and tests/test_openapi.py checks them,
so the documentation cannot drift from the code. The fail-closed answer is what
Prototype 1 says with no database behind it (Swagger's default settings). The one
exception is the cited answer, which shows the target shape of a gpt-5-mini answer;
its numbers still come from limit_check.
"""

from typing import Any

from friis.orchestration.compose import OFFLINE_LABEL

Example = dict[str, Any]


def named(summary: str, value: Any) -> Example:
    return {"summary": summary, "value": value}


def returns(status: int, **examples: Example) -> dict[int | str, dict[str, Any]]:
    """A `responses` entry that adds named examples to the route's own response schema."""
    return {status: {"content": {"application/json": {"examples": examples}}}}


TICKET_ID = "3f6c0d2e-8b1a-4c5e-9d2f-6a7b8c9d0e1f"
QUESTION = "Is the Global Growth Fund within its concentration limits?"

# ---- POST /api/v1/queries -----------------------------------------------------

QUERY_REQUEST = {
    "globalGrowthFund": named(
        "A limit check on the Global Growth Fund",
        {"question": QUESTION, "thread_id": "pm-session-1"},
    )
}

NOT_ESTABLISHED = "the policy documents are not indexed; the database is not connected"
# ADR-002: the question names a known conflict (P1), so its clauses are cited even with
# no database, and the strictest rule goes to a Risk Manager (E8) as well as E9.
CONFLICT_P1 = (
    "The documents give different rules on the single-holding limit (P1): FRIIS-DOC-001 §2,"
    " FRIIS-DOC-002 §4, FRIIS-DOC-007 §2. The strictest rule applies, and a Risk Manager"
    " reviews the answer."
)
CONFLICT_GOES_TO = "Strictest rule applied and both cited, then Risk Manager"
NO_DATABASE_DRAFT = f"{CONFLICT_P1}\nNot established: {NOT_ESTABLISHED}.\n{OFFLINE_LABEL}"
FAIL_CLOSED_RESPONSE: Example = {
    "answer": f"{NO_DATABASE_DRAFT}\nPassed to {CONFLICT_GOES_TO} (E8, E9).",
    "route": "hybrid",
    "risk_level": None,
    "confidence": 0.75,
    "citations": [
        {"doc": "FRIIS-DOC-001", "section": "2", "page": None},
        {"doc": "FRIIS-DOC-002", "section": "4", "page": None},
        {"doc": "FRIIS-DOC-007", "section": "2", "page": None},
    ],
    "data_provenance": [],
    "escalation": {
        "required": True,
        "triggers": ["E8", "E9"],
        "assigned_to": CONFLICT_GOES_TO,
        "ticket_id": TICKET_ID,
    },
}

CITED_ANSWER_TARGET: Example = {
    "answer": (
        "Not fully. Apple Inc (8.5%) and Microsoft Corp (7.2%) are above the 5% single-issuer "
        "limit in FRIIS-DOC-001 §2, although within the 12% limit for High-risk portfolios in "
        "FRIIS-DOC-002 §4. The policies disagree, so the stricter 5% applies and a Risk Manager "
        "will review this (E8). The Technology sector, at 15.7%, is within its 25% limit "
        "(FRIIS-DOC-001 §3)."
    ),
    "route": "hybrid",
    "risk_level": "high",
    "confidence": 0.92,
    "citations": [
        {"doc": "FRIIS-DOC-001", "section": "§2", "page": None},
        {"doc": "FRIIS-DOC-002", "section": "§4", "page": None},
        {"doc": "FRIIS-DOC-001", "section": "§3", "page": None},
    ],
    "data_provenance": [
        {
            "tool": "sql_query",
            "table": "portfolio_holdings",
            "params": {"template": "holdings_by_portfolio", "portfolio_id": 1},
        },
        {
            "tool": "limit_check",
            "table": "config/policy_limits.yaml",
            "params": {"portfolio_category": "High"},
        },
    ],
    "escalation": {
        "required": True,
        "triggers": ["E8"],
        "assigned_to": "Strictest rule applied and both cited, then Risk Manager",
        "ticket_id": TICKET_ID,
    },
}

QUERY_RESPONSES = returns(
    200,
    failClosedToday=named(
        "No database behind FRIIS: it cannot check, so the question goes to a person (E9)",
        FAIL_CLOSED_RESPONSE,
    ),
    citedAnswerTarget=named(
        "From Sprint 5: a cited answer that is also escalated (sources disagree, E8)",
        CITED_ANSWER_TARGET,
    ),
)

VALIDATION_PROBLEM: Example = {
    "type": "about:blank",
    "title": "Unprocessable Entity",
    "status": 422,
    "detail": "One or more fields are invalid.",
    "instance": "/api/v1/queries",
    "request_id": "6b1e9f0a2c3d",
    "errors": [
        {
            "loc": ["body", "question"],
            "msg": "String should have at least 3 characters",
            "type": "string_too_short",
        }
    ],
}

QUERY_PROBLEMS = returns(
    422, questionTooShort=named("A question under 3 characters", VALIDATION_PROBLEM)
)

SERVER_PROBLEM: Example = {
    "type": "about:blank",
    "title": "Internal Server Error",
    "status": 500,
    "detail": "Nothing was answered. Quote the request ID when reporting this.",
    "instance": "/api/v1/queries",
    "request_id": "6b1e9f0a2c3d",
}

SERVER_PROBLEMS = returns(500, failClosed=named("Any unexpected error", SERVER_PROBLEM))

# ---- /api/v1/escalations ------------------------------------------------------

PENDING_TICKET: Example = {
    "ticket_id": TICKET_ID,
    "created_at": "2026-11-06T09:30:00Z",
    "status": "pending",
    "triggers": ["E8", "E9"],
    "assigned_to": CONFLICT_GOES_TO,
    "context": {
        "question": QUESTION,
        "thread_id": "pm-session-1",
        "user_role": "portfolio_manager",
        "request_id": "6b1e9f0a2c3d",
        "route": "hybrid",
        "use_case": "UC-03",
        "decided_by": "rule",
        # The six parts of the context packet (SLO 19). With no database there are no
        # clauses and no rows to show, and `missing` says why.
        "conversation": [{"speaker": "user", "text": QUESTION}],
        "clauses": [],
        "sql_results": [],
        "risk_tier": {
            "level": None,
            "basis": "not assessed: this answer needed no risk assessment",
        },
        "confidence": 0.75,
        "reasoning_trace": [
            {"step": "routed", "route": "hybrid", "risk_level": None, "decided_by": "rule"},
            {"step": "evidence", "agent": "A3", "items": 0},
            {"step": "evidence", "agent": "A4", "items": 0},
            {"step": "evidence", "agent": "A5", "items": 0},
            {"step": "drafted", "attempt": 1},
            {"step": "verified", "verdict": "pass", "confidence": 0.75},
            {
                "step": "triggers",
                "fired": [
                    {
                        "id": "E8",
                        "why": "the sources give different rules",
                        "goes_to": CONFLICT_GOES_TO,
                        "source": "Master brief",
                    },
                    {
                        "id": "E9",
                        "why": "required data is missing",
                        "goes_to": "Human analyst",
                        "source": "Master brief",
                    },
                ],
            },
        ],
        "facts": {"sources_conflict": True, "confidence": 0.75, "missing_data": True},
        "findings": [],
        "missing": NOT_ESTABLISHED.split("; "),
        "empty_because": {},
        "citations": [],
        "draft": NO_DATABASE_DRAFT,
        "draft_check": {"ungrounded": [], "forbidden": [], "unsupported": []},
        "writer": "offline-stand-in",
    },
    "decision": None,
}

DECISION_REQUEST = {
    "reject": named(
        "Reject until a current risk assessment exists",
        {"outcome": "rejected", "note": "Needs a current risk assessment first."},
    )
}

DECIDED_TICKET: Example = {
    **PENDING_TICKET,
    "status": "rejected",
    "decision": {
        "outcome": "rejected",
        "note": "Needs a current risk assessment first.",
        "decided_by": "risk_manager",
        "decided_at": "2026-11-06T10:05:00Z",
    },
}

TICKET_LIST_RESPONSES = returns(200, pending=named("One pending ticket", [PENDING_TICKET]))
TICKET_RESPONSES = returns(200, pending=named("A pending E9 ticket", PENDING_TICKET))
DECISION_RESPONSES = returns(200, rejected=named("The ticket after a rejection", DECIDED_TICKET))

# ---- /api/v1/tools ------------------------------------------------------------

RISK_TIER_REQUEST = {"score78": named("The Emerging Market ETF's latest score", {"score": 78})}
RISK_TIER: Example = {
    "tier": 4,
    "level": "High",
    "min_score": 66,
    "max_score": 80,
    "max_position_pct": 5.0,
    "source": "FRIIS-DOC-007 §2",
}
RISK_TIER_RESPONSES = returns(200, tier4=named("Score 78 is Tier 4", RISK_TIER))

LIMIT_CHECK_INPUT: Example = {
    "portfolio_category": "High",
    "holdings": [
        {
            "asset_name": "Apple Inc",
            "sector": "Technology",
            "allocation_pct": 8.5,
            "risk_score": 45,
        },
        {"asset_name": "Microsoft Corp", "sector": "Technology", "allocation_pct": 7.2},
    ],
}
LIMIT_CHECK_REQUEST = {
    "globalGrowthFund": named("Two Global Growth Fund holdings", LIMIT_CHECK_INPUT)
}
LIMIT_RESULTS: list[Example] = [
    {
        "check": "single_holding",
        "subject": "Apple Inc",
        "actual_pct": 8.5,
        "limits": [
            {"limit_pct": 5.0, "source": "FRIIS-DOC-001 §2"},
            {"limit_pct": 10.0, "source": "FRIIS-DOC-007 §2 (Tier 2)"},
            {"limit_pct": 12.0, "source": "FRIIS-DOC-002 §4"},
        ],
        "passed": False,
        "sources_disagree": True,
    },
    {
        "check": "single_holding",
        "subject": "Microsoft Corp",
        "actual_pct": 7.2,
        "limits": [
            {"limit_pct": 5.0, "source": "FRIIS-DOC-001 §2"},
            {"limit_pct": 12.0, "source": "FRIIS-DOC-002 §4"},
        ],
        "passed": False,
        "sources_disagree": True,
    },
    {
        "check": "sector",
        "subject": "Technology",
        "actual_pct": 15.7,
        "limits": [
            {"limit_pct": 25.0, "source": "FRIIS-DOC-001 §2"},
            {"limit_pct": 25.0, "source": "FRIIS-DOC-001 §3"},
            {"limit_pct": 25.0, "source": "FRIIS-DOC-002 §4"},
            {"limit_pct": 25.0, "source": "FRIIS-DOC-005 §7"},
        ],
        "passed": True,
        "sources_disagree": False,
    },
]
LIMIT_CHECK_RESPONSES = returns(
    200, strictestWins=named("Both holdings breach 5%; the sources disagree", LIMIT_RESULTS)
)

APPROVAL_ROUTE_REQUEST = {
    "etfDecision": named("A $2M decision on a score-78 asset", {"score": 78, "amount": 2000000})
}
APPROVAL_ROUTE: Example = {
    "level": 4,
    "approver": "CRO + Investment Committee",
    "by_risk_score": 4,
    "by_amount": 2,
    "sources": ["FRIIS-DOC-007 §3", "FRIIS-DOC-003 §4"],
}
APPROVAL_ROUTE_RESPONSES = returns(
    200, level4=named("The stricter of score and amount decides", APPROVAL_ROUTE)
)
