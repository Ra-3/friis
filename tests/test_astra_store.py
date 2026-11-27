"""The Astra DB vector store (ADR-007), against a stand-in for its Data API collection.

No test reaches Astra. The stand-in keeps documents in memory and answers the calls the
store makes, so the tests see what would be sent: which collection is created, how the
corpus is written, and how many requests a search costs.
"""

from typing import Any

import pytest

from friis.retrieval.embeddings import cosine
from friis.retrieval.vector_store import (
    COLLECTION,
    AstraVectorStore,
    VectorRecord,
    VectorStoreUnavailable,
)


class FakeCollection:
    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}
        self.calls: list[str] = []

    def delete_many(self, filter: dict[str, Any]) -> Any:
        self.calls.append("delete_many")
        ids = set(filter["_id"]["$in"]) if "_id" in filter else None
        doomed = [
            k
            for k, d in self.docs.items()
            if (ids is not None and k in ids)
            or (ids is None and d["corpus_version"] == filter.get("corpus_version"))
        ]
        for k in doomed:
            del self.docs[k]
        return type("Deleted", (), {"deleted_count": len(doomed)})()

    def insert_many(self, documents: list[dict[str, Any]], **_: Any) -> None:
        self.calls.append("insert_many")
        for d in documents:
            self.docs[d["_id"]] = d

    def find(
        self, filter: dict[str, Any], *, sort: Any = None, limit: int = 1000, **kw: Any
    ) -> Any:
        self.calls.append("find")
        if sort is None:  # a lookup by ID
            ids = set(filter["_id"]["$in"])
            return [{"_id": k, "$vector": d["$vector"]} for k, d in self.docs.items() if k in ids]
        query = sort["$vector"]
        hits = sorted(self.docs.values(), key=lambda d: -cosine(query, d["$vector"]))[:limit]
        return [
            {"_id": d["_id"], "$similarity": (1 + cosine(query, d["$vector"])) / 2}
            | ({"$vector": d["$vector"]} if (kw.get("projection") or {}).get("$vector") else {})
            for d in hits
        ]

    def find_one(self, filter: dict[str, Any], **_: Any) -> Any:
        self.calls.append("find_one")
        return self.docs.get(filter["_id"])


class FakeDatabase:
    def __init__(self, existing: bool) -> None:
        self.collection = FakeCollection()
        self.created: list[dict[str, Any]] = []
        self._existing = existing

    def list_collection_names(self) -> list[str]:
        return [COLLECTION] if self._existing else []

    def create_collection(self, name: str, *, definition: Any) -> FakeCollection:
        self.created.append({"name": name, "definition": definition})
        return self.collection

    def get_collection(self, name: str) -> FakeCollection:
        return self.collection


def records(n: int, version: str = "v1") -> list[VectorRecord]:
    return [
        VectorRecord(f"c{i:03d}", [1.0, float(i)], "FRIIS-DOC-001", "1", version) for i in range(n)
    ]


def test_the_collection_is_created_once_with_1536_dimensions_and_cosine():
    new = FakeDatabase(existing=False)
    AstraVectorStore(database=new)
    [made] = new.created
    assert made["name"] == COLLECTION
    definition = made["definition"]
    assert definition.vector.dimension == 1536 and str(definition.vector.metric) == "cosine"
    old = FakeDatabase(existing=True)
    AstraVectorStore(database=old)
    assert old.created == []  # an existing collection is used as it is


def test_the_corpus_is_written_in_batches_not_one_request_per_chunk():
    db = FakeDatabase(existing=True)
    store = AstraVectorStore(database=db)
    store.upsert(records(120))
    assert len(db.collection.docs) == 120
    assert db.collection.calls.count("insert_many") == 3  # 50 + 50 + 20
    store.upsert(records(5))  # writing a chunk again replaces it
    assert len(db.collection.docs) == 120


def test_a_search_is_one_request_every_time_and_no_vector_comes_back():
    """Nothing is cached (owner decision, Nov 24): the same search twice is two requests
    to Astra. Only IDs and similarities travel back; no vector does."""
    db = FakeDatabase(existing=True)
    store = AstraVectorStore(database=db)
    store.upsert(records(30))
    db.collection.calls.clear()
    hits = store.search([1.0, 3.0], 20)
    assert len(hits) == 20 and db.collection.calls == ["find"]
    assert hits == sorted(hits, key=lambda h: (-h[1], h[0]))  # ties broken by ID
    assert store.search([1.0, 3.0], 20) == hits and db.collection.calls == ["find", "find"]
    assert not hasattr(store, "_vectors")  # the store keeps no copy of anything


def test_similarity_is_cosine_whatever_scale_astra_reports():
    """Astra reports cosine similarity rescaled to 0-1; FRIIS ranks on plain cosine."""
    db = FakeDatabase(existing=True)
    store = AstraVectorStore(database=db)
    store.upsert([VectorRecord("a", [1.0, 0.0], "D", "1", "v1")])
    [(chunk_id, score)] = store.search([1.0, 0.0], 1)
    assert chunk_id == "a" and score == pytest.approx(1.0)


def test_a_corpus_version_can_be_removed():
    db = FakeDatabase(existing=True)
    store = AstraVectorStore(database=db)
    store.upsert(records(4, "old") + [VectorRecord("x", [0.0, 1.0], "D", "1", "new")])
    assert store.delete_corpus("old") == 4 and list(db.collection.docs) == ["x"]


class DataAPITimeoutException(Exception):
    """A stand-in for astrapy's own error: the store must not depend on its class."""


def test_a_write_astra_does_not_take_is_the_stores_own_error():
    """astrapy raises its own timeout and HTTP errors. A caller that writes the corpus
    (the ingest command, the Admin screen's run) is told in one way that the vectors
    were not written, as it is when Astra DB cannot be reached at all (F39, F92)."""
    db = FakeDatabase(existing=True)
    store = AstraVectorStore(database=db)

    def refuse(documents: list[dict[str, Any]], **_: Any) -> None:
        raise DataAPITimeoutException("the request timed out")

    db.collection.insert_many = refuse  # type: ignore[method-assign]
    with pytest.raises(VectorStoreUnavailable, match="DataAPITimeoutException"):
        store.upsert(records(3))
