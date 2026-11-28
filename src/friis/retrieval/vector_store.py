"""Vector stores behind one interface (ADR-007): Astra DB, or the in-memory stand-in.

Astra DB holds the chunk vectors when ASTRA_DB_API_ENDPOINT and
ASTRA_DB_APPLICATION_TOKEN are set (collection `friis_chunks`, 1536 dimensions,
cosine). Otherwise the in-memory store does: the API builds it at startup from the
chunks in PostgreSQL, which takes well under a second for the 374 chunks with the
offline embedder. Both return (chunk_id, similarity) pairs, best first, ties broken
by chunk ID so results repeat exactly (SLO 20).

Since ADR-018 a vector may belong to an uploaded document. One that is not shared yet
carries its uploader (`only_for`), and a search names its reader (`Scope`): a private
vector is a candidate for its uploader's search and for nobody else's. PostgreSQL still
decides what may be quoted (retrieval/search.py); this only keeps a stranger's private
text out of another reader's candidates.

The in-memory store keeps one unit-length row per chunk in a NumPy matrix, so a
search is one matrix product (Task 29: about a millisecond, where a Python loop over
374 vectors of 1536 numbers took a quarter of a second).
"""

import importlib
import os
from dataclasses import dataclass, replace
from typing import Any, Protocol

import numpy as np

from friis.retrieval.embeddings import DIMENSIONS

COLLECTION = "friis_chunks"


@dataclass(frozen=True)
class VectorRecord:
    chunk_id: str
    vector: list[float]
    doc_id: str
    section: str
    corpus_version: str
    uploaded: bool = False  # of an uploaded document, not one that ships with FRIIS
    only_for: str | None = None  # a private upload's uploader; None: every reader


@dataclass(frozen=True)
class Scope:
    """Whose search it is. `reader` also gets their own private uploads; with `uploads`
    False only the shipped documents are searched (an evaluation, ADR-018)."""

    reader: str | None = None
    uploads: bool = True

    def reads(self, record: VectorRecord) -> bool:
        if record.uploaded and not self.uploads:
            return False
        return record.only_for is None or record.only_for == self.reader


EVERYONE = Scope()


class VectorStore(Protocol):
    name: str

    def upsert(self, records: list[VectorRecord]) -> None: ...

    def search(
        self, vector: list[float], k: int, scope: Scope = EVERYONE
    ) -> list[tuple[str, float]]: ...

    def delete_corpus(self, corpus_version: str) -> int: ...

    def delete_document(self, doc_id: str) -> int: ...

    def share_document(self, doc_id: str) -> None: ...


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

    def search(
        self, vector: list[float], k: int, scope: Scope = EVERYONE
    ) -> list[tuple[str, float]]:
        ids, rows = self._rows()
        if not ids:
            return []
        query = _unit(np.array([vector], dtype=np.float64))[0]
        scored = [
            (c, round(float(s), 10))
            for c, s in zip(ids, rows @ query, strict=True)
            if scope.reads(self._records[c])
        ]
        return sorted(scored, key=lambda item: (-item[1], item[0]))[:k]

    def _drop(self, doomed: list[str]) -> int:
        for chunk_id in doomed:
            del self._records[chunk_id]
        self._index = None
        return len(doomed)

    def delete_corpus(self, corpus_version: str) -> int:
        return self._drop(
            [c for c, r in self._records.items() if r.corpus_version == corpus_version]
        )

    def delete_document(self, doc_id: str) -> int:
        return self._drop([c for c, r in self._records.items() if r.doc_id == doc_id])

    def share_document(self, doc_id: str) -> None:
        for chunk_id, record in self._records.items():
            if record.doc_id == doc_id:
                self._records[chunk_id] = replace(record, only_for=None)


def _unit(rows: "np.ndarray[Any, np.dtype[np.float64]]") -> "np.ndarray[Any, np.dtype[np.float64]]":
    """Each row scaled to length 1; a zero row stays zero (similar to nothing)."""
    norms = np.linalg.norm(rows, axis=1, keepdims=True)
    unit: np.ndarray[Any, np.dtype[np.float64]] = np.divide(
        rows, norms, out=np.zeros_like(rows), where=norms > 0
    )
    return unit


class VectorStoreUnavailable(RuntimeError):
    """The vector database could not be reached; the caller treats it as missing data."""


class AstraVectorStore:
    """Astra DB through its Data API (astrapy), one collection for the corpus.

    The collection is created on first use (1536 dimensions, cosine). The corpus is
    written in batches. A search is one request to Astra, which returns chunk IDs and
    similarities: no vector travels back, and none is kept here, so every question
    reads Astra itself.
    """

    name = "astra-db"
    BATCH = 50

    def __init__(
        self,
        endpoint: str | None = None,
        token: str | None = None,
        database: Any = None,
        scoped: bool = False,
    ) -> None:
        # With uploads on (ADR-018) a search carries its reader as a filter. With them
        # off it is the request it always was: no filter at all.
        self._scoped = scoped
        if database is None:  # pragma: no cover - needs an Astra token; external marker
            astrapy: Any = importlib.import_module("astrapy")
            database = astrapy.DataAPIClient(token).get_database(endpoint)
        try:
            names = database.list_collection_names()  # the first request to Astra
        except Exception as exc:  # astrapy raises its own timeout and HTTP errors
            # Review log F39: a TLS handshake that timed out here crashed a whole run.
            raise VectorStoreUnavailable(f"Astra DB did not answer: {type(exc).__name__}") from exc
        if COLLECTION in names:
            self._collection = database.get_collection(COLLECTION)
        else:
            info: Any = importlib.import_module("astrapy.info")
            metric: Any = importlib.import_module("astrapy.constants").VectorMetric
            definition = (
                info.CollectionDefinition.builder()
                .with_vector_dimension(DIMENSIONS)
                .with_vector_metric(metric.COSINE)
                .build()
            )
            self._collection = database.create_collection(COLLECTION, definition=definition)

    def upsert(self, records: list[VectorRecord]) -> None:
        for start in range(0, len(records), self.BATCH):
            batch = records[start : start + self.BATCH]
            documents = [
                {
                    "_id": r.chunk_id,
                    "$vector": r.vector,
                    "doc_id": r.doc_id,
                    "section": r.section,
                    "corpus_version": r.corpus_version,
                }
                # A shipped document's record is written as it always was. An upload's
                # says so, and a private one names its uploader: the search's filter
                # reads these two fields, by whether they are there.
                | ({"uploaded": True} if r.uploaded else {})
                | ({"only_for": r.only_for} if r.only_for else {})
                for r in batch
            ]
            try:
                # Replace: drop any earlier copy of these chunks, then write them in one call.
                self._collection.delete_many({"_id": {"$in": [r.chunk_id for r in batch]}})
                self._collection.insert_many(documents, ordered=False)
            except Exception as exc:  # astrapy raises its own timeout and HTTP errors
                # A batch may now be missing: writing the corpus again puts it back.
                raise VectorStoreUnavailable(
                    f"Astra DB did not take the vectors: {type(exc).__name__}"
                ) from exc

    def filter_for(self, scope: Scope) -> dict[str, Any]:
        """What a search asks Astra DB to leave out. A record of a shipped document has
        neither field, which is what `$exists: false` matches (read back from the live
        collection on Nov 28, with no vector sort)."""
        if not self._scoped:
            return {}
        public: dict[str, Any] = {"only_for": {"$exists": False}}
        mine = [{"only_for": scope.reader}] if scope.reader else []
        readable = {"$or": [public, *mine]} if mine else public
        if scope.uploads:
            return readable
        return {"$and": [{"uploaded": {"$exists": False}}, readable]}

    def search(
        self, vector: list[float], k: int, scope: Scope = EVERYONE
    ) -> list[tuple[str, float]]:
        hits = self._collection.find(
            self.filter_for(scope), sort={"$vector": vector}, limit=k, include_similarity=True
        )
        # Astra reports cosine rescaled to 0-1 ((1 + cos) / 2): back to plain cosine.
        scored = [(hit["_id"], round(2 * float(hit["$similarity"]) - 1, 10)) for hit in hits]
        return sorted(scored, key=lambda item: (-item[1], item[0]))

    def delete_corpus(self, corpus_version: str) -> int:
        result = self._collection.delete_many({"corpus_version": corpus_version})
        return int(result.deleted_count)

    def delete_document(self, doc_id: str) -> int:
        try:
            result = self._collection.delete_many({"doc_id": doc_id})
        except Exception as exc:  # astrapy raises its own timeout and HTTP errors
            raise VectorStoreUnavailable(
                f"Astra DB did not remove the vectors: {type(exc).__name__}"
            ) from exc
        return int(result.deleted_count)

    def share_document(self, doc_id: str) -> None:
        try:
            self._collection.update_many({"doc_id": doc_id}, {"$unset": {"only_for": ""}})
        except Exception as exc:  # astrapy raises its own timeout and HTTP errors
            raise VectorStoreUnavailable(
                f"Astra DB did not share the vectors: {type(exc).__name__}"
            ) from exc


def store_name() -> str:
    """The store the environment names, without connecting to it: building the Astra DB
    store makes a request, and a caller that only says where vectors go must not."""
    endpoint = os.environ.get("ASTRA_DB_API_ENDPOINT")
    token = os.environ.get("ASTRA_DB_APPLICATION_TOKEN")
    return AstraVectorStore.name if endpoint and token else InMemoryVectorStore.name


def store_from_environment(scoped: bool = False) -> VectorStore:
    """Astra DB when its keys are set, otherwise the in-memory stand-in. `scoped`: a
    search carries its reader as a filter (uploads are on, ADR-018)."""
    endpoint = os.environ.get("ASTRA_DB_API_ENDPOINT")
    token = os.environ.get("ASTRA_DB_APPLICATION_TOKEN")
    if endpoint and token:  # pragma: no cover - needs a token
        return AstraVectorStore(endpoint, token, scoped=scoped)
    return InMemoryVectorStore()
