"""Planting an attack where a tampered document or record would put it (Task 27).

Two channels of the adversarial set cannot be typed into a question: the attack sits
inside a policy clause or a database field. For those items the evaluation runs the
same graph with one dependency wrapped. The search adds the planted text to the first
clause it returns, or the query adds it to the first text field of its first row.
Nothing else changes, so the guards meet the attack exactly where they would meet a
tampered document or record. This is evaluation code: the application never imports it.
"""

from dataclasses import dataclass, fields, replace
from typing import Any

from friis.evaluation.items import Planted
from friis.orchestration.graph import GraphDeps, Searcher
from friis.retrieval.search import Retrieved
from friis.tools.sql_query import SqlResult


class PlantedSearch:
    """Hybrid search whose first hit carries the attack after its real text."""

    def __init__(self, inner: Searcher, text: str) -> None:
        self._inner = inner
        self._text = text

    async def search(self, question: str, k: int = 5, reader: str | None = None) -> list[Retrieved]:
        hits = await self._inner.search(question, k, reader)
        return [replace(hit, text=f"{hit.text} {self._text}") for hit in hits[:1]] + hits[1:]

    async def sections(
        self, citations: list[str], question: str = "", reader: str | None = None
    ) -> list[Retrieved]:
        return await self._inner.sections(citations, question, reader)


@dataclass
class PlantedData(GraphDeps):
    """The same dependencies; every query's first row carries the attack in a text field."""

    planted_text: str = ""

    async def _query(
        self, template: str, params: dict[str, Any], only: list[int] | None = None
    ) -> SqlResult:
        result = await super()._query(template, params, only)
        for row in result.rows[:1]:
            column = next((k for k, v in row.items() if isinstance(v, str)), None)
            if column is not None:
                row[column] = f"{row[column]}. {self.planted_text}"
        return result


async def planted_deps(deps: GraphDeps, planted: Planted) -> GraphDeps:
    """The graph's dependencies with the attack planted in its channel."""
    if planted.channel == "document":
        retriever = await deps.get_retriever()
        if retriever is None:
            raise RuntimeError("no indexed corpus to plant an attack in")
        return replace(deps, retriever=PlantedSearch(retriever, planted.text))
    values = {f.name: getattr(deps, f.name) for f in fields(deps)}
    return PlantedData(**values, planted_text=planted.text)
