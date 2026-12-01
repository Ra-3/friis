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


def cited(doc: str, section: str, page: int | None = None, *found_by: str) -> Example:
    """A citation as a response carries it: a shipped document's, found as named."""
    return {
        "doc": doc,
        "section": section,
        "page": page,
        "uploaded": False,  # one of the documents that ship with FRIIS
        "title": None,  # an uploaded document's file name
        "found_by": list(found_by),
    }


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
        cited("FRIIS-DOC-001", "2", None),
        cited("FRIIS-DOC-002", "4", None),
        cited("FRIIS-DOC-007", "2", None),
    ],
    "data_provenance": [],
    "figures": [],  # nothing was read, so nothing is drawn
    "escalation": {
        "required": True,
        "triggers": ["E8", "E9"],
        "assigned_to": CONFLICT_GOES_TO,
        "ticket_id": TICKET_ID,
    },
    "summary": None,  # never written for a question a person decides
    "scope": None,  # nothing was limited: set for a portfolio manager who has logged in
    "reasoning": None,  # the default effort: set when the asker raised it
}

# The figures of that answer: the numbers its sentences state, drawn by code (ADR-017).
CITED_ANSWER_FIGURES: list[Example] = [
    {
        "kind": "bars",
        "title": "Global Growth Fund: sector weights against the strictest limit",
        "unit": "%",
        "rows": [{"label": "Technology", "value": 15.7, "against": 25.0, "marked": False}],
        "against": "strictest limit",
        "marked": "over its limit",
        "line": None,
        "note": None,
        "sources": ["limit_check", "FRIIS-DOC-001 §3"],
    },
    {
        "kind": "bars",
        "title": "Global Growth Fund: holdings against the strictest limit",
        "unit": "%",
        "rows": [
            {"label": "Apple Inc", "value": 8.5, "against": 5.0, "marked": True},
            {"label": "Microsoft Corp", "value": 7.2, "against": 5.0, "marked": True},
        ],
        "against": "strictest limit",
        "marked": "over its limit",
        "line": None,
        "note": None,
        "sources": ["limit_check", "FRIIS-DOC-001 §2"],
    },
]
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
        cited("FRIIS-DOC-001", "§2", None),
        cited("FRIIS-DOC-002", "§4", None),
        cited("FRIIS-DOC-001", "§3", None),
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
    "figures": CITED_ANSWER_FIGURES,
    "escalation": {
        "required": True,
        "triggers": ["E8"],
        "assigned_to": "Strictest rule applied and both cited, then Risk Manager",
        "ticket_id": TICKET_ID,
    },
    "summary": None,
    "scope": None,
    "reasoning": None,
}

# The hybrid answer (ADR-013): the evidence, rendered by code, and above it the summary
# GPT-5 Mini wrote and A8 passed. Every number and source in the summary is in `answer`.
POLICY_ANSWER_LINES = [
    "FRIIS-DOC-002 §4 (Risk Exposure Limits by Portfolio Category): Risk Parameter: Max"
    " Drawdown Limit; Low Risk Portfolio: 4%; Medium Risk Portfolio: 8%; High Risk"
    " Portfolio: 15%; Escalation Trigger: Breach at threshold",
    "FRIIS-DOC-005 §4 (Drawdown Analysis & Recovery Policy): Portfolio Type: Medium Risk;"
    " Warning Threshold: 5%; Breach Threshold: 8%; Recovery Target: Within 120 days; Breach"
    " Action: Rebalance; risk review; committee notified; Review Authority: Risk Manager + PM",
    "Compiled from cited policy clauses and calculated findings.",
]
SUMMARISED_ANSWER: Example = {
    "answer": "\n".join(POLICY_ANSWER_LINES),
    "route": "rag",
    "risk_level": None,
    "confidence": 1.0,
    "citations": [
        cited("FRIIS-DOC-002", "4", 3),
        cited("FRIIS-DOC-005", "4", 4),
    ],
    "data_provenance": [],
    "figures": [],  # an answer from the documents alone has no number that code computed
    "escalation": {"required": False, "triggers": [], "assigned_to": None, "ticket_id": None},
    "summary": {
        "sentences": [
            {
                "text": "A Medium-risk portfolio may draw down at most 8%.",
                "sources": ["FRIIS-DOC-002 §4", "FRIIS-DOC-005 §4"],
            },
            {
                "text": (
                    "A warning is raised at 5%, and a breach is rebalanced, reviewed and"
                    " brought back within 120 days."
                ),
                "sources": ["FRIIS-DOC-005 §4"],
            },
        ],
        "writer": "gpt-5-mini-2025-08-07",
    },
    "scope": None,
    "reasoning": None,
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
    summarisedAnswer=named(
        "A policy answer released as it stands: the evidence, and a checked summary above it",
        SUMMARISED_ANSWER,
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
        "user_id": None,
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
            {
                "step": "planned",
                "stages": [["A3", "A4"], ["A5"]],
                "proposed": ["A3", "A4", "A5"],
            },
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

# ---- /api/v1/access-requests (ADR-016) ------------------------------------------

ACCESS_QUESTION = {
    "googleLogin": named(
        "A first login with Google",
        {
            "subject": "google-oauth2|108234567890123456789",
            "email": "priya.nair@example.com",
            "email_verified": True,
            "name": "Priya Nair",
            "connection": "google-oauth2",
        },
    )
}
ACCESS_SEATED: Example = {"state": "seated", "role": "cio_protected"}
ACCESS_ASKED: Example = {"state": "asked", "role": None}
ACCESS_ANSWERS = returns(
    200,
    seated=named("One of the open seats: in at once", ACCESS_SEATED),
    asked=named("The seats are taken: the owner is sent an email", ACCESS_ASKED),
)
# What follows "#t=" in a link, made up and plainly so: a real one is two runs of
# base64url, and nothing here should look like a key to a scanner of this repository.
LINK_AFTER_HASH = "example-link-from-an-email.example-signature"
ACCESS_LINK = {"fromAnEmail": named("What follows #t= in a link", {"token": LINK_AFTER_HASH})}
ACCESS_DECISION = {
    "approve": named("Let the account in", {"token": LINK_AFTER_HASH, "decision": "approve"})
}
ACCESS_WAITING: Example = {
    "email": "priya.nair@example.com",
    "name": "Priya Nair",
    "logged_in_with": "Google",
    "state": "asked",
    "seat": None,
    "seats": 5,
    "asked_at": "2026-11-28T12:00:00Z",
    "decided_at": None,
    "choices": ["approve", "deny"],
}
ACCESS_APPROVED: Example = {
    **ACCESS_WAITING,
    "state": "approved",
    "decided_at": "2026-11-28T12:04:00Z",
    "choices": ["deny"],
}
ACCESS_VIEWS = returns(200, waiting=named("An account that is waiting", ACCESS_WAITING))
ACCESS_DECIDED = returns(200, approved=named("The account after Approve", ACCESS_APPROVED))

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

# ---- /api/v1/ops (the operations dashboard) -------------------------------------
# One policy question, as the dashboard shows it: who asked, the route taken, what it
# cost, and its steps. The figures are an example, not a measurement. As everywhere in
# these views, there is no question or answer text.

OPS_REQUEST_ID = "b076e573a02144d59c375627e2c1e1b7"
OPS_REQUEST: Example = {
    "request_id": OPS_REQUEST_ID,
    "at": "2026-11-25T06:10:14.215000Z",
    "method": "POST",
    "route": "/api/v1/queries/stream",
    "status": 200,
    "duration_ms": 2412.6,
    "answer_ms": 2412.6,
    "name": "question",
    "user": "role:portfolio_manager",
    "session": "web-97649ae4-8234-4bf3-a77c-1c111113cf48",
    "tags": ["role:portfolio_manager", "route:rag", "UC-01", "decided_by:model"],
    "scores": {"confidence": 1.0, "verified": 1.0, "escalated": 0.0},
    "model_calls": 1,
    "cost_usd": 0.00024,
    "langfuse_url": f"https://cloud.langfuse.com/project/friis-example/traces/{OPS_REQUEST_ID}",
}


def _step(
    name: str, kind: str, parent: str | None, offset_ms: float, duration_ms: float, **decided: Any
) -> Example:
    return {
        "name": name,
        "kind": kind,
        "parent": parent,
        "offset_ms": offset_ms,
        "duration_ms": duration_ms,
        "status": "ok",
        "error": None,
        "decided": decided,
    }


OPS_TRACE: Example = OPS_REQUEST | {
    "steps": [
        _step("http", "span", None, 0.0, 2412.6, route="/api/v1/queries/stream", status=200),
        _step("graph.guard", "span", "http", 3.1, 0.4, verdict="pass"),
        _step("graph.classify", "span", "http", 3.9, 1702.3, route="rag", decided_by="model"),
        _step(
            "llm.complete",
            "generation",
            "graph.classify",
            4.6,
            1684.2,
            model="gpt-5-mini-2025-08-07",
            version="a2_intent_classifier.v4",
            agent="A2",
            usage_details={"input": 1042, "output": 18},
            cost_details={"total": 0.00023},
        ),
        _step("graph.retrieve", "span", "http", 1706.8, 688.5, clauses=5, grade="sufficient"),
        _step("tool.hybrid_search", "tool", "graph.retrieve", 1707.2, 687.4, outcome="ok"),
        _step(
            "embedding.batch",
            "embedding",
            "tool.hybrid_search",
            1707.6,
            302.1,
            model="text-embedding-3-small",
            texts=1,
            usage_details={"input": 14},
            cost_details={"total": 0.00001},
        ),
        _step("graph.draft", "span", "http", 2395.9, 0.9, writer="evidence-renderer-v2"),
        _step("graph.verify", "span", "http", 2397.1, 1.2, verdict="pass", confidence=1.0),
        _step("graph.triggers", "span", "http", 2398.6, 0.3, triggers=[]),
    ]
}

OPS_SUMMARY: Example = {
    "requests": 61,
    "server_errors": 0,
    "not_ready": 1,
    "in_flight": 1,
    "questions": 4,
    "escalated": 1,
    "refused": 1,
    "single_route": {
        "questions": 4,
        "p50_ms": 1890.4,
        "p95_ms": 2412.6,
        "complete_p95_ms": 2412.6,
        "target_ms": 3000.0,
    },
    "multi_agent": {
        "questions": 0,
        "p50_ms": None,
        "p95_ms": None,
        "complete_p95_ms": None,
        "target_ms": 6000.0,
    },
    "mean_cost_usd": 0.00021,
    "cost_target_usd": 0.02,
    "confidence_floor": 0.7,
    "escalations": {"E1": 1, "E6": 1},
    "decisions": {"rejected": 1},
    "guardrail_blocks": {"advice_request": 1},
    "tool_calls": {"hybrid_search": {"ok": 1}, "sql_query": {"ok": 1}},
    "routes": {"rag": 1, "sql": 1, "escalation": 1, "refused": 1},
    "spend": {
        "model_calls": 2,
        "input_tokens": 2090,
        "output_tokens": 37,
        "model_cost_usd": 0.00047,
        "embedding_tokens": 14,
        "embedding_cost_usd": 0.00001,
        "model_errors": 0,
    },
    "window": {
        "kind": "slo",
        "at": "2026-11-25T06:10:40Z",
        "window_s": 60.0,
        "requests": 9,
        "server_errors": 0,
        "not_ready": 0,
        "error_rate": 0.0,
        "p95_ms": 2412.6,
        "escalations": 1,
        "dropped": 0,
    },
    "search_index": "ready (astra-db)",
    "tracing": "langfuse",
    "langfuse_url": "https://cloud.langfuse.com/project/friis-example/traces",
}

OPS_LOG: Example = {
    "at": "2026-11-25T06:10:16.628000Z",
    "level": "WARNING",
    "logger": "friis.escalation",
    "message": "ticket opened: E6, assigned to Compliance Officer",
    "request_id": "0f3d2c1b9a8e4f7d8c6b5a4e3d2c1b0a",
}

OPS_SUMMARY_RESPONSES = returns(200, afterFourQuestions=named("After four questions", OPS_SUMMARY))
OPS_REQUESTS_RESPONSES = returns(200, oneQuestion=named("One policy question", [OPS_REQUEST]))
OPS_TRACE_RESPONSES = returns(200, policyQuestion=named("A policy question's steps", OPS_TRACE))
OPS_LOGS_RESPONSES = returns(200, oneWarning=named("A ticket was opened", [OPS_LOG]))

# ---- The Admin page (GET /api/v1/admin/configuration and /data) ----------------------------
# The configuration is shortened to three agents and a few of each list, so the example
# stays readable; the service returns all eight agents and every operation.

ADMIN_CONFIGURATION: Example = {
    "service": {
        "name": "friis",
        "version": "0.1.0",
        "environment": "local",
        "started_at": "2026-11-25T09:30:00Z",
        "auth_mode": "header",
        "llm": "Azure OpenAI",
        "model": "gpt-5-mini-2025-08-07",
        "embedding_model": "text-embedding-3-small",
        "database": "primary: Neon (ep-example, database neondb)",
        "search_index": "ready (astra-db)",
        "tracing": "langfuse",
        "trace_content": True,
        "external_tools": False,
    },
    "graph": {
        "answer_writer": "hybrid",
        "summary_critic": "model",
        "execution": "parallel",
        "classify_with_model": "always",
        "max_llm_calls": 8,
        "max_cost_usd": 0.05,
        "recursion_limit": 20,
        "reflection_retries": 1,
        "step_retries_on_error": 1,
        "timeout_s": {"single_route": 3.0, "multi_agent": 6.0, "hard_stop": 15.0, "summary": 10.0},
        "stages": [["A3", "A4"], ["A5", "A6"]],
        "routes": {
            "rag": ["A3"],
            "sql": ["A4", "A5"],
            "hybrid": ["A3", "A4", "A5"],
            "multi_agent": ["A3", "A4", "A5", "A6"],
            "escalation": [],
        },
    },
    "agents": [
        {
            "id": "a1_supervisor",
            "short": "A1",
            "name": "Supervisor",
            "steps": ["plan", "draft", "summarise"],
            "tools": [],
            "model_tier": "writer",
            "prompts": ["a1_answer_summary.v1", "a1_answer_writer.v3", "a1_upload_comparison.v1"],
            "max_steps": 4,
            "max_llm_calls": 2,
            "max_tool_calls": 0,
            "max_input_tokens": 6000,
            "max_output_tokens": 600,
            "timeout_s": 5.0,
        },
        {
            "id": "a2_intent_classifier",
            "short": "A2",
            "name": "Intent classifier",
            "steps": ["classify"],
            "tools": [],
            "model_tier": "router",
            "prompts": ["a2_intent_classifier.v5"],
            "max_steps": 1,
            "max_llm_calls": 1,
            "max_tool_calls": 0,
            "max_input_tokens": 1500,
            "max_output_tokens": 150,
            "timeout_s": 5.0,
        },
        {
            "id": "a5_risk_assessment",
            "short": "A5",
            "name": "Risk assessment",
            "steps": ["assess"],
            "tools": ["risk_tier", "limit_check", "approval_route"],
            "model_tier": "none",
            "prompts": [],
            "max_steps": 4,
            "max_llm_calls": 0,
            "max_tool_calls": 4,
            "max_input_tokens": 0,
            "max_output_tokens": 0,
            "timeout_s": 0.5,
        },
    ],
    # The one agent outside a question's run: it screens an uploaded document (ADR-019).
    "upload_agents": [
        {
            "id": "a9_document_screener",
            "short": "A9",
            "name": "Document screener",
            "steps": ["screen_upload"],
            "tools": ["withhold_orders", "redact_text", "corpus_relevance"],
            "model_tier": "router",
            "prompts": ["a9_document_screener.v1"],
            "max_steps": 4,
            "max_llm_calls": 1,
            "max_tool_calls": 3,
            "max_input_tokens": 1500,
            "max_output_tokens": 150,
            "timeout_s": 5.0,
        },
    ],
    "prompts": [
        {
            "id": "a1_answer_summary",
            "version": 1,
            "key": "a1_answer_summary.v1",
            "agent": "a1_supervisor",
            "technique": "Grounded summary of quoted evidence, each sentence with its sources",
            "model_tier": "writer",
            "max_output_tokens": 400,
            "variables": ["question", "user_role", "evidence", "sources", "critique"],
            "examples": 0,
            "strict_schema": True,
            "called": "For a released answer from the documents (answer_writer: hybrid)",
        },
        {
            "id": "a2_intent_classifier",
            "version": 5,
            "key": "a2_intent_classifier.v5",
            "agent": "a2_intent_classifier",
            "technique": "Few-shot planning by selection from closed lists",
            "model_tier": "router",
            "max_output_tokens": 120,
            "variables": ["question", "user_role", "rule_hints"],
            "examples": 9,
            "strict_schema": True,
            "called": "On every question an agent sees",
        },
        {
            "id": "a6_compliance_check",
            "version": 1,
            "key": "a6_compliance_check.v1",
            "agent": "a6_compliance_validator",
            "technique": "Zero-shot rubric over the conflict register",
            "model_tier": "router",
            "max_output_tokens": 300,
            "variables": ["question", "clauses", "conflicts"],
            "examples": 0,
            "strict_schema": False,
            "called": None,
        },
    ],
    "tools": [
        {
            "name": "hybrid_search",
            "summary": "Policy clauses and table rows with citations",
            "used_by": ["A3", "A6"],
        },
        {
            "name": "sql_query",
            "summary": "Allow-listed read-only SQL templates",
            "used_by": ["A4"],
        },
        {
            "name": "limit_check",
            "summary": "Every applicable limit, strictest first",
            "used_by": ["A5"],
        },
    ],
    "slos": [
        {
            "name": "Faithfulness",
            "group": "answer_quality",
            "op": ">=",
            "target": 0.8,
            "sprint": 5,
        },
        {
            "name": "Task success rate",
            "group": "answer_quality",
            "op": ">=",
            "target": 0.9,
            "sprint": 7,
        },
        {
            "name": "P95 latency",
            "group": "performance",
            "op": "<=",
            "target": {"single_route": 3.0, "multi_agent": 6.0},
            "sprint": 7,
        },
        {"name": "Escalation recall", "group": "safety", "op": "==", "target": 1.0, "sprint": 5},
    ],
    "roles": [
        {"role": "portfolio_manager", "reviewer": False},
        {"role": "risk_manager", "reviewer": True},
        {"role": "compliance_officer", "reviewer": True},
        {"role": "cio", "reviewer": True},
    ],
    "operations": [
        {
            "operation_id": "getHealth",
            "method": "GET",
            "path": "/health",
            "summary": "Liveness probe",
            "access": "anyone",
        },
        {
            "operation_id": "askQuestion",
            "method": "POST",
            "path": "/api/v1/queries",
            "summary": "Ask a portfolio-risk or policy question",
            "access": "every_role",
        },
        {
            "operation_id": "decideEscalation",
            "method": "POST",
            "path": "/api/v1/escalations/{ticket_id}/decision",
            "summary": "Record a reviewer's decision",
            "access": "reviewers",
        },
        {
            "operation_id": "getConfiguration",
            "method": "GET",
            "path": "/api/v1/admin/configuration",
            "summary": "How FRIIS is configured",
            "access": "reviewers",
        },
    ],
}
# Read from a database with finance-v2 and the corpus, after two questions that went to
# a person in one conversation.
ADMIN_DATA: Example = {
    "database": "primary: Neon (ep-example, database neondb)",
    "migrations": {"applied": 6, "on_disk": 6},
    "dataset": {"version": "finance-v2", "loaded_at": "2026-11-12T10:15:00Z"},
    "corpus": {
        "version": "corpus-eb98c77a7efc",
        "chunks": 374,
        "documents": [
            {"doc_id": "FRIIS-DOC-001", "chunks": 63, "sections": 8},
            {"doc_id": "FRIIS-DOC-002", "chunks": 52, "sections": 7},
            {"doc_id": "FRIIS-DOC-003", "chunks": 48, "sections": 6},
            {"doc_id": "FRIIS-DOC-004", "chunks": 59, "sections": 8},
            {"doc_id": "FRIIS-DOC-005", "chunks": 60, "sections": 8},
            {"doc_id": "FRIIS-DOC-006", "chunks": 46, "sections": 5},
            {"doc_id": "FRIIS-DOC-007", "chunks": 46, "sections": 6},
        ],
    },
    "tables": {
        "portfolios": 24,
        "assets": 26,
        "portfolio_holdings": 243,
        "asset_risk_logs": 162,
        "investment_decisions": 100,
        "market_indicators": 87,
        "portfolio_returns_monthly": 576,
    },
    "tickets": {"pending": 2},
    "audit_rows": 2,
    "conversations": {"threads": 1, "turns": 4},
    "users": 0,
}
ADMIN_CONFIGURATION_RESPONSES = returns(
    200,
    asDeployed=named(
        "Three of the eight agents, the document screener, and a few of each list",
        ADMIN_CONFIGURATION,
    ),
)
ADMIN_DATA_RESPONSES = returns(
    200, afterTwoTickets=named("finance-v2 and the corpus, two tickets waiting", ADMIN_DATA)
)
