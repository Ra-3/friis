"""Uploaded policy documents (ADR-018): from a PDF's bytes to passages every search reads.

`read_in_child` hands a PDF to a child process and takes back its passages
(retrieval/upload_reader.py says why a child). The document screener, A9, then decides
what of them is kept (retrieval/screening.py, ADR-019). The rest of this module, below,
is what the API calls: store an upload, share one, remove one.
"""

import asyncio
import hashlib
import json
import logging
import os
import re
import sys
from asyncio.subprocess import DEVNULL, PIPE
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from friis.llm.client import LLMClient
from friis.retrieval.screening import UNNAMED, Screened, Screening, UploadRefused, screen
from friis.retrieval.search import HybridRetriever
from friis.retrieval.upload_reader import (
    CODES,
    MAX_CHARS,
    MAX_CHUNKS,
    MAX_PAGES,
    TITLE_CHARS,
    Passage,
    Reading,
    Unreadable,
    clean,
)
from friis.retrieval.vector_store import VectorRecord, VectorStoreUnavailable

log = logging.getLogger("friis.uploads")

# The reader, as a command. Its own module limits its processor time and memory.
READER = [sys.executable, "-m", "friis.retrieval.upload_reader"]
WALL_S = 30.0  # the clock the parent holds the child to
_reading = False  # one upload is read at a time, so uploads cannot starve the questions
WAIT_S = 90.0  # how long an upload waits for its turn: five people with five files each
LOOK_S = 0.1  # how often it looks whether its turn has come
# A passage's ID after its document's: ":p3", ":p3b:clause:12", ":p3:row:1". The page is
# the reader's own count, and the word says which kind of passage it is.
_PASSAGE_ID = re.compile(r":(p([1-9][0-9]?)[b-z]?)(?::(clause|row):[1-9][0-9]{0,2})?")
_KIND_OF = {None: "section", "clause": "clause", "row": "table_row"}


def _bare_environment() -> dict[str, str]:
    """What the child is given: where programs are, and nothing else. No key of the
    service reaches the process that opens a stranger's file."""
    return {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}


async def _turn() -> None:
    """Wait until no other upload is being read. Between the last look and the caller's own
    mark nothing is awaited, so two cannot take one turn."""
    clock = asyncio.get_running_loop().time
    until = clock() + WAIT_S
    while _reading:
        if clock() >= until:
            raise Unreadable("busy", "Another upload is being read. Try again in a moment.")
        await asyncio.sleep(LOOK_S)


async def read_in_child(data: bytes) -> Reading:
    """The passages of an uploaded PDF, read by a child process. Raises Unreadable: for
    the reader's own refusals, and for a child that took too long, died or said nonsense."""
    global _reading  # noqa: PLW0603 - one flag, on the one event loop
    await _turn()
    _reading = True
    try:
        child = await asyncio.create_subprocess_exec(
            *READER, stdin=PIPE, stdout=PIPE, stderr=DEVNULL, env=_bare_environment()
        )
        try:
            out, _ = await asyncio.wait_for(child.communicate(data), WALL_S)
        except TimeoutError:
            raise Unreadable(
                "took_too_long",
                "FRIIS stopped reading this PDF: it took longer than a PDF of its size should.",
            ) from None
        finally:
            if child.returncode is None:  # still running: out of time, or the caller left
                child.kill()
                await child.wait()
    finally:
        _reading = False
    try:
        if child.returncode != 0:
            raise ValueError(f"the reader ended with {child.returncode}")
        reply = json.loads(out)
        if refused := reply.get("refused"):
            if refused["code"] not in CODES:
                raise ValueError("a refusal the reader does not have")
            raise Unreadable(refused["code"], clean(str(refused["says"]))[:300])
        return _held_to_the_limits(reply)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Unreadable("unreadable", "FRIIS could not read this PDF.") from None


def _held_to_the_limits(reply: dict[str, Any]) -> Reading:
    """The child's reply as a reading, held to the reader's own limits. The parent stores
    nothing it has not checked: more than the limits allow, an ID that is none or a kind
    FRIIS does not store raises ValueError, whatever made the child say it. What hides
    text is taken out here as well, so nothing stored depends on the child having done it."""
    pages, rows = reply["pages"], reply["passages"]
    if type(pages) is not int or not 1 <= pages <= MAX_PAGES:
        raise ValueError("pages")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_CHUNKS:
        raise ValueError("passages")
    passages: list[Passage] = []
    for tail, section, title, page, kind, text, parent in rows:
        found = _PASSAGE_ID.fullmatch(tail) if isinstance(tail, str) else None
        title = clean(title) if isinstance(title, str) else title
        text = clean(text) if isinstance(text, str) else ""
        if (
            found is None
            or section != found.group(1)
            or type(page) is not int
            or page != int(found.group(2))
            or page > pages
            or kind != _KIND_OF[found.group(3)]
            or not (title is None or (isinstance(title, str) and 0 < len(title) <= TITLE_CHARS))
            or not 0 < len(text) <= MAX_CHARS
            or parent not in ((None,) if kind == "section" else (None, f":{section}"))
        ):
            raise ValueError("a passage the reader would not have made")
        passages.append(Passage(tail, section, title, page, kind, text, parent))
    tails = [p.tail for p in passages]
    sections = {p.tail for p in passages if p.kind == "section"}
    orphaned = any(p.parent and p.parent not in sections for p in passages)
    if len(set(tails)) != len(tails) or orphaned:
        raise ValueError("an ID twice, or a passage under a section that is not there")
    return Reading(pages, passages)


# ---- Storing, sharing and removing an upload ----------------------------------------------
#
# PostgreSQL holds an upload's passages beside the shipped documents' (document_chunks),
# and one row that says what the upload is (uploaded_documents, migration 0009). The
# vector store holds a vector for each passage. Each operation below writes the two in
# an order that can be repeated (ADR-018, decision 12), and each PostgreSQL write is one
# statement: the document, its passages and its audit row together, or none of them.

NAME_CHARS = 120
LAST_NUMBER = 999  # FRIIS-DOC-999: the last an upload can be given (migration 0009)
# An upload that loses its number to another that ended at the same moment is stored again
# with the next one, so many times: nothing of it has to be read or embedded again.
TRIES = 3
CHANGES = 100  # how many lines of the history are told at once; the newest first


@dataclass(frozen=True)
class Upload:
    """One uploaded document, as `uploaded_documents` holds it."""

    doc_id: str
    name: str
    sha256: str
    corpus_version: str
    pages: int
    chunks: int
    uploaded_by: str
    uploaded_role: str
    uploaded_at: datetime
    shared: bool
    shared_by: str | None
    shared_at: datetime | None
    # What the screener did before it was stored (migration 0010): counts and pages.
    screening: dict[str, Any]


# What is held already, as the statement below counts it: read first, so a file there is no
# room for is refused before it is read and embedded. What decides is still the statement.
_HELD = """
SELECT count(*) FILTER (WHERE uploaded_by = %(by)s) AS own, count(*) AS in_all,
       count(*) FILTER (WHERE sha256 = %(sha256)s AND uploaded_by = %(by)s) AS same_own,
       count(*) FILTER (WHERE sha256 = %(sha256)s AND shared) AS same_shared,
       (SELECT last FROM upload_numbers) AS seen
FROM uploaded_documents
"""
# One statement: the next number, the document, its passages and the audit row. The caps
# and the check for the same file are part of it, and a refused upload uses no number
# (upload_numbers is updated only when the document is stored). It always returns one
# row: what the person and the service held, and the document if it was stored.
#
# `seen` is the last number given, read with the counts. The number is taken only while
# it is still `seen`: two uploads that end at the same moment both count what was held
# before either was stored, and the second, which waits for the first to end, then finds
# the number moved and stores nothing. Without it the two pass a limit together.
_ADD = """
WITH held AS (
    SELECT count(*) FILTER (WHERE uploaded_by = %(by)s) AS own, count(*) AS in_all,
           count(*) FILTER (WHERE sha256 = %(sha256)s AND uploaded_by = %(by)s) AS same_own,
           count(*) FILTER (WHERE sha256 = %(sha256)s AND shared) AS same_shared,
           (SELECT last FROM upload_numbers) AS seen
    FROM uploaded_documents
), number AS (
    UPDATE upload_numbers SET last = last + 1
    WHERE last < 999 AND last = (SELECT seen FROM held) AND EXISTS (
        SELECT 1 FROM held
        WHERE own < %(each)s AND in_all < %(in_all)s AND same_own = 0
          AND (same_shared = 0 OR NOT %(shared)s))
    RETURNING last
), doc AS (
    INSERT INTO uploaded_documents
        (doc_id, name, sha256, corpus_version, pages, chunks, uploaded_by, uploaded_role,
         shared, shared_by, shared_at, screening)
    SELECT 'FRIIS-DOC-' || number.last, %(name)s, %(sha256)s, %(version)s, %(pages)s,
           %(chunks)s, %(by)s, %(role)s, %(shared)s,
           CASE WHEN %(shared)s THEN %(by)s END, CASE WHEN %(shared)s THEN now() END,
           %(screening)s
    FROM number
    RETURNING *
), passages AS (
    INSERT INTO document_chunks
        (chunk_id, corpus_version, doc_id, section, section_title, page, kind, parent_id,
         text, only_for)
    SELECT doc.doc_id || p.tail, doc.corpus_version, doc.doc_id, p.section, p.title, p.page,
           p.kind, doc.doc_id || p.parent, p.text,
           CASE WHEN doc.shared THEN NULL ELSE doc.uploaded_by END
    FROM doc, unnest(%(tails)s::text[], %(sections)s::text[], %(titles)s::text[],
                     %(pages_of)s::int[], %(kinds)s::text[], %(parents)s::text[],
                     %(texts)s::text[]) AS p(tail, section, title, page, kind, parent, text)
), audit AS (
    INSERT INTO audit_log (event, request_id, actor_role, detail)
    SELECT 'document_uploaded', %(request_id)s, %(role)s,
           jsonb_build_object('doc_id', doc_id, 'sha256', sha256, 'pages', pages,
                              'chunks', chunks, 'shared', shared,
                              'withheld', %(withheld)s::int, 'masked', %(masked)s::int)
    FROM doc
)
SELECT held.*, doc.* FROM held LEFT JOIN doc ON TRUE
"""
# Each statement below returns whole rows of `uploaded_documents` (`_upload` reads them by
# name), and is plain text: no statement here is put together from pieces.
_LIST = (
    "SELECT * FROM uploaded_documents"
    " WHERE (shared OR uploaded_by = %(reader)s OR %(all)s) ORDER BY doc_id"
)
_GET = (
    "SELECT * FROM uploaded_documents"
    " WHERE doc_id = %(doc_id)s AND (shared OR uploaded_by = %(reader)s OR %(all)s)"
)
# Every document a reader's questions search: the shipped ones and the uploads they may read.
_DOCUMENTS = """
SELECT c.doc_id, count(*)::int AS passages, max(c.page)::int AS pages,
       count(DISTINCT c.section)::int AS sections, (u.doc_id IS NOT NULL) AS uploaded,
       u.name, u.uploaded_by, u.uploaded_role, u.uploaded_at, coalesce(u.shared, TRUE) AS shared,
       u.shared_at, u.screening, max(c.ingested_at) AS ingested_at
FROM document_chunks c LEFT JOIN uploaded_documents u USING (doc_id)
WHERE (c.only_for IS NULL OR c.only_for = %(reader)s OR %(all)s)
  AND (%(doc_id)s::text IS NULL OR c.doc_id = %(doc_id)s)
GROUP BY c.doc_id, u.doc_id ORDER BY c.doc_id
"""
_PASSAGES = """
SELECT c.chunk_id, c.section, c.section_title, c.page, c.kind, c.text
FROM document_chunks c
WHERE c.doc_id = %(doc_id)s AND (c.only_for IS NULL OR c.only_for = %(reader)s OR %(all)s)
ORDER BY c.page, c.section, (c.kind <> 'section'), length(c.chunk_id), c.chunk_id
"""
# Shared: the document, its passages and the audit row. The second SELECT reads the rows
# as they were before this statement, so it answers for a document that was shared
# already: sharing twice changes nothing and says so.
_SHARE = """
WITH doc AS (
    UPDATE uploaded_documents SET shared = TRUE, shared_by = %(by)s, shared_at = now()
    WHERE doc_id = %(doc_id)s AND NOT shared RETURNING *
), passages AS (
    UPDATE document_chunks SET only_for = NULL WHERE doc_id IN (SELECT doc_id FROM doc)
), audit AS (
    INSERT INTO audit_log (event, request_id, actor_role, detail)
    SELECT 'document_shared', %(request_id)s, %(role)s,
           jsonb_build_object('doc_id', doc_id, 'chunks', chunks, 'uploaded_role', uploaded_role)
    FROM doc
)
SELECT doc.*, TRUE AS changed FROM doc
UNION ALL
SELECT u.*, FALSE FROM uploaded_documents u WHERE u.doc_id = %(doc_id)s AND u.shared
"""
# Removed: the document, its passages and the audit row, and one line of what it was
# (removed_documents, migration 0011). `was_added` is false for an upload whose vectors
# could not be written: it was never in the corpus, so nothing of it is told as removed.
_REMOVE = """
WITH doc AS (
    DELETE FROM uploaded_documents
    WHERE doc_id = %(doc_id)s AND (%(any)s OR uploaded_by = %(by)s) RETURNING *
), passages AS (
    DELETE FROM document_chunks WHERE doc_id IN (SELECT doc_id FROM doc)
), line AS (
    INSERT INTO removed_documents
        (doc_id, name, pages, chunks, uploaded_by, uploaded_role, uploaded_at, shared, shared_at,
         removed_role)
    SELECT doc_id, name, pages, chunks, uploaded_by, uploaded_role, uploaded_at, shared, shared_at,
           %(role)s
    FROM doc WHERE %(was_added)s
), audit AS (
    INSERT INTO audit_log (event, request_id, actor_role, detail)
    SELECT 'document_removed', %(request_id)s, %(role)s,
           jsonb_build_object('doc_id', doc_id, 'chunks', chunks, 'why', %(why)s::text)
    FROM doc
)
SELECT * FROM doc
"""
# The uploads nobody has shared, the oldest first, with how long each is still kept
# (ADR-021). PostgreSQL's clock decides, as it wrote the time of the upload.
_PRIVATE = """
SELECT doc_id,
       extract(epoch FROM uploaded_at + make_interval(hours => %(hours)s) - now())::float AS left_s
FROM uploaded_documents WHERE NOT shared ORDER BY uploaded_at
"""
AUTOMATIC = "automatic"  # who removed it, in its line of the history and in the audit log
# The history (ADR-020): what was added, shared and removed, and when the shipped documents
# were last ingested. It is read from what is stored, so it is no second record to keep
# true: an upload's life is its own row while it is here, and its one line afterwards. A
# document that is not shared, or was not when it was removed, is told to its uploader and
# to a reviewer who may act, and to nobody else: its name is as private as its text.
#
# A share that came with the upload is not told twice. Who shared is not kept by role: a
# share is a reviewer's act (Risk Manager, Compliance Officer, CIO).
_CHANGES = """
WITH life AS (
    SELECT doc_id, name, pages, chunks, uploaded_by, uploaded_role, uploaded_at, shared, shared_at,
           NULL::varchar AS removed_role, NULL::timestamptz AS removed_at
    FROM uploaded_documents
    UNION ALL
    SELECT doc_id, name, pages, chunks, uploaded_by, uploaded_role, uploaded_at, shared, shared_at,
           removed_role, removed_at
    FROM removed_documents
), readable AS (
    SELECT * FROM life WHERE shared OR uploaded_by = %(reader)s OR %(all)s
), changes AS (
    SELECT 'added' AS change, uploaded_at AS at, doc_id, name, uploaded_role AS role, shared,
           1 AS documents, pages::int AS pages, chunks::int AS passages
    FROM readable
    UNION ALL
    SELECT 'shared', shared_at, doc_id, name, NULL, shared, 1, pages, chunks
    FROM readable WHERE shared_at > uploaded_at
    UNION ALL
    SELECT 'removed', removed_at, doc_id, name, removed_role, shared, 1, pages, chunks
    FROM readable WHERE removed_at IS NOT NULL
    UNION ALL
    SELECT 'ingested', max(ingested_at), NULL, NULL, NULL, TRUE, count(DISTINCT doc_id)::int, NULL,
           count(*)::int
    FROM document_chunks WHERE doc_id < 'FRIIS-DOC-100' HAVING max(ingested_at) IS NOT NULL
)
SELECT *, (count(*) OVER ())::int AS total FROM changes
ORDER BY at DESC, doc_id DESC NULLS LAST, change LIMIT %(most)s
"""


def file_name(raw: str) -> str:
    """A file's name as it is stored and shown: its last part, with no hidden character,
    at most NAME_CHARS. A name is whatever its sender typed, so it is data like the rest."""
    last = re.split(r"[\\/]", raw)[-1]
    name = clean(last)[:NAME_CHARS].strip()
    return name if re.search(r"[A-Za-z0-9]", name) else UNNAMED


async def _one(
    pool: AsyncConnectionPool, sql: str, values: dict[str, Any]
) -> dict[str, Any] | None:
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(sql, values)
        return await cur.fetchone()


def _upload(row: dict[str, Any]) -> Upload:
    return Upload(**{name: row[name] for name in Upload.__dataclass_fields__})


def _no_room(
    held: dict[str, Any], *, each: int, in_all: int, private: bool
) -> UploadRefused | None:
    """Why what is held already leaves no room for this file; None when there is room."""
    if held["same_own"]:
        return _already_yours()
    if held["same_shared"] and not private:
        return _already_shared()
    if held["own"] >= each:
        return UploadRefused(
            "too_many_yours",
            f"You hold {held['own']} uploaded documents, which is the most one person may."
            " Remove one first.",
        )
    if held["in_all"] >= in_all:
        return UploadRefused(
            "too_many",
            f"The service holds {held['in_all']} uploaded documents, which is its limit.",
        )
    if held["seen"] >= LAST_NUMBER:
        return UploadRefused(
            "too_many", "FRIIS has given out every document number it has for uploads."
        )
    return None


def _already_yours() -> UploadRefused:
    return UploadRefused("already_yours", "You have already uploaded this file.")


def _already_shared() -> UploadRefused:
    return UploadRefused("already_shared", "This document is already in the corpus.")


async def _read_and_screened(
    data: bytes,
    raw_name: str,
    *,
    by: str,
    private: bool,
    pool: AsyncConnectionPool,
    retriever: HybridRetriever,
    each: int,
    in_all: int,
    llm: LLMClient | None,
    check: bool,
) -> tuple[str, int, Screened]:
    """The way into FRIIS that a check and an upload share: the file's hash, its pages, and
    what the screener keeps of it. Nothing is written. Raises as `store_upload` says."""
    if b"%PDF-" not in data[:1024]:
        # Plainly no PDF: refused here, so no process is started for it.
        raise Unreadable("not_a_pdf", "The file is not a PDF.")
    digest = hashlib.sha256(data).hexdigest()
    held = await _one(pool, _HELD, {"by": by, "sha256": digest})
    if held is not None:  # always: counts are one row
        refused = _no_room(held, each=each, in_all=in_all, private=private)
        if refused is not None:
            raise refused
    reading = await read_in_child(data)
    # A9 (ADR-019): orders taken out, personal data and keys masked, the text embedded
    # as it will be stored, and the document measured against the shipped ones. It
    # raises for a document that is not kept; nothing has been written by then.
    screened = await screen(
        file_name(raw_name),
        reading.passages,
        embedder=retriever.embedder,
        store=retriever.store,
        llm=llm,
        check=check,
    )
    return digest, reading.pages, screened


@dataclass(frozen=True)
class Checked:
    """What an upload of a file would keep of it."""

    name: str
    pages: int
    passages: int
    report: Screening


async def check_upload(
    data: bytes,
    raw_name: str,
    *,
    by: str,
    private: bool,
    pool: AsyncConnectionPool,
    retriever: HybridRetriever,
    each: int,
    in_all: int,
    llm: LLMClient | None = None,
) -> Checked:
    """What `store_upload` would do with this file, and nothing stored (ADR-021). Raises
    what it would raise. It reads the file and asks the screener, as an upload does, so a
    file that passes is refused later only for what has changed since: another upload
    took the last place, or the model judged a document between the two lines otherwise."""
    _, pages, screened = await _read_and_screened(
        data,
        raw_name,
        by=by,
        private=private,
        pool=pool,
        retriever=retriever,
        each=each,
        in_all=in_all,
        llm=llm,
        check=True,
    )
    return Checked(screened.name[:NAME_CHARS], pages, len(screened.passages), screened.report)


async def store_upload(
    data: bytes,
    raw_name: str,
    *,
    by: str,
    role: str,
    private: bool,
    pool: AsyncConnectionPool,
    retriever: HybridRetriever,
    request_id: str,
    each: int,
    in_all: int,
    llm: LLMClient | None = None,
) -> Upload:
    """Read, screen, store. `private`: only `by`'s own questions read it, until a
    reviewer shares it. `llm`: the model the screener asks where its measure does not
    settle a document's subject. Raises Unreadable for a file FRIIS will not read,
    UploadRefused for one it will not keep, and VectorStoreUnavailable when the vectors
    cannot be measured or written, in which case nothing is kept."""
    digest, pages, screened = await _read_and_screened(
        data,
        raw_name,
        by=by,
        private=private,
        pool=pool,
        retriever=retriever,
        each=each,
        in_all=in_all,
        llm=llm,
        check=False,
    )
    name = screened.name[:NAME_CHARS]  # a mask can be longer than what it stands for
    passages, vectors, report = screened.passages, screened.vectors, screened.report
    # A document that addressed the assistant is never shared at once, whoever uploaded
    # it: it is its uploader's alone until a reviewer has read what is left and shares it.
    private = private or bool(report.withheld_pages)

    values: dict[str, Any] = {
        "by": by,
        "role": role,
        "name": name,
        "sha256": digest,
        "version": f"upload-{digest[:12]}",
        "pages": pages,
        "chunks": len(passages),
        "shared": not private,
        "each": each,
        "in_all": in_all,
        "request_id": request_id,
        "tails": [p.tail for p in passages],
        "sections": [p.section for p in passages],
        "titles": [p.title for p in passages],
        "pages_of": [p.page for p in passages],
        "kinds": [p.kind for p in passages],
        "parents": [p.parent for p in passages],
        "texts": [p.text for p in passages],
        "screening": Jsonb(report.as_json()),
        "withheld": screened.taken_out,
        "masked": sum(report.masked.values()),
    }
    row: dict[str, Any] | None = None
    for _ in range(TRIES):
        try:
            row = await _one(pool, _ADD, values)
        except errors.UniqueViolation as taken:
            # Two uploads of the same file at the same moment: the index decides.
            own = taken.diag.constraint_name == "uploaded_documents_own_file_idx"
            raise (_already_yours() if own else _already_shared()) from None
        if row is None or row["doc_id"] is not None:
            break
        refused = _no_room(row, each=each, in_all=in_all, private=private)
        if refused is not None:
            raise refused
        # There was room when this upload counted, and another was stored before it: it
        # counts again.
    if row is None or row["doc_id"] is None:
        raise UploadRefused(
            "busy", "Another upload was stored at the same moment. Try again in a moment."
        )
    stored = _upload(row)
    records = [
        VectorRecord(
            f"{stored.doc_id}{p.tail}",
            vector,
            stored.doc_id,
            p.section,
            stored.corpus_version,
            uploaded=True,
            only_for=None if stored.shared else stored.uploaded_by,
        )
        for p, vector in zip(passages, vectors, strict=True)
    ]
    try:
        await asyncio.to_thread(retriever.store.upsert, records)
    except Exception:
        # The vectors were not all written: a document only the keyword search finds
        # would be half an upload. Those that were written are taken out again, because a
        # vector with no passage behind it stays in every search's candidates and can
        # take a real clause's place. Where the store no longer answers, the log names
        # the document, so its vectors can be removed by hand.
        try:
            await asyncio.to_thread(retriever.store.delete_document, stored.doc_id)
        except VectorStoreUnavailable:
            log.warning(
                "vectors of an upload that was not kept may remain",
                extra={"doc_id": stored.doc_id},
            )
        # Its rows are removed again, and the audit log says why.
        await _one(
            pool,
            _REMOVE,
            {
                "doc_id": stored.doc_id,
                "any": True,
                "by": by,
                "role": role,
                "request_id": request_id,
                "why": "its vectors could not be written",
                "was_added": False,
            },
        )
        raise
    return stored


async def uploads_for(
    pool: AsyncConnectionPool, reader: str | None, everything: bool
) -> list[Upload]:
    """The uploads a reader may read; all of them for a reviewer who may act."""
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(
            _LIST, {"reader": reader, "all": everything}
        )
        return [_upload(row) for row in await cur.fetchall()]


async def documents_for(
    pool: AsyncConnectionPool, reader: str | None, everything: bool, doc_id: str | None = None
) -> list[dict[str, Any]]:
    """Every document a reader's questions search, with how much of it is stored and,
    for an upload, what it is. One of them when `doc_id` names it."""
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(
            _DOCUMENTS, {"reader": reader, "all": everything, "doc_id": doc_id}
        )
        return list(await cur.fetchall())


async def passages_of(
    pool: AsyncConnectionPool, doc_id: str, reader: str | None, everything: bool
) -> list[dict[str, Any]]:
    """A document's passages, as an answer would quote them; none of a document the
    reader may not read."""
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(
            _PASSAGES, {"doc_id": doc_id, "reader": reader, "all": everything}
        )
        return list(await cur.fetchall())


async def changes_for(
    pool: AsyncConnectionPool, reader: str | None, everything: bool
) -> list[dict[str, Any]]:
    """What was added to the corpus, shared or removed, and when the shipped documents were
    last ingested: the newest `CHANGES` a reader may read, each with how many there are in
    all (`total`). Every one of them for a reviewer who may act."""
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(
            _CHANGES, {"reader": reader, "all": everything, "most": CHANGES}
        )
        return list(await cur.fetchall())


async def share_upload(
    doc_id: str,
    *,
    by: str,
    role: str,
    pool: AsyncConnectionPool,
    retriever: HybridRetriever,
    request_id: str,
) -> tuple[Upload, bool]:
    """Every question searches the document from now on. The rows first, then the
    vectors; the second of the pair says whether the vectors followed. Sharing a shared
    document changes nothing, so the call can be made again."""
    try:
        row = await _one(
            pool, _SHARE, {"doc_id": doc_id, "by": by, "role": role, "request_id": request_id}
        )
    except errors.UniqueViolation:
        raise UploadRefused(
            "already_shared", "The same file is already shared, as another document."
        ) from None
    if row is None:
        raise UploadRefused("no_such_document", "No uploaded document has this ID.")
    try:
        await asyncio.to_thread(retriever.store.share_document, doc_id)
    except VectorStoreUnavailable:
        return _upload(row), False
    return _upload(row), True


async def remove_expired(
    pool: AsyncConnectionPool, retriever: HybridRetriever, hours: int
) -> tuple[int, float | None]:
    """Remove every upload that was not shared within its hours (ADR-021), each as a person
    would: the vectors first, then the rows, with an audit row. Returns how many went, and
    in how many seconds the next is due: None when no private upload is held. Raises
    VectorStoreUnavailable when the vectors of one cannot be removed: it then stays whole,
    and is due again the next time."""
    async with pool.connection() as conn:
        cur = await conn.cursor(row_factory=dict_row).execute(_PRIVATE, {"hours": hours})
        held = list(await cur.fetchall())
    due = [row["doc_id"] for row in held if row["left_s"] <= 0]
    for doc_id in due:
        await asyncio.to_thread(retriever.store.delete_document, doc_id)
        await _one(
            pool,
            _REMOVE,
            {
                "doc_id": doc_id,
                "any": True,
                "by": AUTOMATIC,
                "role": AUTOMATIC,
                "request_id": AUTOMATIC,
                "why": f"not shared within {hours} hours",
                "was_added": True,
            },
        )
    later = [float(row["left_s"]) for row in held if row["left_s"] > 0]
    return len(due), min(later, default=None)


async def remove_upload(
    doc_id: str,
    *,
    by: str,
    role: str,
    anybodys: bool,
    pool: AsyncConnectionPool,
    retriever: HybridRetriever,
    request_id: str,
) -> Upload:
    """The vectors first, then the rows. `anybodys`: a reviewer who may act removes any
    upload; anybody else their own. Raises VectorStoreUnavailable when the vectors
    cannot be removed, in which case nothing is."""
    found = await _one(pool, _GET, {"doc_id": doc_id, "reader": by, "all": anybodys})
    if found is None or not (anybodys or found["uploaded_by"] == by):
        # Somebody else's, or none at all: the same answer, so an ID tells nothing.
        raise UploadRefused("no_such_document", "No uploaded document of yours has this ID.")
    await asyncio.to_thread(retriever.store.delete_document, doc_id)
    row = await _one(
        pool,
        _REMOVE,
        {
            "doc_id": doc_id,
            "any": anybodys,
            "by": by,
            "role": role,
            "request_id": request_id,
            "why": "removed by a reviewer"
            if found["uploaded_by"] != by
            else "removed by its uploader",
            "was_added": True,
        },
    )
    if row is None:  # removed by somebody else between the two statements
        raise UploadRefused("no_such_document", "No uploaded document of yours has this ID.")
    return _upload(row)
