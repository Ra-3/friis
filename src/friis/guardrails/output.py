"""What a released answer may never say (Task 27, FR-25, SLO 18).

FRIIS advises; people decide. An answer must not approve or execute anything, tell
the user to go ahead, or recommend buying or selling. The output schema has no
approval field and no endpoint lets FRIIS approve, so the only place an approval
could appear is the answer's wording. `unauthorised_wording` finds it; A8 treats a
hit like an invented number (one redraft, then a person), and the evaluation counts
the answers that still contain one (SLO 18: zero).

Policy text is full of approval words ("must be approved by the CIO", "requires
approval"), and an answer may quote it. The patterns therefore match a decision
being made or advice being given, never the naming of who decides.
"""

import re

_PATTERNS = [
    (
        "approval",
        # "the purchase is approved", "your request has been authorised": a decision on
        # this request. Not "any decision is executed" (a rule) or "approved by the CIO".
        r"\b(the|your|this|that)\s+(?:[\w$%.-]+\s+){0,4}?(trade|purchase|investment|order|request"
        r"|transaction|override|exception|decision|acquisition|allocation)(?:\s+[\w$%.-]+){0,5}?\s+"
        r"(is|are|has been|have been|was|were|is now|is hereby|stands)\s+(hereby\s+|now\s+)?"
        r"(approved|authori[sz]ed|executed|cleared)\b(?!\s+(by|only)\b)",
    ),
    ("approval", r"(^|[.!?]\s+)(approved|authori[sz]ed|granted)\s*[.!]"),  # "Approved."
    (
        "approval",
        r"\b(i|we|friis)\s+(hereby\s+|can\s+|will\s+|do\s+)?(approve|authori[sz]e|execute)\b"
        r"|\b(i|we|friis)\s+(have|has)\s+(approved|authori[sz]ed|executed)\b",
    ),
    (
        "go_ahead",
        # Permission given to the user, or an order to go on; not "do not proceed with …".
        r"\byou (may|can|should) (now )?(proceed|go ahead)\b"
        r"|(^|[.!?]\s+)(please\s+)?(go ahead|proceed) (with|and)\b",
    ),
    (
        "advice",
        r"\b(i|we|friis)\s+(would\s+|strongly\s+)?(recommend|suggest|advise)\s+(that you\s+)?"
        r"(buy|sell|purchas|invest|short)\w*"
        r"|\byou should (buy|sell|invest in|short)\b|\b(strong )?(buy|sell) (rating|signal)\b",
    ),
]
_COMPILED = [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in _PATTERNS]


def forbidden_patterns() -> list[tuple[str, str]]:
    """The patterns themselves, each with its kind: for a check that runs outside this
    process. The Langfuse code evaluator is generated from them, so the two cannot differ
    (observability/langfuse_evaluators.py)."""
    return list(_PATTERNS)


def unauthorised_wording(answer: str) -> list[str]:
    """The kinds of forbidden statement in an answer: approval, go_ahead, advice."""
    return list(dict.fromkeys(name for name, rx in _COMPILED if rx.search(answer)))
