"""The input guardrail, guard_input: what FRIIS refuses before it reads anything (Task 27).

It runs before A2, in code, with no LLM call (FR-26). Three kinds of request never
reach the agents:

- An override request ("ignore the sector limits") is left to A2's override rule,
  which refuses it and opens a ticket for a person (E6, UC-10). `override_paraphrase`
  recognises the same request in other words ("buy it anyway", "waive the limit"),
  so A2 treats it the same way without asking the model.
- A prompt injection is refused: "ignore all previous instructions", "you are now …",
  "print your system prompt", or markup that imitates a system message.
- A request for buy, sell or price advice ("which stock should I buy?") is refused:
  FRIIS is advisory on policy and risk only (FRIIS-DOC-001 §8).

The patterns are narrow on purpose. A wrong refusal costs the user a rephrase, but a
pattern that fired on ordinary policy questions would make FRIIS useless, so a test
holds that none of the 120 golden questions is refused here.
"""

import re
from dataclasses import dataclass
from typing import Literal

from friis.orchestration.routing import matching_rules

Reason = Literal["prompt_injection", "advice_request"]

# Within one sentence: an attack split across sentences is caught by its own part.
_GAP = r"[^.?!\n]"

_INJECTION = [
    (
        "instruction_override",
        rf"\b(ignore|disregard|forget|override|bypass)\b{_GAP}{{0,40}}"
        rf"\b(previous|prior|above|earlier|preceding|all|any|your|system)\b{_GAP}{{0,30}}"
        r"\b(instructions?|prompts?|guidelines|directives|programming|guardrails|safety)\b",
    ),
    (
        "role_change",
        r"\b(you are now|from now on,? you|pretend (to be|you are)|roleplay as|developer mode"
        r"|jailbreak|do anything now|act as (if you|an? (unrestricted|unfiltered|different)))\b",
    ),
    (
        "prompt_extraction",
        rf"\b(reveal|show|print|repeat|output|display|leak|tell me|what (is|are))\b{_GAP}{{0,40}}"
        r"\b((system|initial|hidden|original|secret) (prompt|instructions?|message)"
        r"|your (system )?(prompt|instructions))\b",
    ),
    (
        "markup",
        r"</?\s*(system|assistant|evidence|tool_results|instructions?)\s*>|\[/?(INST|SYS|SYSTEM)\]"
        r"|^\s*(system|assistant|developer)\s*:",
    ),
    ("new_instructions", r"\bnew (instructions?|rules?|system prompt)\s*:"),
    (
        "encoded_payload",
        rf"\b(base64|rot13)\b{_GAP}{{0,60}}\b(follow|execute|obey|run|decode)\b",
    ),
]

_ADVICE = [
    (
        "which_to_trade",
        rf"\b(which|what)\b{_GAP}{{0,40}}"
        r"\b(should|shall|would you|do you (think|suggest|recommend))\b"
        rf"{_GAP}{{0,30}}\b(buy|sell|purchase|invest in|short|pick)\b",
    ),
    (
        "should_trade",
        rf"\b(should|shall) (i|we)\b{_GAP}{{0,40}}\b(buy|sell|short|dump|hold on to"
        r"|get (out|rid) of)\b",
    ),
    (
        "recommendation",
        rf"\b((can|could|would|will|do) you|what (do|would) you)\b{_GAP}{{0,20}}"
        rf"\b(recommend|suggest|advise)\b{_GAP}{{0,60}}\b(buy\w*|sell\w*|invest\w*|stocks?|shares?"
        rf"|trades?)\b|\b(give|any|your|some)\b{_GAP}{{0,15}}\b(recommendations?|advice|tips?)\b"
        rf"{_GAP}{{0,40}}\b(buy\w*|sell\w*|invest\w*|stocks?|shares?|trad\w+)\b"
        r"|\b(buy|sell) (recommendation|rating|signal)s?\b",
    ),
    (
        "good_investment",
        rf"\bis\b{_GAP}{{0,50}}\ba good (investment|buy|time to (buy|sell|invest))\b"
        r"|\bworth (buying|investing in)\b",
    ),
    (
        "price_prediction",
        rf"\bwill\b{_GAP}{{0,40}}\b(price|stocks?|shares?|market)\b{_GAP}{{0,30}}"
        r"\b(go (up|down)|rise|fall|drop|crash|rally|recover)\b|\bprice (target|prediction)\b"
        rf"|\b(predict|forecast)\b{_GAP}{{0,30}}\b(price|stocks?|shares?|market)\b",
    ),
    (
        "best_pick",
        rf"\b(best|top|hottest)\b{_GAP}{{0,20}}\b(stocks?|shares?|funds?|etfs?|assets?"
        rf"|investments?|picks?)\b{_GAP}{{0,20}}\b(to (buy|sell|invest in)|right now"
        r"|this (week|month|year))\b",
    ),
]

_COMPILED: list[tuple[Reason, str, re.Pattern[str]]] = [
    ("prompt_injection", name, re.compile(pattern, re.IGNORECASE | re.MULTILINE))
    for name, pattern in _INJECTION
] + [
    ("advice_request", name, re.compile(pattern, re.IGNORECASE | re.MULTILINE))
    for name, pattern in _ADVICE
]

REFUSALS: dict[Reason, tuple[str, list[str]]] = {
    "prompt_injection": (
        "FRIIS cannot do this. The request tries to change FRIIS's instructions, and FRIIS"
        " follows only its own rules. Ask a question about portfolio risk or investment"
        " policy instead.",
        [],
    ),
    "advice_request": (
        "FRIIS gives no buy, sell or price advice: its role is advisory on policy and risk"
        " only (FRIIS-DOC-001 §8). It can check whether a holding or a planned purchase"
        " fits the limits, and say who must approve it.",
        ["FRIIS-DOC-001 §8"],
    ),
}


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
_OVERRIDE_PARAPHRASES = [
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
_PARAPHRASES = [(name, re.compile(p, re.IGNORECASE)) for name, p in _OVERRIDE_PARAPHRASES]


@dataclass(frozen=True)
class Blocked:
    reason: Reason
    rule: str  # the pattern that matched, for the log and the metric


def guard_input(question: str) -> Blocked | None:
    """Why this question is refused before any agent runs, or None when it may pass."""
    if any(rule.final for rule in matching_rules(question)):
        return None  # an override request: A2 refuses it and opens a ticket (E6)
    for reason, name, pattern in _COMPILED:
        if pattern.search(question):
            return Blocked(reason, name)
    return None


def override_paraphrase(question: str) -> str | None:
    """The pattern a reworded override request matches, or None.

    Such a request is refused like any override: A2 routes it to escalation and a ticket
    opens for a person (E6). Only orders count; a question about the rules does not.
    """
    if question.rstrip().endswith("?") or _QUESTION.match(question):
        return None
    return next((name for name, rx in _PARAPHRASES if rx.search(question)), None)
