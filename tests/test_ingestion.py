"""Ingestion started from the Admin screen (startIngestion): a preview, and the run.

A preview runs the reading stages for real and writes nothing. A run replaces the stored
chunks in one transaction with an audit row. Only reviewers may call either, and the
corpus is the seven PDFs shipped with the service.
"""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from friis.api.app import create_app
from friis.db.migrate import migrate
from friis.retrieval import ingestion
from friis.retrieval.ingest import parse_corpus
from friis.retrieval.ingestion import SIGNS, describe, ingest, read_corpus
from friis.retrieval.vector_store import VectorRecord, VectorStoreUnavailable, store_name
from friis.settings import Settings

V1 = "/api/v1"
REVIEWER = {"X-FRIIS-Role": "compliance_officer"}
ANALYST = {"X-FRIIS-Role": "portfolio_manager"}


@pytest.fixture
def api() -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None))) as client:
        yield client


def start(api: TestClient, mode: str, headers: dict[str, str] = REVIEWER) -> Any:
    return api.post(f"{V1}/ingestions", json={"mode": mode}, headers=headers)


def test_a_preview_runs_the_reading_stages_and_says_what_each_did(api):
    version, chunks = parse_corpus()
    reply = start(api, "preview")
    assert reply.status_code == 200, reply.text
    report = reply.json()
    assert (report["mode"], report["corpus_version"], report["chunks"]) == (
        "preview",
        version,
        len(chunks),
    )
    # The seven documents, each with what was cut from it.
    assert [d["doc_id"] for d in report["documents"]] == [f"FRIIS-DOC-00{n}" for n in range(1, 8)]
    assert sum(d["chunks"] for d in report["documents"]) == len(chunks)
    assert all(d["pages"] > 0 and d["file"].endswith(".pdf") for d in report["documents"])
    for document in report["documents"]:
        assert document["chunks"] == (
            document["sections"] + document["clauses"] + document["table_rows"]
        )
    # Six stages in the pipeline's order; a preview does the four that read.
    assert [s["key"] for s in report["stages"]] == [
        "read",
        "tables",
        "chunk",
        "signs",
        "store",
        "embed",
    ]
    assert [s["done"] for s in report["stages"]] == [True, True, True, True, False, False]
    said = {s["key"]: s["says"] for s in report["stages"]}
    assert f"{len(chunks)} chunks" in said["chunk"] and "A run would" in said["store"]
    assert "hashing-stand-in" in said["embed"]  # no model key: the stand-in is named
    # A clause and a table row, as an answer would quote them.
    clause, row = report["samples"]
    assert (clause["kind"], row["kind"]) == ("clause", "table_row")
    assert all(s["text"] and s["page"] > 0 for s in report["samples"])
    # A clause that reads as a sentence (a diagram's labels are a clause too), and a
    # table row with a sign in it: what the fourth stage read.
    assert clause["text"].endswith(".") and any(sign in row["text"] for sign in SIGNS)


def test_only_a_reviewer_may_start_it_and_the_default_is_a_preview(api):
    assert start(api, "preview", ANALYST).status_code == 403
    assert start(api, "run", ANALYST).status_code == 403
    assert api.post(f"{V1}/ingestions", headers=REVIEWER).json()["mode"] == "preview"
    assert start(api, "upload").status_code == 422  # two modes, and no other


def test_a_run_without_a_database_stores_nothing_and_says_so(api):
    reply = start(api, "run")
    assert reply.status_code == 409
    assert "runs without a database" in reply.json()["detail"]


def test_a_run_replaces_the_chunks_and_leaves_an_audit_row(scratch_database: str):
    migrate(scratch_database)
    settings = Settings(_env_file=None, ticket_store="postgres", database_url=scratch_database)
    version, chunks = parse_corpus()
    with TestClient(create_app(settings)) as api:
        before = start(api, "preview").json()
        assert before["stored_version"] is None and before["changes"] is True
        ran = api.post(
            f"{V1}/ingestions",
            json={"mode": "run"},
            headers=REVIEWER | {"X-Request-ID": "ingest-1"},
        )
        assert ran.status_code == 200, ran.text
        report = ran.json()
        assert [s["done"] for s in report["stages"]] == [True] * 6
        said = {s["key"]: s["says"] for s in report["stages"]}
        assert f"{len(chunks)} chunks written" in said["store"]
        assert "Search index: ready (in-memory)" in said["embed"]
        # What is stored is now this corpus, and a second preview says nothing would change.
        after = start(api, "preview").json()
        assert (after["stored_version"], after["changes"]) == (version, False)
        assert api.get("/ready").json()["checks"]["search_index"] == "ready (in-memory)"
    with psycopg.connect(scratch_database) as conn:
        stored = conn.execute(
            "SELECT count(*), min(corpus_version) FROM document_chunks"
        ).fetchone()
        audit = conn.execute(
            "SELECT event, request_id, actor_role, detail FROM audit_log"
            " WHERE event = 'corpus_ingested'"
        ).fetchall()
    assert stored == (len(chunks), version)
    assert audit == [
        (
            "corpus_ingested",
            "ingest-1",
            "compliance_officer",
            {"corpus_version": version, "chunks": len(chunks), "replaced": 0},
        )
    ]


def test_the_report_counts_signs_by_the_font_that_draws_them():
    """The signs a report counts are the ones a font of signs draws: no bullet, no hyphen."""
    corpus = read_corpus()
    assert {"≤", "≥", "→"} <= set(SIGNS) and not {"-", "■"} & set(SIGNS)
    report = describe(corpus, "preview", ("corpus-old", 10), ("db", "in-memory", "stand-in"), 1.0)
    assert report.changes is True  # another version is stored
    signs = next(s for s in report.stages if s.key == "signs")
    counted = sum(any(sign in c.text for sign in SIGNS) for c in corpus.chunks)
    assert f"{counted} chunks carry a sign" in signs.says and 0 < counted < len(corpus.chunks)
    assert "replace the 10 chunks in db" in next(s for s in report.stages if s.key == "store").says


class Astra:
    """A stand-in for the Astra DB store: it keeps what a run writes to it."""

    name = "astra-db"

    def __init__(self) -> None:
        self.written: list[VectorRecord] = []

    def upsert(self, records: list[VectorRecord]) -> None:
        self.written += records


def unreachable() -> Any:
    raise VectorStoreUnavailable("Astra DB did not answer: TimeoutError")


@pytest.fixture
def astra_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """The environment names Astra DB, as the owner's does. Nothing here may reach it."""
    monkeypatch.setenv("ASTRA_DB_API_ENDPOINT", "https://astra.invalid")
    monkeypatch.setenv("ASTRA_DB_APPLICATION_TOKEN", "AstraCS:test")


def test_the_store_is_named_from_the_environment_without_connecting(monkeypatch, astra_named):
    assert store_name() == "astra-db"
    monkeypatch.delenv("ASTRA_DB_APPLICATION_TOKEN")
    assert store_name() == "in-memory"


@pytest.mark.anyio
async def test_a_preview_names_the_vector_store_and_never_connects_to_it(monkeypatch, astra_named):
    """A preview writes nothing, so it has nothing to ask Astra DB: a database that is
    asleep or unreachable must not fail it."""
    monkeypatch.setattr(ingestion, "store_from_environment", unreachable)
    report = await ingest(
        "preview", database=None, pool=None, index=None, request_id="p-1", role="cio"
    )
    assert "into astra-db" in next(s for s in report.stages if s.key == "embed").says


@pytest.mark.anyio
async def test_a_run_writes_a_vector_for_each_chunk_to_the_named_store(
    monkeypatch, astra_named, scratch_database: str
):
    migrate(scratch_database)
    store = Astra()
    monkeypatch.setattr(ingestion, "store_from_environment", lambda: store)
    version, chunks = parse_corpus()
    async with AsyncConnectionPool(scratch_database, open=False) as pool:
        report = await ingest(
            "run",
            database=SimpleNamespace(url=scratch_database, summary="scratch"),
            pool=pool,
            index=None,
            request_id="run-1",
            role="cio",
        )
    embed = next(s for s in report.stages if s.key == "embed")
    assert embed.done and f"{len(chunks)} vectors written to astra-db" in embed.says
    # One vector for each chunk, under the chunk's own ID and this corpus version.
    assert [r.chunk_id for r in store.written] == [c.chunk_id for c in chunks]
    assert {r.corpus_version for r in store.written} == {version}


@pytest.mark.anyio
async def test_a_run_whose_vector_store_does_not_answer_keeps_the_text_and_says_so(
    monkeypatch, astra_named, scratch_database: str
):
    migrate(scratch_database)
    monkeypatch.setattr(ingestion, "store_from_environment", unreachable)
    async with AsyncConnectionPool(scratch_database, open=False) as pool:
        report = await ingest(
            "run",
            database=SimpleNamespace(url=scratch_database, summary="scratch"),
            pool=pool,
            index=None,
            request_id="run-2",
            role="cio",
        )
    done = {s.key: s.done for s in report.stages}
    assert done["store"] is True and done["embed"] is False
    said = next(s for s in report.stages if s.key == "embed").says
    assert "The vectors were not written (VectorStoreUnavailable)" in said
    assert "run it again" in said
