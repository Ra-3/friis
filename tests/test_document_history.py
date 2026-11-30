"""When a document was last ingested, and what was added to the corpus or removed (ADR-020).

The corpus database (conftest.py), the in-memory vector store and the offline embedder:
the same code the service runs. Each test starts with no upload and no removed document.
The history is read from what is stored (the uploads, what is left of the removed ones,
and the shipped documents' own time), so it cannot say something the corpus does not.
"""

import shutil
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sample_pdfs import POLICY, pdf

from friis.admin_view import data_overview
from friis.db.migrate import MIGRATIONS_DIR, migrate
from friis.retrieval import uploads
from friis.retrieval.embeddings import HashingEmbedder
from friis.retrieval.ingest import parse_corpus
from friis.retrieval.search import HybridRetriever, build_index, write_chunks
from friis.retrieval.uploads import (
    changes_for,
    documents_for,
    remove_upload,
    share_upload,
    store_upload,
)
from friis.retrieval.vector_store import InMemoryVectorStore, VectorRecord, VectorStoreUnavailable

pytestmark = pytest.mark.anyio

VISITOR = "google-oauth2|000000000000000000001"
OTHER = "google-oauth2|000000000000000000002"
MANAGER = "auth0|a-portfolio-manager"
REVIEWER = "auth0|a-risk-manager"
NAME = "Vendor Risk Policy.pdf"


@pytest.fixture
async def pool(no_uploads: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        no_uploads, open=False, min_size=1, max_size=4, kwargs={"autocommit": True}
    ) as opened:
        yield opened


@pytest.fixture
async def retriever(pool: AsyncConnectionPool) -> HybridRetriever:
    store, embedder = InMemoryVectorStore(), HashingEmbedder()
    await build_index(pool, store, embedder)
    return HybridRetriever(pool, store, embedder)


def keep(pool: AsyncConnectionPool, retriever: HybridRetriever, **changes: Any) -> dict[str, Any]:
    """The arguments of an upload by a full role, which is shared at once."""
    return {
        "by": MANAGER,
        "role": "portfolio_manager",
        "private": False,
        "pool": pool,
        "retriever": retriever,
        "request_id": "req-test",
        "each": 3,
        "in_all": 50,
    } | changes


def visitors(pool: AsyncConnectionPool, retriever: HybridRetriever) -> dict[str, Any]:
    return keep(pool, retriever, by=VISITOR, role="cio (protected view)", private=True)


def acts(pool: AsyncConnectionPool, retriever: HybridRetriever) -> dict[str, Any]:
    return {
        "by": REVIEWER,
        "role": "risk_manager",
        "pool": pool,
        "retriever": retriever,
        "request_id": "req-act",
    }


async def history(
    pool: AsyncConnectionPool, reader: str | None = None, everything: bool = False
) -> list[dict[str, Any]]:
    """The changes to uploads a reader may read, without the shipped documents' own line."""
    found = await changes_for(pool, reader, everything)
    return [change for change in found if change["change"] != "ingested"]


def told(changes: list[dict[str, Any]]) -> list[tuple[str, str, str | None]]:
    return [(c["change"], c["name"], c["role"]) for c in changes]


# ---- When a document was last ingested ---------------------------------------------------------


async def test_every_document_says_when_it_was_last_ingested(pool, retriever):
    stored = await store_upload(POLICY, NAME, **keep(pool, retriever))
    listed = {d["doc_id"]: d for d in await documents_for(pool, MANAGER, False)}
    # An upload is ingested when it is uploaded: the same statement writes both.
    assert listed["FRIIS-DOC-101"]["ingested_at"] == stored.uploaded_at
    # The seven are written in one transaction, so they share one moment.
    shipped = [d["ingested_at"] for d in listed.values() if not d["uploaded"]]
    assert len(shipped) == 7 and len(set(shipped)) == 1 and shipped[0] is not None
    assert shipped[0] < stored.uploaded_at <= datetime.now(UTC)


async def test_ingesting_the_seven_again_moves_their_time_and_no_uploads(
    pool, retriever, corpus_database
):
    await store_upload(POLICY, NAME, **keep(pool, retriever))
    before = {d["doc_id"]: d["ingested_at"] for d in await documents_for(pool, MANAGER, False)}
    write_chunks(corpus_database, *parse_corpus())
    after = {d["doc_id"]: d["ingested_at"] for d in await documents_for(pool, MANAGER, False)}
    assert after["FRIIS-DOC-101"] == before["FRIIS-DOC-101"]
    assert all(after[d] > before[d] for d in after if d < "FRIIS-DOC-100")
    # Nothing is told of the uploads, and the seven are one line with the new time.
    [line] = [c for c in await changes_for(pool, MANAGER, False) if c["change"] == "ingested"]
    assert line["at"] == after["FRIIS-DOC-001"]


async def test_the_seven_are_one_line_that_nobody_uploaded(pool, retriever):
    [line] = await changes_for(pool, None, False)
    assert (line["change"], line["doc_id"], line["name"], line["role"]) == (
        "ingested",
        None,
        None,
        None,
    )
    assert (line["documents"], line["passages"], line["shared"]) == (7, 374, True)


def test_a_passage_stored_before_the_migration_has_no_time_and_an_uploads_is_known(
    scratch_database: str, tmp_path: Path
):
    """Nothing kept the time before migration 0011, and none is made up: the next
    ingestion writes it. An upload was ingested when it was uploaded, which is stored."""
    older = tmp_path / "migrations"
    older.mkdir()
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name < "0011":
            shutil.copy(path, older / path.name)
    migrate(scratch_database, older)
    with psycopg.connect(scratch_database, autocommit=True) as conn:
        for doc_id in ("FRIIS-DOC-001", "FRIIS-DOC-101"):
            conn.execute(
                "INSERT INTO document_chunks (chunk_id, corpus_version, doc_id, section,"
                " section_title, page, kind, text) VALUES (%s, 'v', %s, '1', 'A title', 1,"
                " 'section', 'Some text.')",
                (f"{doc_id}:1", doc_id),
            )
        conn.execute(
            "INSERT INTO uploaded_documents (doc_id, name, sha256, corpus_version, pages, chunks,"
            " uploaded_by, uploaded_role, uploaded_at, shared, shared_at)"
            " VALUES ('FRIIS-DOC-101', 'a.pdf', %s, 'v', 1, 1, 'auth0|x', 'cio',"
            " '2026-11-28T10:00:00Z', TRUE, '2026-11-28T10:00:00Z')",
            ("a" * 64,),
        )
    migrate(scratch_database)
    with psycopg.connect(scratch_database, row_factory=dict_row) as conn:
        times = {
            row["doc_id"]: row["ingested_at"]
            for row in conn.execute("SELECT doc_id, ingested_at FROM document_chunks")
        }
    assert times["FRIIS-DOC-001"] is None
    assert times["FRIIS-DOC-101"] == datetime(2026, 11, 28, 10, tzinfo=UTC)


async def test_with_no_time_kept_the_history_does_not_make_one_up(scratch_database: str):
    migrate(scratch_database)
    write_chunks(scratch_database, *parse_corpus())
    with psycopg.connect(scratch_database, autocommit=True) as conn:
        conn.execute("UPDATE document_chunks SET ingested_at = NULL")
    async with AsyncConnectionPool(scratch_database, open=False, min_size=1) as opened:
        assert await changes_for(opened, None, True) == []
        listed = await documents_for(opened, None, False)
        assert len(listed) == 7 and all(d["ingested_at"] is None for d in listed)


# ---- What was added, shared and removed --------------------------------------------------------


async def test_the_history_names_each_document_newest_first(pool, retriever):
    await store_upload(POLICY, NAME, **visitors(pool, retriever))
    await share_upload("FRIIS-DOC-101", **acts(pool, retriever))
    await remove_upload("FRIIS-DOC-101", anybodys=True, **acts(pool, retriever))
    found = await history(pool)
    assert told(found) == [
        ("removed", NAME, "risk_manager"),
        ("shared", NAME, None),  # a reviewer's act; which of the three roles is not kept
        ("added", NAME, "cio (protected view)"),
    ]
    assert [c["doc_id"] for c in found] == ["FRIIS-DOC-101"] * 3
    assert [c["at"] for c in found] == sorted((c["at"] for c in found), reverse=True)
    assert all((c["pages"], c["passages"]) == (2, 7) for c in found)
    # It is gone from what a question searches, and only its line is left.
    assert all(not d["uploaded"] for d in await documents_for(pool, None, True))


async def test_an_upload_shared_at_once_is_one_line_not_two(pool, retriever):
    await store_upload(POLICY, NAME, **keep(pool, retriever))
    assert told(await history(pool)) == [("added", NAME, "portfolio_manager")]


async def test_what_is_left_of_a_removed_document_is_its_line_and_nothing_of_it(pool, retriever):
    await store_upload(POLICY, NAME, **keep(pool, retriever))
    await remove_upload(
        "FRIIS-DOC-101",
        by=MANAGER,
        role="portfolio_manager",
        anybodys=False,
        pool=pool,
        retriever=retriever,
        request_id="req",
    )
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute("SELECT * FROM removed_documents")
        [left] = await cur.fetchall()
    assert (left["doc_id"], left["name"], left["removed_role"]) == (
        "FRIIS-DOC-101",
        NAME,
        "portfolio_manager",
    )
    # No hash of the file, no text, and nothing of what the screener found in it.
    assert not {"sha256", "text", "screening", "corpus_version"} & set(left)


async def test_a_private_documents_history_is_its_uploaders_and_a_reviewers(pool, retriever):
    await store_upload(POLICY, NAME, **visitors(pool, retriever))
    added = [("added", NAME, "cio (protected view)")]
    assert told(await history(pool, VISITOR)) == added
    assert told(await history(pool, REVIEWER, everything=True)) == added
    for stranger in (None, OTHER, MANAGER):
        assert await history(pool, stranger) == []
    assert all(c["shared"] is False for c in await history(pool, VISITOR))

    # Removed while it was private: its name stays as private as it was.
    await remove_upload(
        "FRIIS-DOC-101",
        by=VISITOR,
        role="cio (protected view)",
        anybodys=False,
        pool=pool,
        retriever=retriever,
        request_id="req",
    )
    assert [c["change"] for c in await history(pool, VISITOR)] == ["removed", "added"]
    assert [c["change"] for c in await history(pool, REVIEWER, everything=True)] == [
        "removed",
        "added",
    ]
    for stranger in (None, OTHER, MANAGER):
        assert await history(pool, stranger) == []


async def test_an_upload_that_was_never_kept_leaves_no_line(pool, retriever, monkeypatch):
    """Its vectors could not be written, so its rows were taken out again: it was never
    added, and a line that says "removed" would be about a document nobody ever had."""

    def down(records: list[VectorRecord]) -> None:
        raise VectorStoreUnavailable("Astra DB did not take the vectors: Timeout")

    monkeypatch.setattr(retriever.store, "upsert", down)
    with pytest.raises(VectorStoreUnavailable):
        await store_upload(POLICY, NAME, **keep(pool, retriever))
    assert await history(pool, MANAGER, everything=True) == []


async def test_nothing_is_told_as_removed_when_it_could_not_be(pool, retriever, monkeypatch):
    await store_upload(POLICY, NAME, **keep(pool, retriever))

    def down(doc_id: str) -> int:
        raise VectorStoreUnavailable("Astra DB did not remove the vectors: Timeout")

    monkeypatch.setattr(retriever.store, "delete_document", down)
    with pytest.raises(VectorStoreUnavailable):
        await remove_upload("FRIIS-DOC-101", anybodys=True, **acts(pool, retriever))
    assert [c["change"] for c in await history(pool)] == ["added"]


async def test_a_long_history_is_cut_and_says_how_long_it_is(pool, retriever, monkeypatch):
    for n in range(1, 4):
        line = f"Vendor policy number {n} sets how a vendor is reviewed."
        await store_upload(pdf([[line] * 6]), f"{n}.pdf", **keep(pool, retriever))
    monkeypatch.setattr(uploads, "CHANGES", 2)
    found = await changes_for(pool, MANAGER, False)
    assert [c["name"] for c in found] == ["3.pdf", "2.pdf"]  # the newest
    assert all(c["total"] == 4 for c in found)  # the three, and the seven's own line


# ---- Found while building it -------------------------------------------------------------------


async def test_the_corpus_version_is_the_shipped_documents_whatever_is_uploaded(pool, retriever):
    """Admin's Data tab said "Version upload-…: a hash of the PDFs the chunks were cut from"
    as soon as one upload was shared: an upload's own version sorts after the corpus's."""
    before = (await data_overview(pool, "test")).corpus
    await store_upload(POLICY, NAME, **keep(pool, retriever))
    after = (await data_overview(pool, "test")).corpus
    assert before is not None and after is not None
    assert before.version is not None and before.version.startswith("corpus-")
    assert after.version == before.version
    assert after.chunks == before.chunks + 7  # what every question searches still counts it
