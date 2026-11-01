"""Deterministic query understanding (A3, before hybrid search).

Glossary expansion adds the documents' own wording, portfolio names become ID
filters, and the intent picks which documents to search first. No LLM call, so the
same question always produces the same search.
"""

import re
from functools import lru_cache

import yaml
from pydantic import BaseModel

from friis.settings import get_settings


class Portfolio(BaseModel):
    id: int
    name: str
    aliases: list[str]


class Glossary(BaseModel):
    synonyms: dict[str, list[str]]
    portfolios: list[Portfolio]
    doc_hints: dict[str, list[str]]


class QueryPlan(BaseModel):
    question: str
    search_text: str  # question plus expansions, for dense and keyword search
    expansions: list[str]
    portfolio_ids: list[int]
    doc_filter: list[str]


@lru_cache
def load_glossary() -> Glossary:
    with get_settings().glossary_path.open(encoding="utf-8") as f:
        return Glossary.model_validate(yaml.safe_load(f))


def _mentions(text: str, term: str) -> bool:
    # Whole words only, singular or plural: "limit" and "limits", never "limitless".
    return re.search(rf"(?<![\w-]){re.escape(term.lower())}s?(?![\w-])", text) is not None


def understand_query(question: str, intent: str | None = None) -> QueryPlan:
    glossary = load_glossary()
    text = question.lower()
    expansions = sorted(
        {
            alternative
            for term, alternatives in glossary.synonyms.items()
            if _mentions(text, term)
            for alternative in alternatives
            if not _mentions(text, alternative)
        }
    )
    portfolio_ids = sorted(
        {p.id for p in glossary.portfolios if any(_mentions(text, n) for n in [p.name, *p.aliases])}
    )
    return QueryPlan(
        question=question,
        search_text=" ".join([question, *expansions]),
        expansions=expansions,
        portfolio_ids=portfolio_ids,
        doc_filter=sorted(glossary.doc_hints.get(intent or "", [])),
    )
