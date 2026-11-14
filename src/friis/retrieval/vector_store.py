"""Vector stores behind one interface (ADR-007): Astra DB, or the in-memory stand-in.

Astra DB holds the chunk vectors when ASTRA_DB_API_ENDPOINT and
ASTRA_DB_APPLICATION_TOKEN are set (collection `friis_chunks`, 1536 dimensions,
cosine). Otherwise the in-memory store does: the API builds it at startup from the
chunks in PostgreSQL, which takes well under a second for the 374 chunks with the
offline embedder. Both return (chunk_id, similarity) pairs, best first, ties broken
by chunk ID so results repeat exactly (SLO 20).

The in-memory store keeps one unit-length row per chunk in a NumPy matrix, so a
search is one matrix product (Task 29: about a millisecond, where a Python loop over
374 vectors of 1536 numbers took a quarter of a second).
"""

import importlib
import os
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

COLLECTION = "friis_chunks"


@dataclass(frozen=True)
class VectorRecord:
    chunk_id: str
    vector: list[float]
    doc_id: str
    section: str
    corpus_version: str


class VectorStore(Protocol):
    name: str

    def upsert(self, records: list[VectorRecord]) -> None: ...

    def search(self, vector: list[float], k: int) -> list[tuple[str, float]]: ...

    def vector(self, chunk_id: str) -> list[float] | None: ...

    def delete_corpus(self, corpus_version: str) -> int: ...


class InMemoryVectorStore:
    """Exact cosine search over every vector; fine for a corpus of a few hundred chunks."""

    name = "in-memory"

    def __init__(self) -> None:
        self._records: dict[str, VectorRecord] = {}
        # Built on the first search after a change: the chunk IDs and their unit rows.
        self._index: tuple[list[str], np.ndarray[Any, np.dtype[np.float64]]] | None = None

    def __len__(self) -> int:
        return len(self._records)

    def upsert(self, records: list[VectorRecord]) -> None:
        for record in records:
            self._records[record.chunk_id] = record
        self._index = None

    def _rows(self) -> tuple[list[str], np.ndarray[Any, np.dtype[np.float64]]]:
        if self._index is None:
            ids = sorted(self._records)
            rows = (
                np.zeros((0, 0))
                if not ids
                else np.array([self._records[c].vector for c in ids], dtype=np.float64)
            )
            self._index = (ids, _unit(rows))
        return self._index

    def search(self, vector: list[float], k: int) -> list[tuple[str, float]]:
        ids, rows = self._rows()
        if not ids:
            return []
        query = _unit(np.array([vector], dtype=np.float64))[0]
        scored = [(c, round(float(s), 10)) for c, s in zip(ids, rows @ query, strict=True)]
        return sorted(scored, key=lambda item: (-item[1], item[0]))[:k]

    def vector(self, chunk_id: str) -> list[float] | None:
        record = self._records.get(chunk_id)
        return record.vector if record else None

    def delete_corpus(self, corpus_version: str) -> int:
        doomed = [c for c, r in self._records.items() if r.corpus_version == corpus_version]
        for chunk_id in doomed:
            del self._records[chunk_id]
        self._index = None
        return len(doomed)


def _unit(rows: "np.ndarray[Any, np.dtype[np.float64]]") -> "np.ndarray[Any, np.dtype[np.float64]]":
    """Each row scaled to length 1; a zero row stays zero (similar to nothing)."""
    norms = np.linalg.norm(rows, axis=1, keepdims=True)
    unit: np.ndarray[Any, np.dtype[np.float64]] = np.divide(
        rows, norms, out=np.zeros_like(rows), where=norms > 0
    )
    return unit


class AstraVectorStore:  # pragma: no cover - needs an Astra token; external marker
    """Astra DB through its Data API (astrapy), one collection for the corpus."""

    name = "astra-db"

    def __init__(self, endpoint: str, token: str) -> None:
        astrapy: Any = importlib.import_module("astrapy")
        database = astrapy.DataAPIClient(token).get_database(endpoint)
        self._collection = database.get_collection(COLLECTION)

    def upsert(self, records: list[VectorRecord]) -> None:
        for r in records:
            self._collection.find_one_and_replace(
                {"_id": r.chunk_id},
                {
                    "_id": r.chunk_id,
                    "$vector": r.vector,
                    "doc_id": r.doc_id,
                    "section": r.section,
                    "corpus_version": r.corpus_version,
                },
                upsert=True,
            )

    def search(self, vector: list[float], k: int) -> list[tuple[str, float]]:
        hits = self._collection.find({}, sort={"$vector": vector}, limit=k, include_similarity=True)
        scored = [(h["_id"], round(float(h["$similarity"]), 10)) for h in hits]
        return sorted(scored, key=lambda item: (-item[1], item[0]))

    def vector(self, chunk_id: str) -> list[float] | None:
        hit = self._collection.find_one({"_id": chunk_id}, projection={"$vector": True})
        return hit["$vector"] if hit else None

    def delete_corpus(self, corpus_version: str) -> int:
        result = self._collection.delete_many({"corpus_version": corpus_version})
        return int(result.deleted_count)


def store_from_environment() -> VectorStore:
    """Astra DB when its keys are set, otherwise the in-memory stand-in."""
    endpoint = os.environ.get("ASTRA_DB_API_ENDPOINT")
    token = os.environ.get("ASTRA_DB_APPLICATION_TOKEN")
    if endpoint and token:  # pragma: no cover - needs a token
        return AstraVectorStore(endpoint, token)
    return InMemoryVectorStore()
