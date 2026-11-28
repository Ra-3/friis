"""Ingestion as a reviewer starts it from the Admin screen (POST /api/v1/ingestions).

The same pipeline as `python -m friis.retrieval ingest`, with what each stage did said
in numbers, so a person can see how the seven PDFs become what an answer quotes:

    read the PDFs -> tables first -> one chunk per clause or row -> signs read as signs
    -> the text into PostgreSQL -> the vectors into the vector store

A **preview** runs the reading stages for real and writes nothing. A **run** also
replaces the stored chunks, in one transaction with an audit row that says who did it,
and embeds them again. The documents are the seven in data/documents: nothing is
uploaded here, because the evaluation's ground truth is tied to this corpus.
"""

import asyncio
import json
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
import pdfplumber
from psycopg_pool import AsyncConnectionPool

from friis.retrieval.embeddings import embedder_from_environment
from friis.retrieval.ingest import (
    DOCUMENTS_DIR,
    SIGN_FONTS,
    Chunk,
    corpus_version,
    doc_id_for,
    parse_document,
)
from friis.retrieval.search import write_chunks
from friis.retrieval.vector_store import (
    InMemoryVectorStore,
    VectorRecord,
    VectorStoreUnavailable,
    store_from_environment,
    store_name,
)
from friis.schemas import ChunkSample, IngestedDocument, IngestionReport, IngestionStage

# The signs a font of signs draws (retrieval/ingest.py), without the bullet and the
# hyphen, which ordinary text has too.
SIGNS = sorted({s for font in SIGN_FONTS.values() for s in font.values()} - {"-", "■"})
SAMPLE_CHARS = 400  # a sample shows how a chunk reads, not the whole clause


class SearchIndex(Protocol):
    """What a run needs of the service's search index (graph.LazyRetriever)."""

    def forget(self) -> None: ...
    async def warm(self) -> Any: ...
    @property
    def status(self) -> str: ...


class NoDatabase(Exception):
    """The service runs without a database: there is nowhere to store the chunks."""


@dataclass(frozen=True)
class Corpus:
    version: str
    chunks: list[Chunk]
    pages: dict[str, int]  # document ID -> its pages
    files: dict[str, str]  # document ID -> its file name


def read_corpus(directory: Path = DOCUMENTS_DIR) -> Corpus:
    """Parse every PDF in the directory: the reading stages, as the ingest command runs
    them. About a second for the seven documents; call it from a thread."""
    paths = sorted(directory.glob("*.pdf"))
    chunks: list[Chunk] = []
    pages, files = {}, {}
    for path in paths:
        doc_id = doc_id_for(path)
        chunks += parse_document(path)
        with pdfplumber.open(path) as pdf:
            pages[doc_id] = len(pdf.pages)
        files[doc_id] = path.name
    return Corpus(corpus_version(paths), chunks, pages, files)


def _sample(chunk: Chunk) -> ChunkSample:
    return ChunkSample(
        chunk_id=chunk.chunk_id,
        doc_id=chunk.doc_id,
        section=chunk.section,
        section_title=chunk.section_title,
        page=chunk.page,
        kind=chunk.kind,
        text=chunk.text[:SAMPLE_CHARS],
    )


def _shown(chunks: list[Chunk]) -> list[Chunk]:
    """The two chunks a report shows: the first clause that is a sentence (a diagram's
    labels are a clause too, and say little), and the first table row with a sign, which
    is what the fourth stage read. Each falls back to the first of its kind."""
    clauses = [c for c in chunks if c.kind == "clause"]
    rows = [c for c in chunks if c.kind == "table_row"]
    clause = next((c for c in clauses if c.text.rstrip().endswith(".")), None)
    row = next((c for c in rows if any(s in c.text for s in SIGNS)), None)
    picked = (clause or (clauses[0] if clauses else None), row or (rows[0] if rows else None))
    return [c for c in picked if c is not None]


def describe(
    corpus: Corpus,
    mode: Literal["preview", "run"],
    stored: tuple[str | None, int],
    stores: tuple[str, str, str],
    took_ms: float,
    written: int | None = None,
    vectors: str | None = None,
    vectors_done: bool = False,
) -> IngestionReport:
    """The report of a preview or a run. `stored` is what the database held before
    (its corpus version and its chunks); `stores` names the database, the vector store
    and the embedding model; `vectors` says what happened to the vectors in a run."""
    kinds = Counter(c.kind for c in corpus.chunks)
    by_doc: dict[str, Counter[str]] = {}
    for chunk in corpus.chunks:
        by_doc.setdefault(chunk.doc_id, Counter())[chunk.kind] += 1
    documents = [
        IngestedDocument(
            doc_id=doc_id,
            file=corpus.files[doc_id],
            pages=corpus.pages[doc_id],
            sections=counts["section"],
            clauses=counts["clause"],
            table_rows=counts["table_row"],
            chunks=sum(counts.values()),
        )
        for doc_id, counts in sorted(by_doc.items())
    ]
    stored_version, stored_count = stored
    database, store, embedder = stores
    total, signed = len(corpus.chunks), sum(any(s in c.text for s in SIGNS) for c in corpus.chunks)
    changes = stored_version != corpus.version or stored_count != total
    same = "the same corpus as is stored" if not changes else "not what is stored now"
    ran = mode == "run"
    stages = [
        IngestionStage(
            key="read",
            name="Read the PDFs",
            says=f"{len(documents)} documents, {sum(corpus.pages.values())} pages,"
            f" version {corpus.version}: {same}",
            done=True,
        ),
        IngestionStage(
            key="tables",
            name="Tables first",
            says=f"{kinds['table_row']} table rows, each kept with its column headings so a"
            " number is never read without its label",
            done=True,
        ),
        IngestionStage(
            key="chunk",
            name="One chunk per clause or row",
            says=f"{total} chunks: {kinds['section']} sections, {kinds['clause']} clauses,"
            f" {kinds['table_row']} table rows. Each knows its document, section and page",
            done=True,
        ),
        IngestionStage(
            key="signs",
            name="Signs read as signs",
            says=f"{signed} chunks carry a sign such as ≤, ≥ or →, read from the font that"
            " draws it and not as the letter the PDF stores",
            done=True,
        ),
        IngestionStage(
            key="store",
            name="Store the text in PostgreSQL",
            says=f"{written} chunks written to {database}, in one transaction with its audit row"
            if ran
            else f"A run would replace the {stored_count} chunks in {database} with these {total}",
            done=ran,
        ),
        IngestionStage(
            key="embed",
            name="Embed and store the vectors",
            says=vectors or f"A run would embed {total} chunks with {embedder} into {store}",
            done=vectors_done,
        ),
    ]
    samples = [_sample(c) for c in _shown(corpus.chunks)]
    return IngestionReport(
        mode=mode,
        corpus_version=corpus.version,
        stored_version=stored_version,
        changes=changes,
        documents=documents,
        stages=stages,
        samples=samples,
        chunks=total,
        took_ms=round(took_ms, 1),
    )


async def _stored(pool: AsyncConnectionPool | None) -> tuple[str | None, int]:
    """What the database holds now: its corpus version and its chunks. One statement."""
    if pool is None:
        return None, 0
    async with pool.connection() as conn:
        # The shipped documents only: an uploaded one has a version of its own (ADR-018).
        cur = await conn.execute(
            "SELECT min(corpus_version), count(*) FROM document_chunks"
            " WHERE doc_id < 'FRIIS-DOC-100'"
        )
        row = await cur.fetchone()
    return (row[0], int(row[1])) if row else (None, 0)


async def ingest(
    mode: Literal["preview", "run"],
    *,
    database: Any,
    pool: AsyncConnectionPool | None,
    index: SearchIndex | None,
    request_id: str,
    role: str,
    directory: Path = DOCUMENTS_DIR,
) -> IngestionReport:
    """A preview, or the run. `database` is the one the service chose at startup (its
    `url` and `summary`), or None when it runs without one."""
    started = time.perf_counter()
    corpus = await asyncio.to_thread(read_corpus, directory)
    stored = await _stored(pool)
    # The store is only named here: connecting to Astra DB is a request, and a preview
    # has nothing to ask it.
    in_memory = store_name() == InMemoryVectorStore.name
    embedder = embedder_from_environment()
    stores = (
        getattr(database, "summary", "no database (this service runs without one)"),
        store_name(),
        embedder.name,
    )
    if mode == "preview":
        return describe(corpus, mode, stored, stores, (time.perf_counter() - started) * 1000)
    if database is None or pool is None:
        raise NoDatabase("This service runs without a database, so nothing can be stored.")
    audit = {
        "event": "corpus_ingested",
        "request_id": request_id,
        "actor_role": role,
        "detail": json.dumps(
            {"corpus_version": corpus.version, "chunks": len(corpus.chunks), "replaced": stored[1]}
        ),
    }
    written = await asyncio.to_thread(
        write_chunks, database.url, corpus.version, corpus.chunks, audit
    )
    vectors_done = True
    try:
        if in_memory:
            vectors = f"{written} vectors rebuilt in memory with {embedder.name}"
        else:
            store = await asyncio.to_thread(store_from_environment)
            texts = [f"{c.section_title}: {c.text}" for c in corpus.chunks]
            made = await asyncio.to_thread(embedder.embed, texts)
            records = [
                VectorRecord(c.chunk_id, v, c.doc_id, c.section, corpus.version)
                for c, v in zip(corpus.chunks, made, strict=True)
            ]
            await asyncio.to_thread(store.upsert, records)
            vectors = f"{len(records)} vectors written to {store.name} with {embedder.name}"
    except (httpx.HTTPError, VectorStoreUnavailable) as exc:
        vectors_done = False
        vectors = (
            f"The vectors were not written ({type(exc).__name__}). The text is stored; run it"
            " again when the vector store answers"
        )
    if index is not None:
        # The service's own index is built again from what is stored now.
        index.forget()
        await index.warm()
        vectors = f"{vectors}. Search index: {index.status}"
    return describe(
        corpus,
        mode,
        stored,
        stores,
        (time.perf_counter() - started) * 1000,
        written=written,
        vectors=vectors,
        vectors_done=vectors_done,
    )
