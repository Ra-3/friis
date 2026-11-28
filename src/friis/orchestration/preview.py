"""The plan, shown before anything runs (POST /api/v1/queries/plan).

A person who asks may want to see how FRIIS read the question before it is answered:
which specialists the supervisor will send out and which it leaves, what each will do,
which calls go to the model, and what the question does not say. This module turns the
state of a run that stopped after A1's plan into that preview. Everything in it is read
from what the run itself would use: the plan, the entities, A4's query plan and A3's
search text. Nothing here calls the model or the database.

The asker may confirm the plan, or add a specialist to it (`QueryRequest.also`). A plan
only grows: no specialist is removed, so a question never skips a check that the rules
or the model's own plan give it.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from friis.orchestration import analytics
from friis.orchestration.plan import NEEDS, SPECIALISTS, Plan
from friis.retrieval.query import understand_query
from friis.schemas import FollowUp, PlannedSpecialist, PlanPreview, Route

# The use cases whose rows belong to a portfolio: with none named they read them all.
PER_PORTFOLIO = ("UC-03", "UC-04", "UC-05", "UC-06", "UC-07")
MOST_OPTIONS = 8  # a follow-up offers a few choices, never the whole table
MODEL = "GPT-5 Mini"  # who A2 asks for the specialists, unless no model key is set
IN_WORDS = {
    Route.RAG: "a question the policy documents answer",
    Route.SQL: "a lookup in the portfolio data",
    Route.HYBRID: "a check of the data against the policy documents",
    Route.MULTI_AGENT: "a full risk review",
}


def named(entities: Any) -> dict[str, Any]:
    """What the question names, without what it leaves unsaid."""
    found = {}
    for key, value in vars(entities).items():
        if value in (None, [], ""):
            continue
        found[key] = value.isoformat() if isinstance(value, date) else value
    return found


def _shown(params: Mapping[str, Any]) -> str:
    """A query's parameters as a reader says them: "portfolio_id 3", "every portfolio"."""
    said = [
        f"every {key.removesuffix('_id').removesuffix('_name')}"
        if value is None
        else f"{key} {value}"
        for key, value in params.items()
    ]
    return ", ".join(said) or "no parameter"


def _will(
    specialist: str, state: Mapping[str, Any], calls: Sequence[analytics.TemplateCall]
) -> list[str]:
    """What a specialist will do for this question, in the order it does it."""
    if specialist == "document_retrieval":
        query = understand_query(state["question"], state.get("intent"))
        return [
            # "the policy documents": the seven that ship with FRIIS, and what has been
            # uploaded and shared since (ADR-018).
            f'Search the policy documents for "{query.search_text}"',
            *([f"Look first in {', '.join(query.doc_filter)}"] if query.doc_filter else []),
            "Quote the best clause of each section, with its page",
        ]
    if specialist == "portfolio_analytics":
        reads = [f"Read rows with the query {c.template} ({_shown(c.params)})" for c in calls]
        if not reads:
            reads = [
                "No rule names a query for this: GPT-5 Mini chooses one of the allow-listed queries"
                if state.get("case") == "UC-02"
                else "Nothing to read: the question names nothing to look up"
            ]
        own = ["Only the portfolios you manage"] if state.get("limit") is not None else []
        return [*reads, *own]
    if specialist == "risk_assessment":
        return ["Compute tiers, limits and approval levels from those rows, in code"]
    return ["Check the findings against the regulatory duties the documents set"]


def _why(
    specialist: str, runs: bool, plan: Plan, asked: Sequence[str], rules: bool, planner: str
) -> tuple[str | None, str]:
    """Who put a specialist into the plan (`by`), and the sentence that says so."""
    named_by = "stand_in" if planner != MODEL else "model"
    if not runs:
        return None, (
            f"{planner} named it, and the rules settle this route without it"
            if specialist in plan.dropped
            else "Left out: this question does not need it"
        )
    if specialist in asked:
        return "asker", "You added it"
    if plan.proposed is not None and specialist in plan.proposed:
        return named_by, f"{planner} named it for this question"
    wanted = {*(plan.proposed or ()), *asked}
    needed_by = [
        SPECIALISTS[other][1]
        for other, needs in NEEDS.items()
        if specialist in needs and other in wanted
    ]
    if needed_by:
        return "needed", f"{' and '.join(needed_by)} cannot work without it"
    return "rule", "A routing rule requires it" if rules else "The route needs it"


def _model_calls(
    state: Mapping[str, Any], running: set[str], lookups: int, planner: str
) -> list[str]:
    """The calls a run of this question makes to the model, in order. Everything else is
    code."""
    asked_model = state.get("model_route") is not None or state.get("proposed") is not None
    calls = [
        f"A2 asked {planner} for the specialists: once for this preview, and again when it runs"
        if asked_model
        else "A2 asked no model: a rule decided this question"
    ]
    if "document_retrieval" in running:
        calls.append("A3 rewrites the search once, only if the first search is weak")
    if "portfolio_analytics" in running and not lookups and state.get("case") == "UC-02":
        calls.append("A4 asks the model to choose a query")
    if running == {"document_retrieval"}:
        calls.append("If the answer is released, A1 writes a short summary and A8 checks it")
    return calls


def _follow_ups(
    state: Mapping[str, Any],
    running: set[str],
    portfolios: Mapping[int, str],
    asset_names: Sequence[str],
) -> list[FollowUp]:
    """What the question leaves unsaid, where saying it changes what is read."""
    entities, case = state["entities"], state.get("case")
    asks: list[FollowUp] = []
    if "portfolio_analytics" not in running:
        return asks
    if case in PER_PORTFOLIO and not entities.portfolio_ids and portfolios:
        asks.append(
            FollowUp(
                ask="Which portfolio? As asked, every portfolio is read.",
                options=list(portfolios.values())[:MOST_OPTIONS],
                phrase="For the {option}.",
                needed=False,
            )
        )
    if case in ("UC-08", "UC-09") and not entities.assets and asset_names:
        asks.append(
            FollowUp(
                ask=(
                    "Which asset? Without one there is nothing to assess, and the question"
                    " goes to a person."
                    if case == "UC-09"
                    else "Which asset? As asked, every asset's recent scores are read."
                ),
                options=list(asset_names)[:MOST_OPTIONS],
                phrase="About {option}.",
                needed=case == "UC-09",
            )
        )
    return asks


def build_preview(
    state: Mapping[str, Any],
    asset_names: Sequence[str],
    portfolios: Mapping[int, str],
    planner: str = MODEL,
) -> PlanPreview:
    """The preview of a run that stopped after the plan. `planner` is who A2 asked for
    the specialists: the model, or the offline stand-in when no model key is set."""
    plan: Plan = state["plan"]
    decision, route, case = state["decision"], state["route"], state.get("case")
    asked = state.get("asked") or []
    stage_of = {node: n for n, stage in enumerate(plan.stages, 1) for node in stage}
    running = {name for name, (node, _) in SPECIALISTS.items() if node in stage_of}
    calls = analytics.plan(case or "", state["question"], state["entities"])
    specialists = []
    for name, (node, short) in SPECIALISTS.items():
        by, why = _why(name, name in running, plan, asked, bool(decision.rules), planner)
        specialists.append(
            PlannedSpecialist(
                agent=short,
                specialist=name,
                runs=name in running,
                stage=stage_of.get(node),
                by=by,
                why=why,
                will=_will(name, state, calls) if name in running else [],
            )
        )
    if route == Route.ESCALATION:
        refused = decision.decided_by != "fail_closed"
        says = (
            "This asks FRIIS to act or to set a rule aside. It is refused and passed to a"
            " person; no specialist runs."
            if refused
            else "FRIIS could not tell what this asks. It goes to a person; no specialist runs."
        )
    else:
        out = [s.agent for s in specialists if s.runs]
        says = (
            f"FRIIS read this as {IN_WORDS[route]}. {len(out)} of {len(specialists)}"
            f" specialists work on it: {', '.join(out)}."
        )
    return PlanPreview(
        question=state["question"],
        outcome="person" if route == Route.ESCALATION else "answer",
        says=says,
        route=route,
        intent=state.get("intent"),
        use_case=case,
        decided_by="rule" if decision.decided_by == "rule_floor" else decision.decided_by,
        rules=list(decision.rules),
        names=named(state["entities"]),
        specialists=specialists,
        model_calls=_model_calls(state, running, len(calls), planner),
        follow_ups=_follow_ups(state, running, portfolios, asset_names),
    )
