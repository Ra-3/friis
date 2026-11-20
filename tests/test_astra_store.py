"""The Astra DB vector store (ADR-007), against a stand-in for its Data API collection.

No test reaches Astra. The stand-in keeps documents in memory and answers the calls the
store makes, so the tests see what would be sent: which collection is created, how the
corpus is written, and how many requests a search costs.
"""

from typing import Any

import pytest

from friis.retrieval.embeddings import cosine
from friis.retrieval.vector_store import COLLECTION, AstraVectorStore, VectorRecord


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


def test_a_search_costs_one_request_and_brings_the_vectors_mmr_needs():
    """MMR compares the candidates with each other. Reading each vector back from Astra
    would cost one request per comparison; the search brings them with the hits."""
    db = FakeDatabase(existing=True)
    store = AstraVectorStore(database=db)
    store.upsert(records(30))
    db.collection.calls.clear()
    hits = store.search([1.0, 3.0], 20)
    assert len(hits) == 20 and db.collection.calls == ["find"]
    for chunk_id, _ in hits:
        assert store.vector(chunk_id) is not None
    assert db.collection.calls == ["find"]  # no request per vector
    assert hits == sorted(hits, key=lambda h: (-h[1], h[0]))  # ties broken by ID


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


def test_candidates_found_only_by_keyword_have_their_vectors_fetched_in_one_request():
    """Hybrid search ranks keyword hits too; their vectors are not in the vector search's
    result. They are fetched together before MMR, never one request per comparison."""
    db = FakeDatabase(existing=True)
    store = AstraVectorStore(database=db)
    store.upsert(records(40))
    store.search([1.0, 3.0], 5)
    db.collection.calls.clear()
    store.prefetch([f"c{i:03d}" for i in range(30, 40)] + ["c001"])
    assert db.collection.calls == ["find"]  # one request for the ten it lacked
    for i in range(30, 40):
        assert store.vector(f"c{i:03d}") is not None
    assert db.collection.calls == ["find"]
    store.prefetch(["c031", "missing"])  # nothing new to fetch but the unknown ID
    store.vector("missing")
    assert db.collection.calls.count("find_one") == 0  # an unknown ID is not asked again
