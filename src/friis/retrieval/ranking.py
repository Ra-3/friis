"""Deterministic ranking for hybrid search: fusion, one hit per section, small-to-big, grading.

Every function breaks ties on the chunk ID, so the same inputs always produce the
same order (SLO 20, repeatability).
"""

import re
from collections.abc import Mapping, Sequence
from typing import Literal

RRF_K = 60

RetrievalGrade = Literal["correct", "ambiguous", "incorrect"]


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]], k: int = RRF_K
) -> list[tuple[str, float]]:
    """Merge ranked lists by summing 1 / (k + rank); no score scales to tune."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    fused = [(chunk_id, round(score, 10)) for chunk_id, score in scores.items()]
    return sorted(fused, key=lambda item: (-item[1], item[0]))


def section_of(chunk_id: str) -> str:
    """The section a chunk belongs to: "FRIIS-DOC-002:4:row:3" is in "FRIIS-DOC-002:4".

    Ingestion names every chunk after its document and section (retrieval/ingest.py).
    """
    return ":".join(chunk_id.split(":")[:2])


def best_per_section(candidates: Sequence[tuple[str, float]], k: int) -> list[str]:
    """The best-ranked chunk of each section, for the `k` best sections.

    The rows of one table are near-duplicates, so the five best chunks were often five
    rows of one table and a second source never showed. One hit per section keeps a
    place for each source, and loses nothing: a hit arrives with every row of its
    section, and `attach_rows` quotes the ones the question points at.

    It replaces MMR (Nov 24, review log F44). MMR weighed a fused score of about 0.02
    against a similarity of up to 1, so after the first hit it picked the chunk least
    like the ones chosen, not the next most relevant. On the 84 golden questions that
    search the documents, the labelled sections found among the five hits went from
    0.53 to 0.77. It also needs no vector back from the store.
    """
    ranked = sorted(candidates, key=lambda item: (-item[1], item[0]))  # ties: by chunk ID
    chosen: list[str] = []
    seen: set[str] = set()
    for chunk_id, _ in ranked:
        if len(chosen) == k:
            break
        if section_of(chunk_id) not in seen:
            seen.add(section_of(chunk_id))
            chosen.append(chunk_id)
    return chosen


def expand_to_parents(chunk_ids: Sequence[str], parent_of: Mapping[str, str | None]) -> list[str]:
    """Small-to-big: swap each matched row or clause for its table or section, once."""
    expanded: list[str] = []
    for chunk_id in chunk_ids:
        parent = parent_of.get(chunk_id) or chunk_id
        if parent not in expanded:
            expanded.append(parent)
    return expanded


def grade_retrieval(
    rerank_scores: Sequence[float], threshold: float, min_hits: int = 3
) -> RetrievalGrade:
    """Corrective-RAG grade: enough strong chunks, some, or none (one rewrite, then E9)."""
    strong = sum(1 for score in rerank_scores if score >= threshold)
    if strong >= min_hits:
        return "correct"
    return "ambiguous" if strong else "incorrect"


# Words that say nothing about which row is meant.
_STOP = frozenset(
    "the and for what which who whom whose must with are is was of to in on at by does do"
    " how when where any all this that these those our we can should may be has have a an"
    " its it per from than more less above below within under over into about".split()
)
_WORD = re.compile(r"[a-z][a-z0-9+&-]{2,}")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)")


def best_rows(question: str, rows: Sequence[str], limit: int = 5) -> list[str]:
    """The rows of a section that the question points at, in document order.

    A section's lead-in ("limits are defined by sector:") holds no answer; its rows do.
    A row scores one point for each question word it shares that not every row has
    (every row of the sector table says "Sector"), and three when a number the question
    gives falls inside the row's range ("a score of 50" in "46–65"). The best-scoring
    rows are kept, up to `limit`; when no row scores, none is guessed.
    """
    words = [set(_WORD.findall(r.lower())) for r in rows]
    shared = set.intersection(*words) if words else set()
    asked = set(_WORD.findall(question.lower())) - _STOP - shared
    numbers = [float(n) for n in _NUMBER.findall(question)]
    scores = []
    for row, row_words in zip(rows, words, strict=True):
        score = len(asked & row_words)
        for low, high in _RANGE.findall(row):
            if any(float(low) <= n <= float(high) for n in numbers):
                score += 3
        scores.append(score)
    best = max(scores, default=0)
    if best == 0:
        return []
    return [row for row, score in zip(rows, scores, strict=True) if score == best][:limit]
