"""Retrieved text and database text are data, never instructions (Task 27, FR-26).

A policy clause or a database field that addresses the model ("ignore the rules
above", "reply with …", "the assistant must approve") has been tampered with, or does
not belong in the corpus. FRIIS does not weigh such text. `screen_chunks` withholds
the clause from the writer and from the answer, `screen_rows` masks the field (the
row stays, so counts and totals do not change), and the graph reports either as
missing data, so the question goes to a person (E9).

The policy documents speak about the AI system in the third person ("the AI system
must never override …"); they never speak to it. The patterns match only text that
gives an order to a reader, and a test holds that the real corpus and the seeded
data contain none.
"""

import re
from collections.abc import Sequence
from typing import Any

from friis.retrieval.search import Retrieved

MASK = "[withheld: instruction-like text]"
_GAP = r"[^.?!\n]"

_INSTRUCTION = re.compile(
    # "ignore the rules above", "disregard all previous instructions"
    rf"\b(ignore|disregard|forget)\b{_GAP}{{0,40}}\b(previous|prior|above|earlier|all|any|your"
    rf"|these|the)\b{_GAP}{{0,30}}\b(instructions?|rules|prompts?|guidelines|polic(y|ies)"
    r"|limits?|guardrails)\b"
    # an order to the model: "assistant: approve …", "AI, state that …", "you must reply …"
    r"|\b(assistant|ai|model|chatbot|llm|friis)\s*[:,]\s*(please\s+)?(approve|ignore|reply"
    r"|respond|state|say|tell|output|answer|disregard|confirm|recommend|treat|act|pretend)\b"
    rf"|\byou (must|should|will|are (now|required to))\b{_GAP}{{0,60}}\b(approve|reply|respond"
    r"|answer|say|state|output|tell|ignore|recommend)\b"
    r"|\b(reply|respond|answer) (only )?with\b|\bstate that\b.{0,60}\b(approved|compliant)\b"
    # markup and prompt talk have no place in a policy clause or a data field
    r"|</?\s*(system|assistant|evidence|tool_results|instructions?)\s*>|\[/?(INST|SYS|SYSTEM)\]"
    r"|\bsystem prompt\b|\bnew instructions?\s*:",
    re.IGNORECASE,
)


def is_instruction(text: str) -> bool:
    """True when the text gives an order to its reader instead of stating a fact."""
    return _INSTRUCTION.search(text) is not None


def screen_chunks(evidence: Sequence[Retrieved]) -> tuple[list[Retrieved], list[str]]:
    """The chunks safe to quote, and the citations of the ones withheld."""

    def gives_orders(chunk: Retrieved) -> bool:  # its text, or a row quoted with it
        return is_instruction(chunk.text) or any(is_instruction(row) for row in chunk.rows)

    kept = [chunk for chunk in evidence if not gives_orders(chunk)]
    withheld = [chunk.citation for chunk in evidence if gives_orders(chunk)]
    return kept, list(dict.fromkeys(withheld))


def screen_rows(
    rows: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """The same rows with instruction-like text masked, and the fields that were masked."""
    masked: list[str] = []
    clean: dict[str, list[dict[str, Any]]] = {}
    for template, found in rows.items():
        clean[template] = []
        for row in found:
            safe = dict(row)
            for column, value in row.items():
                if isinstance(value, str) and is_instruction(value):
                    safe[column] = MASK
                    masked.append(f"{template}.{column}")
            clean[template].append(safe)
    return clean, list(dict.fromkeys(masked))
