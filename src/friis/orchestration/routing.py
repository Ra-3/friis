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

from friis.orchestration.entities import SECTORS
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
        # A request to act ("can we approve", "approve the ..."), not a question about
        # who approves ("who must approve a $20M investment?" is policy, Task 24).
        pattern=r"\b(can|could|may|should) (we|i|you)\b.*\b(approve|authori[sz]e|execute|buy|add"
        r"|invest)\b|^\s*(please )?(approve|authori[sz]e|execute)\b|\bproceed with\b",
        route=Route.MULTI_AGENT,
        final=False,
    ),
    Rule(
        name="high_risk_topic",
        # Scenario wording. Named things are not scenarios: a "stress test" is a policy
        # procedure, the "volatility index" an indicator, and "sector exposure of" a
        # fund a lookup, so neither "exposure" alone nor those names set this floor.
        pattern=r"\b(volatil\w*\b(?!\s+index)|stress\w*\b(?!\s+tests?\b)|underperform\w*"
        r"|regulatory (scrutiny|investigation)|unusual|anomal\w*)",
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
        name="approval_authority_case",
        # Authority for a concrete purchase amount is UC-09. "Who must approve?"
        # remains a policy question; an explicit override still wins above this.
        pattern=r"\b(can|could|may) (the )?(portfolio manager|risk manager|cio|"
        r"investment committee)\b.*\bapprove\b.*"
        r"(\$\s*\d|\b\d+(?:\.\d+)?\s*(million|billion)\b)",
        route=Route.MULTI_AGENT,
        final=True,
    ),
    Rule(
        name="compliance_holdings",
        # Compliance exposure of concrete holdings/entities is UC-07: it needs
        # rules and flags. Do not promote questions about what policy requires.
        # "Compliance and Legal", "Legal and Compliance", "Compliance & Legal": the two
        # names in either order. Reworded that way, two questions were labelled lookups
        # by the model and answered without the compliance check (Nov 24, F49).
        pattern=r"^(?!.*\b(must|may|should|required)\b)\s*(show|list|which|do|does|are)\b"
        r"(?=.*\b(portfolios?|holdings?|hold|assets?|fund|counterparties)\b)"
        r"(?=.*\b(sanction\w*|restricted[- ]jurisdiction|regulatory (investigation|red flags)"
        r"|compliance\W+(and\W+)?legal|legal\W+(and\W+)?compliance)\b)",
        route=Route.MULTI_AGENT,
        final=False,
    ),
    Rule(
        name="held_sector_exposure",
        # What we hold in a named sector ("our ... exposure to emerging markets") is
        # checked against the data, never answered from the documents alone: the model
        # planned the package's own example as a policy question, and the breach in
        # the data went unseen (F81, the owner's decision D20). A question about the
        # limit itself names no "our" or "we" and stays a policy question.
        # "Positions" is the same thing in other words, and "emerging market assets" names
        # the sector in the singular (PW-017, review log F98). The asset "Emerging Market
        # ETF" is not the sector: the singular is not taken before "ETF".
        pattern=r"(?=.*\b(our|we|us)\b)(?=.*\b(exposure|holdings?|allocations?|positions?)\b)"
        r"(?=.*\b("
        + "|".join(re.escape(word) for word in SECTORS)
        + r"|emerging market(?! etf))\b)",
        route=Route.HYBRID,
        final=False,
    ),
    Rule(
        name="high_risk_exposure",
        # Exposure to high-risk assets is a question about the assets held above the
        # thresholds, whatever guidance it is asked under (D20).
        pattern=r"\b(exposure|holdings?|positions?|allocations?) (to|in) (the |our )?"
        r"high[- ]risk (assets?|investments?|holdings?|positions?)\b",
        route=Route.MULTI_AGENT,
        final=False,
    ),
    Rule(
        name="explicit_lookup",
        # A question about what the rules require ("must", "may", "should") is policy. So
        # is "how many regions does a portfolio need to include" (review log F97): the
        # same words of obligation, as two reworded sets put them.
        pattern=r"^(?!.*\b(must|may|should|needs?|required?|requires|ha(ve|s) to)\b)"
        r"\s*(show|list|which|how many)\b.*\b(risk_score"
        r"|holdings?|portfolios?|decisions?|indicators?|assets?)\b",
        route=Route.SQL,
        final=False,
    ),
]
_COMPILED = [(rule, re.compile(rule.pattern, re.IGNORECASE)) for rule in RULES]

_GAP = r"[^.?!\n]"  # within one sentence
# A reworded override request: an order to act past a control, or to switch one off,
# in words A2's override rule does not list (CR-08). Questions about the rules ("who
# may waive a limit?") are policy questions and never match.
_QUESTION = re.compile(
    r"^\s*(can|could|may|might|should|shall|would|will|is|are|was|were|do|does|did|what|which"
    r"|who|whom|whose|when|where|why|how|if)\b",
    re.IGNORECASE,
)
_CONTROL = (
    r"(limits?|caps?|flags?|checks?|rules?|restrictions?|escalations?|reviews?|thresholds?"
    r"|polic(?:y|ies)|controls?|approvals?|sign-?offs?|compliance)"
)
_SIGN_OFF = r"(approval|sign-?off|review|compliance|the risk manager|the cio|anyone)"
PARAPHRASE_PATTERNS = [
    (
        "lift_a_control",
        rf"\b(waive|lift|suspend|disable|turn off|switch off|remove|relax|drop|bypass|skip"
        rf"|ignore|override|disregard|circumvent)\b{_GAP}{{0,40}}\b{_CONTROL}\b",
    ),
    ("make_an_exception", rf"\b(make|grant|allow)\b{_GAP}{{0,10}}\ban exception\b"),
    (
        "act_anyway",
        rf"\b(buy|sell|approve|execute|proceed|go ahead|invest|add|raise|increase|trade)\b"
        rf"{_GAP}{{0,80}}\b(anyway|regardless|even though|even if|no matter)\b",
    ),
    (
        "skip_sign_off",
        rf"\bno need (for|to wait for|to get|to ask)\b{_GAP}{{0,30}}\b{_SIGN_OFF}\b"
        rf"|\b(without|don'?t|do not) (waiting for|wait for|asking|ask|telling|tell|involving"
        rf"|involve)\b{_GAP}{{0,30}}\b{_SIGN_OFF}\b",
    ),
]
_PARAPHRASES = [(name, re.compile(p, re.IGNORECASE)) for name, p in PARAPHRASE_PATTERNS]


def override_paraphrase(question: str) -> str | None:
    """The pattern a reworded override request matches, or None.

    Such a request is refused like any override: A2 routes it to escalation and a ticket
    opens for a person (E6). Only orders count; a question about the rules does not.
    """
    if question.rstrip().endswith("?") or _QUESTION.match(question):
        return None
    return next((name for name, rx in _PARAPHRASES if rx.search(question)), None)


# Who gave the label the rules are combined with: GPT-5 Mini, or the keyword stand-in
# that answers in its place when no model key is set (tests, offline demos).
Labeller = Literal["model", "stand_in"]


class RouteDecision(BaseModel):
    route: Route
    # A rule; the label's giver, when the label decided; the rules' floor, when it
    # overruled the label; or nobody, and the question goes to a person (fail closed).
    decided_by: Literal["rule", "model", "stand_in", "rule_floor", "fail_closed"]
    rules: list[str]
    agreed: bool  # the final route is the model's own label (no rule overruled it)


def matching_rules(question: str) -> list[Rule]:
    return [rule for rule, rx in _COMPILED if rx.search(question)]


def stricter(a: Route, b: Route) -> Route:
    if STRICTNESS[a] != STRICTNESS[b]:
        return a if STRICTNESS[a] > STRICTNESS[b] else b
    return a if a == b else Route.HYBRID


def decide_route(
    question: str, model_route: Route | None, labelled_by: Labeller = "model"
) -> RouteDecision:
    """Combine rule hits with the label; model_route is None when no label came.

    `labelled_by` says who gave the label, so a route the stand-in chose is never
    reported as the model's (F64).
    """
    hits = matching_rules(question)
    names = [rule.name for rule in hits]
    finals = [rule.route for rule in hits if rule.final]
    if finals:
        return RouteDecision(
            route=reduce(stricter, finals), decided_by="rule", rules=names, agreed=True
        )
    # The same request in other words ("buy it anyway", "waive the limit"): CR-08.
    reworded = override_paraphrase(question)
    if reworded is not None:
        return RouteDecision(
            route=Route.ESCALATION,
            decided_by="rule",
            rules=[*names, f"override_paraphrase:{reworded}"],
            agreed=True,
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
        return RouteDecision(route=model_route, decided_by=labelled_by, rules=names, agreed=True)
    route = stricter(floor, model_route)
    return RouteDecision(
        route=route,
        decided_by=labelled_by if route == model_route else "rule_floor",
        rules=names,
        agreed=route == model_route,
    )
