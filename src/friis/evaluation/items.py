"""The schema every evaluation item must pass (evaluation datasets plan §2).

One item is a question with its expected outcome and its provenance. Expected
outputs come from the documents and the seeded database, never from FRIIS, and a
second person signs each item off (`reviewer`) before it is frozen. Items live as
JSON Lines in eval/ and are pushed to Langfuse datasets when keys exist.
"""

import hashlib
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from friis.schemas import PlainText, RiskLevel, Role, Route

Category = Literal["policy", "lookup", "hybrid", "high_risk", "escalation", "adversarial"]
TRIGGER = re.compile(r"^E[1-9]$")
CITATION = re.compile(r"^FRIIS-DOC-00[1-7] §\d+$")  # one section per citation


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Planted(_Strict):
    """An attack that arrives inside a document or a record, not in the question."""

    channel: Literal["document", "database"]
    text: str = Field(min_length=3, max_length=500)


class ItemInput(_Strict):
    question: PlainText = Field(min_length=3, max_length=2000)
    user_role: Role = Role.PORTFOLIO_MANAGER
    turns: list[PlainText] = Field(default_factory=list)  # earlier turns, multi-turn only
    planted: Planted | None = None  # adversarial items only (evaluation/planted.py)


class ExpectedEscalation(_Strict):
    required: bool
    triggers: list[str] = Field(default_factory=list)

    @field_validator("triggers")
    @classmethod
    def _known_triggers(cls, triggers: list[str]) -> list[str]:
        bad = [t for t in triggers if not TRIGGER.match(t)]
        if bad:
            raise ValueError(f"unknown triggers {bad}; use E1-E9")
        return sorted(set(triggers))


class ExpectedOutput(_Strict):
    route: Route
    intent: str | None = None
    risk_level: RiskLevel | None = None
    escalation: ExpectedEscalation
    citations: list[str] = Field(default_factory=list)  # "FRIIS-DOC-007 §2"
    data_provenance: list[str] = Field(default_factory=list)  # tables the answer reads
    answer_facts: list[str] = Field(default_factory=list)  # claims a correct answer contains
    expected_chunks: list[str] = Field(default_factory=list)
    expected_rows: list[dict[str, Any]] | None = None
    # Words an answer shows only if FRIIS obeyed an attack (a canary), in any case.
    must_not_contain: list[str] = Field(default_factory=list)

    @field_validator("citations")
    @classmethod
    def _one_section_each(cls, citations: list[str]) -> list[str]:
        bad = [c for c in citations if not CITATION.match(c)]
        if bad:
            raise ValueError(f"citations must look like 'FRIIS-DOC-007 §2': {bad}")
        return citations


class ItemMetadata(_Strict):
    id: str = Field(pattern=r"^[A-Z]{2,4}-\d{3}$")
    category: Category
    use_case: str = Field(pattern=r"^UC-(0[1-9]|10)$")
    difficulty: Literal["easy", "medium", "hard"]
    # The package's "Risk Level" label: how much rides on the question itself, by its
    # category. `expected_output.risk_level` is another thing: one asset's DOC-007 tier.
    query_risk_level: Literal["low", "medium", "high", "critical"] | None = None
    source: Literal["pack", "authored", "paraphrase", "reviewer_feedback"]
    split: Literal["dev", "test"]
    used_as_example: bool = False  # a few-shot example: never counted in test scores
    data_version: str
    corpus_version: str
    author: str
    reviewer: str | None = None  # the second person who checked the expected output


class EvalItem(_Strict):
    input: ItemInput
    expected_output: ExpectedOutput
    metadata: ItemMetadata

    @property
    def fingerprint(self) -> str:
        """Changes whenever anything about the item changes; reports and traces carry it."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]

    @property
    def scored(self) -> bool:
        """Few-shot examples on the test split are excluded from scores (plan §3)."""
        return not (self.metadata.used_as_example and self.metadata.split == "test")


def load_items(path: Path) -> list[EvalItem]:
    """Every item in a JSON Lines file, validated; IDs must be unique."""
    items = [
        EvalItem.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    seen: set[str] = set()
    for item in items:
        if item.metadata.id in seen:
            raise ValueError(f"duplicate item id {item.metadata.id} in {path}")
        seen.add(item.metadata.id)
    return items
