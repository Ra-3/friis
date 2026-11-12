"""Web search for regulatory and market news (ADR-008), A6's `web_search`.

Tavily when TAVILY_API_KEY is set, Serper when SERPER_API_KEY is set, otherwise
DuckDuckGo, which needs no key. Results are labelled external and unverified:
they give context and are never cited as policy. Queries are short and built by
FRIIS from the classified intent and entity names, so a user's own text and any
personal data stay inside FRIIS; the tool also caps the length and strips control
characters.
"""

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

MAX_QUERY = 200
LABEL = "external, unverified"


class WebSearchError(RuntimeError):
    """The search provider failed or returned nothing usable."""


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    label: str = LABEL


@dataclass(frozen=True)
class SearchResponse:
    provider: str
    query: str
    results: list[SearchResult]
    retrieved_at: datetime


Backend = Callable[[str, int], list[dict[str, Any]]]


def _clean(query: str) -> str:
    query = re.sub(r"[\x00-\x1f\x7f]+", " ", query).strip()
    if not query:
        raise WebSearchError("the query is empty")
    return query[:MAX_QUERY]


def _duckduckgo(query: str, k: int) -> list[dict[str, Any]]:  # pragma: no cover - network
    from ddgs import DDGS

    rows = DDGS().text(query, max_results=k)
    return [
        {"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")}
        for r in rows
    ]


def _tavily(key: str) -> Backend:  # pragma: no cover - needs a key
    def search(query: str, k: int) -> list[dict[str, Any]]:
        response = httpx.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {key}"},
            json={"query": query, "max_results": k},
            timeout=15,
        )
        response.raise_for_status()
        return [
            {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
            for r in response.json().get("results", [])
        ]

    return search


def _serper(key: str) -> Backend:  # pragma: no cover - needs a key
    def search(query: str, k: int) -> list[dict[str, Any]]:
        response = httpx.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": key},
            json={"q": query, "num": k},
            timeout=15,
        )
        response.raise_for_status()
        return [
            {"title": r.get("title", ""), "url": r.get("link", ""), "snippet": r.get("snippet", "")}
            for r in response.json().get("organic", [])
        ]

    return search


def provider_from_environment() -> tuple[str, Backend]:
    if key := os.environ.get("TAVILY_API_KEY"):  # pragma: no cover - needs a key
        return "tavily", _tavily(key)
    if key := os.environ.get("SERPER_API_KEY"):  # pragma: no cover - needs a key
        return "serper", _serper(key)
    return "duckduckgo", _duckduckgo


def web_search(
    query: str, k: int = 5, provider: tuple[str, Backend] | None = None
) -> SearchResponse:
    """Up to k results for a short query, each labelled external and unverified."""
    if not 1 <= k <= 10:
        raise WebSearchError("k must be between 1 and 10")
    query = _clean(query)
    name, backend = provider or provider_from_environment()
    try:
        rows = backend(query, k)
    except Exception as exc:  # a third party: any failure is reported, never raised raw
        raise WebSearchError(f"{name} search failed: {type(exc).__name__}") from None
    results = [
        SearchResult(str(r["title"]), str(r["url"]), str(r["snippet"]))
        for r in rows[:k]
        if r.get("url")
    ]
    return SearchResponse(name, query, results, datetime.now(UTC))
