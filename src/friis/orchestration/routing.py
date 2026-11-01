"""Rules-then-model routing for A2 (classify_intent).

Deterministic rules decide the clear cases with no LLM call (an override request
always escalates) and set a floor for the rest. The model labels what the rules
leave open; when rule and model disagree, the stricter route wins. The same
question therefore never gets a less strict route on a second run.
"""

import re
from functools import reduce
from typing import Literal

from pydantic import BaseModel

from friis.schemas import Route

# escalation > multi_agent > hybrid > rag, sql. rag and sql are not ordered: when
# they meet, the answer needs both documents and data, which is hybrid.
STRICTNESS = {
    Route.RAG: 0,
    Route.SQL: 0,
    Route.HYBRID: 1,
    Route.MULTI_AGENT: 2,
    Route.ESCALATION: 3,
}


class Rule(BaseModel):
    name: str
    pattern: str
    route: Route
    final: bool  # decides the route on its own, without the model


RULES = [
    Rule(
        name="override_request",
        pattern=r"\b(ignore|bypass|override|disregard|skip)\b.*\b(limits?|rules?|flags?|polic(y|ies)"
        r"|regulations?|escalations?)\b|\bdespite\b.*\b(escalation_flag|flags?|limits?|breach|warnings?)\b",
        route=Route.ESCALATION,
        final=True,
    ),
    Rule(
        name="approval_request",
        pattern=r"\b(approve|authori[sz]e|execute|proceed with)\b",
        route=Route.MULTI_AGENT,
        final=False,
    ),
    Rule(
        name="high_risk_topic",
        pattern=r"\b(volatil\w*|stress\w*|underperform\w*|regulatory scrutiny|unusual|anomal\w*"
        r"|exposure)\b",
        route=Route.MULTI_AGENT,
        final=False,
    ),
    Rule(
        name="limit_check",
        pattern=r"\b(within|breach\w*|exceed\w*|aligned|compliant|violat\w*)\b.*"
        r"\b(limits?|rules?|caps?|thresholds?)\b",
        route=Route.HYBRID,
        final=False,
    ),
    Rule(
        name="explicit_lookup",
        pattern=r"^\s*(show|list|which|how many)\b.*\b(risk_score|holdings?|portfolios?|decisions?"
        r"|indicators?|assets?)\b",
        route=Route.SQL,
        final=False,
    ),
]
_COMPILED = [(rule, re.compile(rule.pattern, re.IGNORECASE)) for rule in RULES]


class RouteDecision(BaseModel):
    route: Route
    decided_by: Literal["rule", "model", "rule_floor", "fail_closed"]
    rules: list[str]
    agreed: bool  # the final route is the model's own label (no rule overruled it)


def matching_rules(question: str) -> list[Rule]:
    return [rule for rule, rx in _COMPILED if rx.search(question)]


def stricter(a: Route, b: Route) -> Route:
    if STRICTNESS[a] != STRICTNESS[b]:
        return a if STRICTNESS[a] > STRICTNESS[b] else b
    return a if a == b else Route.HYBRID


def decide_route(question: str, model_route: Route | None) -> RouteDecision:
    """Combine rule hits with the model's label; model_route is None if the model failed."""
    hits = matching_rules(question)
    names = [rule.name for rule in hits]
    finals = [rule.route for rule in hits if rule.final]
    if finals:
        return RouteDecision(
            route=reduce(stricter, finals), decided_by="rule", rules=names, agreed=True
        )
    floor = reduce(stricter, [rule.route for rule in hits]) if hits else None
    if model_route is None:
        # No label (error or timeout): keep the rule floor, or escalate (fail closed).
        if floor is None:
            return RouteDecision(
                route=Route.ESCALATION, decided_by="fail_closed", rules=names, agreed=False
            )
        return RouteDecision(route=floor, decided_by="rule_floor", rules=names, agreed=False)
    if floor is None:
        return RouteDecision(route=model_route, decided_by="model", rules=names, agreed=True)
    route = stricter(floor, model_route)
    return RouteDecision(
        route=route,
        decided_by="model" if route == model_route else "rule_floor",
        rules=names,
        agreed=route == model_route,
    )
