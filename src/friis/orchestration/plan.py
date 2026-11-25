"""The supervisor's plan (A1): which specialists answer a question, and in what order.

GPT-5 Mini proposes the specialists once, in strict JSON, from the closed list below
(prompt a2_intent_classifier). Code then makes the plan. It completes the proposal, so
no specialist runs without the one it depends on. It joins it with what the routing
rules require (routing.py). And it lays the result out in stages: the specialists of
one stage do not read each other's results, so they run at the same time.

A complete set of specialists is one of four, and a route is the name of a set:

    rag          document_retrieval
    sql          portfolio_analytics, risk_assessment
    hybrid       document_retrieval, portfolio_analytics, risk_assessment
    multi_agent  all four

So "the stricter route wins" is the union of two plans, and a plan can be read off its
route. An override request (route escalation) has no specialist: it is refused.
"""

from collections.abc import Iterable

from pydantic import BaseModel

from friis.schemas import Route

# The specialists the supervisor can send out: its graph node, and the agent it is.
SPECIALISTS: dict[str, tuple[str, str]] = {
    "document_retrieval": ("retrieve", "A3"),
    "portfolio_analytics": ("query_data", "A4"),
    "risk_assessment": ("assess", "A5"),
    "compliance_validation": ("comply", "A6"),
}
AGENT_OF_NODE = dict(SPECIALISTS.values())  # "retrieve" -> "A3"
# Who does each step of the graph, in the order a run takes them, by the agent's ID in
# config/agents.yaml. The guard is code, not an agent. A1 plans, drafts and summarises;
# A8 verifies the draft and critiques the summary; A7 applies the triggers and opens the
# ticket. A trace names each step by its agent ("A2 classify"), and so does a report.
STEP_AGENT: dict[str, str] = {
    "classify": "a2_intent_classifier",
    "plan": "a1_supervisor",
    "retrieve": "a3_document_retrieval",
    "query_data": "a4_portfolio_analytics",
    "assess": "a5_risk_assessment",
    "comply": "a6_compliance_validator",
    "draft": "a1_supervisor",
    "verify": "a8_answer_verifier",
    "triggers": "a7_escalation_manager",
    "escalate": "a7_escalation_manager",
    "summarise": "a1_supervisor",
    "critique": "a8_answer_verifier",
}


def short_id(agent: str) -> str:
    """An agent as it is written everywhere a person reads it: "a2_intent_classifier" is A2."""
    return agent.split("_", 1)[0].upper()


# What a specialist cannot work without. A5 assesses A4's rows, and rows are never
# released unassessed. A6 checks A5's findings against the duties A3's search finds.
NEEDS: dict[str, frozenset[str]] = {
    "portfolio_analytics": frozenset({"risk_assessment"}),
    "risk_assessment": frozenset({"portfolio_analytics"}),
    "compliance_validation": frozenset(
        {"document_retrieval", "portfolio_analytics", "risk_assessment"}
    ),
}
ROUTE_PLAN: dict[Route, frozenset[str]] = {
    Route.RAG: frozenset({"document_retrieval"}),
    Route.SQL: frozenset({"portfolio_analytics", "risk_assessment"}),
    Route.HYBRID: frozenset({"document_retrieval", "portfolio_analytics", "risk_assessment"}),
    Route.MULTI_AGENT: frozenset(SPECIALISTS),
    Route.ESCALATION: frozenset(),
}
# Who starts at once, and who waits for them: A5 and A6 both read A4's rows.
STAGES: tuple[tuple[str, ...], ...] = (
    ("document_retrieval", "portfolio_analytics"),
    ("risk_assessment", "compliance_validation"),
)


def specialists_of(route: Route) -> list[str]:
    """A route's specialists, in the order the planner's prompt lists them."""
    return [s for s in SPECIALISTS if s in ROUTE_PLAN[route]]


def rule_hints(rules: Iterable[tuple[str, Route]]) -> str:
    """For the planner's prompt: each routing rule that matched (its name and route),
    with the specialists that rule requires."""
    hints = [f"{name} requires {', '.join(specialists_of(route))}" for name, route in rules]
    return "; ".join(hints) or "none"


def complete(proposed: Iterable[str]) -> frozenset[str]:
    """The proposal, with every specialist it depends on. Unknown names are ignored."""
    chosen = set(proposed) & set(SPECIALISTS)
    while True:
        needed = {need for name in chosen for need in NEEDS.get(name, ())} - chosen
        if not needed:
            return frozenset(chosen)
        chosen |= needed


def route_of(specialists: frozenset[str]) -> Route | None:
    """The route a complete set stands for; None when no specialist is named."""
    return next((r for r, plan in ROUTE_PLAN.items() if plan and plan == specialists), None)


class Plan(BaseModel):
    route: Route
    # Graph nodes, stage by stage. The nodes of one stage run at the same time.
    stages: list[list[str]]
    # What the model proposed; None when it was not asked or gave no usable reply.
    proposed: list[str] | None
    # What code added to the proposal (a dependency, or the rules' floor), and what it
    # proposed that does not run (the rules had settled the route without it).
    added: list[str]
    dropped: list[str]

    @property
    def agents(self) -> list[list[str]]:
        """The stages by agent: [["A3", "A4"], ["A5"]]."""
        return [[AGENT_OF_NODE[node] for node in stage] for stage in self.stages]


def make_plan(route: Route, proposed: Iterable[str] | None, parallel: bool = True) -> Plan:
    """The plan for the route the rules and the model's proposal decided (classify).

    `parallel=False` runs one specialist per stage, in the same order: the sequential
    pattern, kept so the two can be timed against each other.
    """
    chosen = ROUTE_PLAN[route]
    stages = [[SPECIALISTS[s][0] for s in stage if s in chosen] for stage in STAGES]
    stages = [stage for stage in stages if stage]
    if not parallel:
        stages = [[node] for stage in stages for node in stage]
    said = None if proposed is None else set(proposed) & set(SPECIALISTS)
    return Plan(
        route=route,
        stages=stages,
        proposed=None if said is None else [s for s in SPECIALISTS if s in said],
        added=[] if said is None else [s for s in SPECIALISTS if s in chosen and s not in said],
        dropped=[] if said is None else [s for s in SPECIALISTS if s in said and s not in chosen],
    )
