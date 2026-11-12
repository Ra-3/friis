"""Vector stores behind one interface (ADR-007): Astra DB, or the in-memory stand-in.

Astra DB holds the chunk vectors when ASTRA_DB_API_ENDPOINT and
ASTRA_DB_APPLICATION_TOKEN are set (collection `friis_chunks`, 1536 dimensions,
cosine). Otherwise the in-memory store does: the API builds it at startup from the
chunks in PostgreSQL, which takes well under a second for the 374 chunks with the
offline embedder. Both return (chunk_id, similarity) pairs, best first, ties broken
by chunk ID so results repeat exactly (SLO 20).
"""

import importlib
import os
from dataclasses import dataclass
from typing import Any, Protocol

from friis.retrieval.embeddings import cosine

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

    def __len__(self) -> int:
        return len(self._records)

    def upsert(self, records: list[VectorRecord]) -> None:
        for record in records:
            self._records[record.chunk_id] = record

    def search(self, vector: list[float], k: int) -> list[tuple[str, float]]:
        scored = [(r.chunk_id, round(cosine(vector, r.vector), 10)) for r in self._records.values()]
        return sorted(scored, key=lambda item: (-item[1], item[0]))[:k]

    def vector(self, chunk_id: str) -> list[float] | None:
        record = self._records.get(chunk_id)
        return record.vector if record else None

    def delete_corpus(self, corpus_version: str) -> int:
        doomed = [c for c, r in self._records.items() if r.corpus_version == corpus_version]
        for chunk_id in doomed:
            del self._records[chunk_id]
        return len(doomed)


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
