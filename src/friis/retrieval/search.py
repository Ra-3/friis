"""Hybrid search over the policy documents (Tracker Task 16, FR-14, A3's tool).

1. Dense: the question's vector against the vector store (top 20).
2. Keyword: PostgreSQL full-text search over the same chunks (top 20). The question's
   terms are ORed, because a natural-language question rarely shares every word with
   the clause that answers it.
3. Reciprocal rank fusion of the two lists, then the best chunk of each section, so
   the rows of one table do not crowd out a second source. All deterministic, ties
   broken by chunk ID.
4. Each hit comes back with its citation and its parent section's text (small-to-big).

Chunks live in PostgreSQL (`document_chunks`, migration 0003): citations always come
from there. `write_chunks` replaces the corpus in one transaction, and `build_index`
fills an in-memory vector store from those rows when Astra DB is not configured.

Since ADR-018 a chunk may belong to an uploaded document (`uploaded_documents`,
migration 0009), in the same table. A private one carries its uploader in `only_for`,
and every statement below that returns a chunk refuses it to anybody else: the keyword
search, and the statement that fetches a hit's text, which is the last word on what an
answer may quote. A search names its reader with a `Scope`.

The embedding model and the vector store are called over the network with blocking
clients, so they run in a worker thread (`asyncio.to_thread`): the event loop stays
free for other questions, and the vector and keyword searches run at the same time.
"""

import asyncio
from dataclasses import dataclass, replace
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from friis.observability.tracing import child_span
from friis.retrieval.embeddings import Embedder
from friis.retrieval.ingest import Chunk
from friis.retrieval.ranking import best_per_section, best_rows, reciprocal_rank_fusion
from friis.retrieval.vector_store import EVERYONE, Scope, VectorRecord, VectorStore

CANDIDATES = 20
# What a reader may read of a chunk `c`: everything shared, and their own private
# uploads; and nothing uploaded at all when the search is kept to the shipped documents
# (a document that ships with FRIIS is numbered below 100, an uploaded one from 101).
# Every statement below that returns a chunk holds these words, written out in it: a
# statement is plain text, never put together from pieces, and a test holds each one to
# this line (tests/test_uploads.py).
READABLE = (
    " AND (c.only_for IS NULL OR c.only_for = %(reader)s)"
    " AND (%(uploads)s OR c.doc_id < 'FRIIS-DOC-100')"
)

_INSERT = (
    "INSERT INTO document_chunks (chunk_id, corpus_version, doc_id, section, section_title,"
    " page, kind, parent_id, text) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
)
# Terms ORed: plainto_tsquery stems and drops stop words; its ANDs become ORs.
_KEYWORD = (
    "SELECT c.chunk_id FROM document_chunks c,"
    " (SELECT replace(plainto_tsquery('english', %(q)s)::text, ' & ', ' | ') AS terms) t"
    " WHERE t.terms <> '' AND c.search @@ t.terms::tsquery"
    " AND (c.only_for IS NULL OR c.only_for = %(reader)s)"
    " AND (%(uploads)s OR c.doc_id < 'FRIIS-DOC-100')"
    " ORDER BY ts_rank_cd(c.search, t.terms::tsquery) DESC, c.chunk_id LIMIT %(k)s"
)
# Per cited section, its chunk that best matches the question (ties: the section first).
_BEST_IN_SECTION = (
    "SELECT DISTINCT ON (c.doc_id, c.section) c.chunk_id, c.doc_id, c.section, c.section_title,"
    " c.page, c.kind, c.text, p.text AS parent_text,"
    " ARRAY(SELECT s.text FROM document_chunks s WHERE s.parent_id = c.doc_id || ':' || c.section"
    " ORDER BY length(s.chunk_id), s.chunk_id) AS section_rows,"
    " CASE WHEN t.terms = '' THEN 0 ELSE ts_rank_cd(c.search, t.terms::tsquery) END AS rank"
    " FROM document_chunks c LEFT JOIN document_chunks p ON p.chunk_id = c.parent_id,"
    " (SELECT replace(plainto_tsquery('english', %(q)s)::text, ' & ', ' | ') AS terms) t"
    " WHERE c.doc_id || ':' || c.section = ANY(%(sections)s)"
    " AND (c.only_for IS NULL OR c.only_for = %(reader)s)"
    " AND (%(uploads)s OR c.doc_id < 'FRIIS-DOC-100')"
    " ORDER BY c.doc_id, c.section, rank DESC, (c.kind <> 'section'), c.chunk_id"
)
_ROWS = (
    "SELECT c.chunk_id, c.doc_id, c.section, c.section_title, c.page, c.kind, c.text,"
    " p.text AS parent_text,"
    # Every row and clause of the hit's section, in document order, in the same query:
    # the answer may need a row the search did not return (Task 39).
    " ARRAY(SELECT s.text FROM document_chunks s WHERE s.parent_id = c.doc_id || ':' || c.section"
    " ORDER BY length(s.chunk_id), s.chunk_id) AS section_rows,"
    # An uploaded document's name, so an answer can say where a passage is from.
    " (SELECT u.name FROM uploaded_documents u WHERE u.doc_id = c.doc_id) AS upload_name"
    " FROM document_chunks c"
    " LEFT JOIN document_chunks p ON p.chunk_id = c.parent_id"
    # The last word on what may be quoted: whatever a search returned, a private chunk
    # of somebody else's has no row here.
    " WHERE c.chunk_id = ANY(%(ids)s)"
    " AND (c.only_for IS NULL OR c.only_for = %(reader)s)"
    " AND (%(uploads)s OR c.doc_id < 'FRIIS-DOC-100')"
)


@dataclass(frozen=True)
class Retrieved:
    chunk_id: str
    doc_id: str
    section: str
    section_title: str
    page: int
    kind: str
    text: str
    parent_text: str | None
    score: float
    found_by: tuple[str, ...] = ()  # "dense", "keyword": which searches returned it
    section_rows: tuple[str, ...] = ()  # every row and clause of its section, as fetched
    rows: tuple[str, ...] = ()  # the ones the question points at, quoted with it (attach_rows)
    upload_name: str | None = None  # the file's name when the document was uploaded

    @property
    def citation(self) -> str:
        return f"{self.doc_id} §{self.section}"


def write_chunks(
    url: str, corpus_version: str, chunks: list[Chunk], audit: dict[str, str] | None = None
) -> int:
    """Replace the stored chunks of the shipped documents with this corpus, in one
    transaction; uploaded documents are left alone (ADR-018). `audit` is the row a run
    started from the API leaves in `audit_log`, written in that transaction: the corpus
    changes and says who changed it, or neither happens."""
    with psycopg.connect(url) as conn, conn.transaction():
        conn.execute("DELETE FROM document_chunks WHERE doc_id < 'FRIIS-DOC-100'")
        if audit is not None:
            conn.execute(
                "INSERT INTO audit_log (event, request_id, actor_role, detail)"
                " VALUES (%(event)s, %(request_id)s, %(actor_role)s, %(detail)s::jsonb)",
                audit,
            )
        with conn.cursor() as cur:
            cur.executemany(
                _INSERT,
                [
                    (
                        c.chunk_id,
                        corpus_version,
                        c.doc_id,
                        c.section,
                        c.section_title,
                        c.page,
                        c.kind,
                        c.parent_id,
                        c.text,
                    )
                    for c in chunks
                ],
            )
    return len(chunks)


def _embedding_text(section_title: str, text: str) -> str:
    return f"{section_title}: {text}"


async def build_index(pool: AsyncConnectionPool, store: VectorStore, embedder: Embedder) -> int:
    """Embed every stored chunk into the store; returns how many."""
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(
            "SELECT chunk_id, corpus_version, doc_id, section, section_title, text, only_for,"
            " doc_id >= 'FRIIS-DOC-100' AS uploaded FROM document_chunks ORDER BY chunk_id"
        )
        rows = await cur.fetchall()
    texts = [_embedding_text(r["section_title"], r["text"]) for r in rows]
    vectors = await asyncio.to_thread(embedder.embed, texts)
    records = [
        VectorRecord(
            r["chunk_id"],
            v,
            r["doc_id"],
            r["section"],
            r["corpus_version"],
            uploaded=r["uploaded"],
            only_for=r["only_for"],
        )
        for r, v in zip(rows, vectors, strict=True)
    ]
    await asyncio.to_thread(store.upsert, records)
    return len(rows)


class HybridRetriever:
    def __init__(
        self,
        pool: AsyncConnectionPool,
        store: VectorStore,
        embedder: Embedder,
        uploads: bool = True,
    ) -> None:
        self._pool = pool
        self._store = store
        self._embedder = embedder
        # False keeps every search to the shipped documents: an evaluation measures the
        # reviewed corpus, whatever has been uploaded since (ADR-018).
        self._uploads = uploads

    @property
    def store(self) -> VectorStore:
        """The vector store the searches read: an upload's vectors are written to it."""
        return self._store

    @property
    def embedder(self) -> Embedder:
        return self._embedder

    def _scope(self, reader: str | None) -> Scope:
        return Scope(reader, self._uploads)

    def _readable(self, reader: str | None) -> dict[str, Any]:
        return {"reader": reader, "uploads": self._uploads}

    async def keyword(
        self, question: str, k: int = CANDIDATES, reader: str | None = None
    ) -> list[str]:
        """The keyword search: one statement on PostgreSQL's full-text index."""
        with child_span(
            "keyword.search", observation_type="tool", service="postgresql", k=k
        ) as span:
            span.content["input"] = {"query": question, "k": k}
            async with self._pool.connection() as conn:
                cur = await conn.execute(_KEYWORD, {"q": question, "k": k} | self._readable(reader))
                found = [row[0] for row in await cur.fetchall()]
            span.attributes["hits"] = len(found)
            span.content["output"] = found  # chunk IDs (dashboard only)
            return found

    def dense(self, question: str, k: int = CANDIDATES, scope: Scope = EVERYONE) -> list[str]:
        """The vector search: one call to the embedding model, one to the vector store."""
        [vector] = self._embedder.embed([question])
        # Its own step in a trace, so a reader sees which store was asked and how long
        # it took, apart from the embedding call before it.
        with child_span(
            "vector.search",
            observation_type="tool",
            service=getattr(self._store, "name", "vector store"),
            k=k,
        ) as span:
            span.content["input"] = {"dimensions": len(vector), "k": k}
            found = [chunk_id for chunk_id, _ in self._store.search(vector, k, scope)]
            span.attributes["hits"] = len(found)
            span.content["output"] = found  # chunk IDs (dashboard only)
            return found

    async def search(self, question: str, k: int = 5, reader: str | None = None) -> list[Retrieved]:
        """`reader` is the caller's ID: their search also reads their own private uploads."""
        # The two searches at once: the vector one in a thread (blocking clients).
        dense, keyword = await asyncio.gather(
            asyncio.to_thread(self.dense, question, CANDIDATES, self._scope(reader)),
            self.keyword(question, reader=reader),
        )
        fused = reciprocal_rank_fusion([dense, keyword])
        chosen = best_per_section(fused, k)
        scores = dict(fused)
        rows = await self._rows(chosen, reader)
        return [
            Retrieved(
                **rows[c],
                score=scores[c],
                found_by=tuple(
                    n for n, hits in (("dense", dense), ("keyword", keyword)) if c in hits
                ),
            )
            for c in chosen
            if c in rows
        ]

    async def sections(
        self, citations: list[str], question: str = "", reader: str | None = None
    ) -> list[Retrieved]:
        """The best chunk of each cited section ("FRIIS-DOC-001 §2"), in the order asked.

        ADR-002 requires every source of a known conflict to be quoted. A section's own
        chunk may be only its title (a table's rows are chunks of their own), so the
        chunk of that section that best matches the question is returned instead; the
        section chunk when nothing matches. One query.
        """
        wanted = [c.replace(" §", ":") for c in citations]  # section chunk IDs
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _BEST_IN_SECTION, {"sections": wanted, "q": question} | self._readable(reader)
            )
            best = {f"{r['doc_id']}:{r['section']}": _with_tuple(r) for r in await cur.fetchall()}
        return [
            Retrieved(
                **{k: v for k, v in best[c].items() if k != "rank"}, score=0.0, found_by=("cited",)
            )
            for c in wanted
            if c in best
        ]

    async def _rows(
        self, chunk_ids: list[str], reader: str | None = None
    ) -> dict[str, dict[str, Any]]:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _ROWS, {"ids": chunk_ids} | self._readable(reader)
            )
            return {r["chunk_id"]: _with_tuple(r) for r in await cur.fetchall()}


def _with_tuple(row: dict[str, Any]) -> dict[str, Any]:
    return row | {"section_rows": tuple(row.get("section_rows") or ())}


def attach_rows(evidence: list[Retrieved], question: str) -> list[Retrieved]:
    """Each hit with the rows of its section that the question points at (Task 39).

    A section's own chunk is often only its title or a lead-in ("limits are defined by
    sector:"): the numbers are in its rows. And a row the search returned may be the
    wrong row of the right table (an 81-100 band for "a score of 50"). So each hit gets
    the rows `best_rows` picks from its section, unless the hit is itself one of them;
    a row already quoted is not quoted twice. No query: the rows came with the hit.
    """
    quoted = {r.text for r in evidence}
    attached = []
    for hit in evidence:
        best = best_rows(question, list(hit.section_rows))
        fresh = [] if hit.text in best else [row for row in best if row not in quoted]
        quoted.update(fresh)
        attached.append(replace(hit, rows=tuple(fresh)))
    return attached
