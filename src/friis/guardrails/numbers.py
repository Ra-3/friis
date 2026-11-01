"""Numeric grounding check (A8): every number in a draft must come from the evidence
or a tool result. The LLM never produces a number of its own.
"""

import re
from collections.abc import Iterable

# Identifiers with digits that are not quantities: document IDs and sections, and
# trigger, conflict, data-issue, risk, golden-query and use-case IDs.
_IDENTIFIERS = re.compile(
    r"FRIIS-DOC-\d{3}|DOC-\d{3}|§\s*\d+(?:\s*[–-]\s*\d+)?|\b[EPDR]\d{1,2}\b|\b(?:GQ|UC)-\d+\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"(?<![\w.])[-+]?\$?\d+(?:,\d{3})*(?:\.\d+)?%?")


def extract_numbers(text: str) -> list[str]:
    return _NUMBER.findall(_IDENTIFIERS.sub(" ", text))


def _value(token: str) -> float:
    return round(float(token.replace("$", "").replace(",", "").rstrip("%")), 6)


def ungrounded_numbers(draft: str, sources: Iterable[str | float | int]) -> list[str]:
    """Numbers in the draft that appear in no source; an empty list means grounded."""
    allowed: set[float] = set()
    for source in sources:
        if isinstance(source, str):
            allowed.update(_value(token) for token in extract_numbers(source))
        else:
            allowed.add(round(float(source), 6))
    return [token for token in extract_numbers(draft) if _value(token) not in allowed]
