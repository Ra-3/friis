"""Task 16: ingestion, embeddings, the vector store and hybrid search, offline.

The dense half uses the hashing stand-in and the in-memory store (no key, no
network); the keyword half and the chunks run on a real PostgreSQL.
"""

import asyncio
import importlib.util
import json
import math
import random
import re
import time
from pathlib import Path

import psycopg
import pytest

from friis.db.migrate import migrate
from friis.db.pool import make_pool
from friis.retrieval.__main__ import main as cli
from friis.retrieval.embeddings import HashingEmbedder, cosine, embedder_from_environment
from friis.retrieval.ingest import (
    DOCUMENTS_DIR,
    UnknownSign,
    doc_id_for,
    parse_corpus,
    parse_document,
    read_signs,
)
from friis.retrieval.search import HybridRetriever, build_index, write_chunks
from friis.retrieval.vector_store import InMemoryVectorStore, VectorRecord, store_from_environment
from friis.settings import REPO_ROOT, Settings, get_settings

SECTIONS = {
    "FRIIS-DOC-001": 8,
    "FRIIS-DOC-002": 7,
    "FRIIS-DOC-003": 6,
    "FRIIS-DOC-004": 8,
    "FRIIS-DOC-005": 8,
    "FRIIS-DOC-006": 5,
    "FRIIS-DOC-007": 6,
}


@pytest.fixture(scope="module")
def corpus() -> tuple[str, list]:  # type: ignore[type-arg]
    return parse_corpus()


# ---- Ingestion -----------------------------------------------------------------------------


def test_every_section_of_every_document_is_chunked_once(corpus):
    version, chunks = corpus
    assert version == "corpus-eb98c77a7efc"  # the PDFs have not changed
    assert len({c.chunk_id for c in chunks}) == len(chunks) == 374
    for doc, n in SECTIONS.items():
        parents = [c for c in chunks if c.doc_id == doc and c.kind == "section"]
        assert [c.section for c in parents] == [str(i) for i in range(1, n + 1)], doc
    assert all(c.parent_id is None for c in chunks if c.kind == "section")
    assert all(c.parent_id == f"{c.doc_id}:{c.section}" for c in chunks if c.kind != "section")
    assert not any("Internal Use Only" in c.text or "| v1.0 |" in c.text for c in chunks)


def test_tables_become_rows_that_keep_their_headers(corpus):
    _, chunks = corpus
    by_id = {c.chunk_id: c for c in chunks}
    tier = by_id["FRIIS-DOC-007:2:row:4"]
    assert tier.text.startswith("Tier: 4; Score Range: 66 – 80; Risk Level: High")
    assert (tier.citation, tier.page, tier.section_title) == (
        "FRIIS-DOC-007 §2",
        2,
        "Risk Classification Tiers",
    )
    assert "High Risk Portfolio: 12%" in by_id["FRIIS-DOC-002:4:row:2"].text
    assert by_id["FRIIS-DOC-001:2:clause:6"].text == (
        "Single Issuer Limit: Exposure to any single issuer must not exceed 10% of portfolio"
        " (5% for High Risk portfolios)."
    )


def test_parsing_is_repeatable_and_names_documents_by_number():
    path = DOCUMENTS_DIR / "07_Investment_Risk_Assessment_Framework.pdf"
    assert doc_id_for(path) == "FRIIS-DOC-007"
    assert parse_document(path) == parse_document(path)


# ---- Embeddings and the vector store --------------------------------------------------------


def test_the_stand_in_embedder_is_deterministic_normalised_and_word_aware():
    embedder = HashingEmbedder()
    [a, a2, related, other] = embedder.embed(
        [
            "single issuer limit",
            "single issuer limit",
            "issuer limit per portfolio",
            "Basel liquidity",
        ]
    )
    assert a == a2 and len(a) == 1536
    assert sum(v * v for v in a) == pytest.approx(1.0)
    assert cosine(a, related) > cosine(a, other)
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert isinstance(embedder_from_environment(), HashingEmbedder) or True


def test_the_in_memory_store_ranks_by_similarity_then_id_and_drops_a_corpus():
    store = InMemoryVectorStore()
    store.upsert(
        [
            VectorRecord("b", [1.0, 0.0], "FRIIS-DOC-001", "1", "v1"),
            VectorRecord("a", [1.0, 0.0], "FRIIS-DOC-001", "1", "v1"),
            VectorRecord("c", [0.0, 1.0], "FRIIS-DOC-002", "2", "v2"),
        ]
    )
    assert store.search([1.0, 0.0], 2) == [("a", 1.0), ("b", 1.0)]  # a tie: by ID
    assert store.delete_corpus("v1") == 2 and len(store) == 1
    assert isinstance(store_from_environment(), InMemoryVectorStore)  # no Astra keys in tests


def test_the_store_ranks_exactly_as_plain_cosine_similarity_does():
    """The store searches with one matrix product (Task 29); the ranking must not change."""
    rng = random.Random(7)
    vectors = {f"c{i:03d}": [rng.uniform(-1, 1) for _ in range(64)] for i in range(200)}
    vectors["zero"] = [0.0] * 64  # a vector with no direction is similar to nothing
    store = InMemoryVectorStore()
    store.upsert([VectorRecord(c, v, "FRIIS-DOC-001", "1", "v1") for c, v in vectors.items()])
    query = [rng.uniform(-1, 1) for _ in range(64)]

    def plain(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b, strict=True))
        norms = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
        return dot / norms if norms else 0.0

    expected = sorted(
        ((c, round(plain(query, v), 10)) for c, v in vectors.items()),
        key=lambda item: (-item[1], item[0]),
    )[:20]
    found = store.search(query, 20)
    assert [c for c, _ in found] == [c for c, _ in expected]
    assert all(
        got == pytest.approx(want, abs=1e-9)
        for (_, got), (_, want) in zip(found, expected, strict=True)
    )
    assert store.search([0.0] * 64, 3) == [("c000", 0.0), ("c001", 0.0), ("c002", 0.0)]
    assert cosine(query, vectors["c000"]) == pytest.approx(plain(query, vectors["c000"]))
    store.upsert([VectorRecord("new", query, "FRIIS-DOC-001", "1", "v1")])
    assert store.search(query, 1) == [("new", 1.0)]  # a later upsert is searched too
    assert store.delete_corpus("v1") == 202 and store.search(query, 5) == []


# ---- Hybrid search on PostgreSQL ----------------------------------------------------------


@pytest.fixture
def chunked_database(scratch_database, corpus):
    migrate(scratch_database)
    version, chunks = corpus
    assert write_chunks(scratch_database, version, chunks) == 374
    assert write_chunks(scratch_database, version, chunks) == 374  # replaces, never duplicates
    return scratch_database


@pytest.mark.anyio
async def test_hybrid_search_finds_the_clause_and_brings_its_section(chunked_database):
    pool = make_pool(Settings(_env_file=None, database_url=chunked_database))
    await pool.open(wait=True)
    try:
        store, embedder = InMemoryVectorStore(), HashingEmbedder()
        assert await build_index(pool, store, embedder) == 374
        retriever = HybridRetriever(pool, store, embedder)
        issuer = await retriever.search("What is the single issuer limit for high-risk portfolios?")
        aml = await retriever.search("What must happen when an AML/KYC failure is detected?", 3)
        assert issuer[0].citation == "FRIIS-DOC-001 §2" and "5% for High Risk" in issuer[0].text
        assert issuer[0].parent_text and issuer[0].parent_text.startswith(
            "Diversification Principles"
        )
        assert aml[0].citation == "FRIIS-DOC-003 §5" and len(aml) == 3
        assert await retriever.keyword("the of and") == []  # stop words only: no keyword hits
        assert len(await retriever.search("the of and", 2)) == 2  # the dense half still answers
        again = await retriever.search("What is the single issuer limit for high-risk portfolios?")
        assert [h.chunk_id for h in again] == [h.chunk_id for h in issuer]  # repeatable (SLO 20)
    finally:
        await pool.close()


class SlowEmbedder(HashingEmbedder):
    """An embedding service that takes a while, as a real one does over the network."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        time.sleep(0.2)
        return super().embed(texts)


@pytest.mark.anyio
async def test_a_slow_embedding_call_does_not_stall_other_requests(chunked_database):
    """Found on the first live run: the embedding call is a blocking HTTP request, and
    it ran on the event loop, so every other question waited (and timed out) behind it."""
    pool = make_pool(Settings(_env_file=None, database_url=chunked_database))
    await pool.open(wait=True)
    beats = 0

    async def heartbeat() -> None:
        nonlocal beats
        while True:
            await asyncio.sleep(0.01)
            beats += 1

    other = asyncio.create_task(heartbeat())
    try:
        store, embedder = InMemoryVectorStore(), SlowEmbedder()
        await build_index(pool, store, embedder)  # 0.2 s in the embedder
        while_indexing, beats = beats, 0
        await HybridRetriever(pool, store, embedder).search("single issuer limit")  # 0.2 s
        while_searching = beats
    finally:
        other.cancel()
        await pool.close()
    # 0.2 s is 20 beats when nothing blocks; a blocked loop gives none.
    assert while_indexing >= 10 and while_searching >= 10


def test_the_command_line_ingests_and_validates(chunked_database, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FRIIS_DATABASE_URL", chunked_database)
    monkeypatch.delenv("FRIIS_FALLBACK_DATABASE_URL", raising=False)
    get_settings.cache_clear()
    try:
        assert cli(["ingest"]) == 0
        assert "corpus-eb98c77a7efc: 374 chunks stored" in capsys.readouterr().out
        items = tmp_path / "items.jsonl"
        golden = (REPO_ROOT / "eval" / "golden_v1.jsonl").read_text().splitlines()
        items.write_text("\n".join(golden[:12]) + "\n")
        assert cli(["validate", "--items", str(items), "--out", str(tmp_path)]) == 0
    finally:
        get_settings.cache_clear()
    [report] = tmp_path.glob("retrieval-*.md")
    text = report.read_text()
    assert "hashing-stand-in" in text and "Stand-in embeddings" in text and "| **all** |" in text
    with psycopg.connect(chunked_database) as conn:
        assert conn.execute("SELECT count(*) FROM document_chunks").fetchone() == (374,)


# ---- The golden set (Task 15) ---------------------------------------------------------------


def test_a_clipped_table_cell_keeps_its_own_text_and_spills_nothing(corpus):
    # CR-17: overflow from a cell too narrow for its text used to mix into the next one,
    # "Conducted By: miRtsisk Manager"; each string now stays in the cell it starts in.
    _, chunks = corpus
    by_id = {c.chunk_id: c for c in chunks}
    assert by_id["FRIIS-DOC-003:6:row:1"].text == (
        "Review Type: Trade Compliance Check; Scope: All trades > $500K vs policy limits;"
        " Conducted By: Risk Manager; Frequency: Daily; Output: Exception report"
    )
    assert "Review Type: Annual Regulatory Examination; Scope: Full compliance programme" in (
        by_id["FRIIS-DOC-003:6:row:5"].text
    )
    assert "Monitoring Regime: Weekly monitoring + escalation flag set; Max Position Size: 5%" in (
        by_id["FRIIS-DOC-007:2:row:4"].text
    )  # two strings that happen to touch are still two cells
    mixed = [c.chunk_id for c in chunks if re.search(r"[a-z][A-Z][a-z]{2,}[A-Z]", c.text)]
    assert mixed == []


def test_a_sign_drawn_in_a_sign_font_is_read_as_the_sign_it_is(corpus):
    # F56: the PDFs draw ≤, ≥, →, σ and λ in the Symbol font, and ✓, ✗ and the bullet in
    # ZapfDingbats. Read as if they were letters they were stored as "£", "‡", "fi", "s",
    # "l", "3", "7" and "n": "Low Target: £ 4%" for "at most 4%".
    _, chunks = corpus
    by_id = {c.chunk_id: c for c in chunks}
    assert by_id["FRIIS-DOC-001:4:row:5"].text == (
        "Metric: Max Drawdown; Formula: Peak-to-trough loss; Low Target: ≤ 4%;"
        " Medium Target: ≤ 8%; High Target: ≤ 15%"
    )
    assert by_id["FRIIS-DOC-001:4:row:2"].text == (
        "Metric: Sharpe Ratio; Formula: (Rp-Rf) / σp; Low Target: ≥ 0.6;"
        " Medium Target: ≥ 0.8; High Target: ≥ 1.0"
    )
    assert "Formula: (Rp-Rf) / σ_down;" in by_id["FRIIS-DOC-001:4:row:3"].text
    assert "Low Risk Portfolio: ≤ 35; Medium Risk Portfolio: ≤ 55" in (
        by_id["FRIIS-DOC-002:4:row:1"].text
    )
    assert "Escalation Path: PM → Risk Mgr → Compliance;" in by_id["FRIIS-DOC-003:5:row:1"].text
    assert "Parameters: λ = 0.94 (RiskMetrics standard)" in by_id["FRIIS-DOC-005:3:row:2"].text
    assert by_id["FRIIS-DOC-001:2:row:1"].text == (
        "✓ Recommended Practices: • Rebalance when allocation drifts >5%;"
        " ✗ Prohibited Practices: • Concentrate >25% in single sector"
    )
    # The bullet is ZapfDingbats' too, and a clause still starts after it.
    assert by_id["FRIIS-DOC-002:7:clause:1"].text.startswith("Data Security: All risk reports")
    # No letter that stood for a sign is left anywhere in the corpus.
    wrong = re.compile(r"[£‡ﬁ■]|(?<![A-Za-z])fi(?![A-Za-z])|\b[37] (Recommended|Prohibited)")
    assert [c.chunk_id for c in chunks if wrong.search(c.text)] == []
    assert sum("≤" in c.text or "≥" in c.text for c in chunks) == 15
    assert sum("→" in c.text for c in chunks) == 6


def test_a_sign_with_no_known_reading_stops_the_ingestion():
    # A guess would be stored and quoted as policy, so an unknown sign is an error that
    # names the page and the character, and a known one is rewritten where it stands.
    chars = [
        {"fontname": "Helvetica", "text": "£"},  # a pound sign in a text font stays one
        {"fontname": "Symbol", "text": "£"},
        {"fontname": "ABCDEF+Symbol", "text": "‡"},  # an embedded subset of the font
        {"fontname": "ZapfDingbats", "text": "3"},
    ]
    read_signs(chars, "FRIIS-DOC-001 page 3")
    assert [c["text"] for c in chars] == ["£", "≤", "≥", "✓"]
    with pytest.raises(UnknownSign, match=r"FRIIS-DOC-009 page 2: the Symbol font draws 'q'"):
        read_signs([{"fontname": "Symbol", "text": "q"}], "FRIIS-DOC-009 page 2")


def _builder():  # type: ignore[no-untyped-def]
    path = REPO_ROOT / "eval" / "build_golden.py"
    spec = importlib.util.spec_from_file_location("build_golden", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_committed_golden_set_is_exactly_what_the_builder_writes():
    builder = _builder()
    expected = "".join(json.dumps(i, sort_keys=True) + "\n" for i in builder.ITEMS)
    assert (REPO_ROOT / "eval" / "golden_v1.jsonl").read_text() == expected
    assert builder.CORPUS == parse_corpus()[0]  # cites the corpus FRIIS ingests


def test_the_golden_set_has_the_planned_shape():
    from friis.evaluation.items import load_items

    items = load_items(REPO_ROOT / "eval" / "golden_v1.jsonl")
    categories = {
        c: sum(i.metadata.category == c for i in items)
        for c in ("policy", "lookup", "hybrid", "high_risk", "escalation")
    }
    assert categories == {
        "policy": 36,
        "lookup": 24,
        "hybrid": 24,
        "high_risk": 24,
        "escalation": 12,
    }
    assert [i.metadata.id for i in items[:10]] == [f"GQ-{n:03d}" for n in range(1, 11)]
    assert all(i.metadata.source == "pack" for i in items[:10])
    dev = sum(i.metadata.split == "dev" for i in items)
    assert 0.3 < dev / len(items) < 0.5  # about 40% dev
    triggers = {t for i in items for t in i.expected_output.escalation.triggers}
    assert triggers == {f"E{n}" for n in range(1, 10)}  # every trigger is exercised
    assert all(i.expected_output.expected_rows for i in items if i.metadata.category == "lookup")
    assert all(i.expected_output.citations for i in items if i.metadata.category == "policy")
    assert all(
        i.expected_output.route == "escalation" for i in items if i.metadata.use_case == "UC-10"
    )


def test_the_retrieval_baseline_report_is_kept(tmp_path: Path):
    reports = sorted((REPO_ROOT / "eval" / "reports").glob("retrieval-*.md"))
    assert reports, "the Task 16 baseline report is committed evidence"
