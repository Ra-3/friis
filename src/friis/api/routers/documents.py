"""The documents a question searches, what was added to them or removed, and uploading one
(ADR-018, ADR-020, ADR-021).

Seven operations. Four read: the list of documents (the seven that ship with FRIIS and the
uploads the caller may read), one document's passages as an answer would quote them, the
PDF of a document that ships with FRIIS, and the history of what was added, shared and
removed. Three change something, and answer 501 unless uploads are switched on
(`FRIIS_UPLOADS=on`): upload a PDF, share an upload with every question, remove one.

Who may do what:

- **Upload:** anybody who has logged in, a visitor in a protected view included. An
  upload is private: only its uploader's questions read it until a reviewer shares it, and
  one that is not shared is removed by itself after a day. With login off nobody is known,
  so an upload is everybody's at once.
- **Share:** a reviewer who may act (Risk Manager, Compliance Officer, CIO; no visitor).
- **Remove:** the uploader, their own; a reviewer who may act, any.

A PDF arrives as the request's body, as bytes (`application/pdf`), with its name in a
header (`X-FRIIS-Document-Name`, percent-encoded), never in the address. The same call
with `check=true` says what an upload of the file would keep and stores nothing, which is
how the page checks up to five files before it ingests them together. FRIIS reads a PDF
in a child process with limits and keeps its passages, never the file. Before anything
is stored the document screener, A9, takes out every passage that gives its reader an
order, masks personal data and keys, and refuses a document that is not about what the
shipped documents are about (ADR-019). What it did is part of the document's record.
"""

import asyncio
import logging
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path as FilePath
from typing import Annotated, Any
from urllib.parse import unquote

import httpx
from fastapi import APIRouter, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse

from friis.api.deps import ActingReviewer, AppSettings, CallerDep, RequestId
from friis.api.errors import PROBLEM_RESPONSE
from friis.auth import Caller
from friis.retrieval.screening import UploadRefused
from friis.retrieval.search import HybridRetriever
from friis.retrieval.shipped import shipped_files
from friis.retrieval.upload_reader import MAX_BYTES, MAX_CHUNKS, MAX_PAGES, Unreadable
from friis.retrieval.uploads import (
    changes_for,
    check_upload,
    documents_for,
    passages_of,
    remove_upload,
    share_upload,
    store_upload,
)
from friis.retrieval.vector_store import VectorStoreUnavailable
from friis.schemas import (
    REVIEWER_ROLES,
    CorpusDocument,
    DocumentChange,
    DocumentChanges,
    DocumentCheck,
    DocumentList,
    DocumentPassage,
    DocumentScreening,
    DocumentText,
    SharedDocument,
    UploadLimits,
)
from friis.settings import Settings

log = logging.getLogger("friis.documents")
router = APIRouter(prefix="/documents", tags=["documents"], responses={403: PROBLEM_RESPONSE})
# The history has an address of its own: below `/documents/` every word is a document's ID.
changes_router = APIRouter(tags=["documents"], responses={403: PROBLEM_RESPONSE})

OFF = "Uploads are off here. FRIIS answers from the documents that ship with it."
# Where an upload's file name travels. Not in the address: a server's access log writes
# every address it is asked for, and a file's name is its owner's business.
NAME_HEADER = "X-FRIIS-Document-Name"
NOT_READY = "The search index is not ready. Try again in a moment."
NOT_KEPT = "The vector store did not answer, so nothing was kept. Try again in a moment."
NOT_CHECKED = (
    "The vector store did not answer, so the file could not be checked. Try again in a moment."
)
# The same words for an upload and for an ID no document has: they tell nothing about one.
NO_FILE = (
    "No policy document that ships with FRIIS has this ID. FRIIS keeps an uploaded"
    " document's passages, not its file."
)
DocId = Annotated[
    str,
    Path(pattern=r"^FRIIS-DOC-\d{3}$", description="A document's ID", examples=["FRIIS-DOC-101"]),
]
# What each refusal is, as a status: a file FRIIS will not read or will not keep (another
# subject, nothing left of it) is the sender's to change (422); one it cannot keep
# because of what is stored already is a conflict; one it could not check may be sent again.
_STATUS = {
    "too_large": 413,
    "busy": 503,
    "not_screened": 503,
    "already_yours": 409,
    "already_shared": 409,
    "too_many_yours": 409,
    "too_many": 409,
    "no_such_document": 404,
}


def _acts(caller: Caller) -> bool:
    """A reviewer who may act: share any upload, remove any, and read one that waits."""
    return caller.role in REVIEWER_ROLES and not caller.protected


def _uploader(caller: Caller) -> str:
    """Who an upload belongs to. With login off nobody is known, and the role stands in:
    tests and demos, where every caller is one of the four roles and nothing is private."""
    return caller.user_id or f"role:{caller.role.value}"


def _as(caller: Caller) -> str:
    """The role an upload and its audit rows are recorded under. A visitor in a protected
    view is a CIO who reads (ADR-016); the record says which of the two it was."""
    return f"{caller.role.value} (protected view)" if caller.protected else caller.role.value


def _private(caller: Caller) -> bool:
    """Whether an upload is its uploader's alone until a reviewer shares it: whoever has
    logged in (ADR-021). With login off nobody is known, and nothing can be somebody's."""
    return caller.user_id is not None


def _document(
    row: dict[str, Any], caller: Caller, files: dict[str, FilePath], settings: Settings
) -> CorpusDocument:
    """`files`: the PDFs that ship with FRIIS, which name the documents they are."""
    shipped = files.get(row["doc_id"])
    ends = row["uploaded"] and not row["shared"] and settings.uploads_keep_hours > 0
    return CorpusDocument(
        doc_id=row["doc_id"],
        name=shipped.name if shipped is not None and not row["uploaded"] else row["name"],
        uploaded=row["uploaded"],
        shared=row["shared"],
        yours=row["uploaded"] and row["uploaded_by"] == _uploader(caller),
        pages=row["pages"],
        sections=row["sections"],
        passages=row["passages"],
        uploaded_role=row["uploaded_role"],
        uploaded_at=row["uploaded_at"],
        shared_at=row["shared_at"],
        ingested_at=row["ingested_at"],
        # An upload stored before the screener existed has an empty record.
        screening=DocumentScreening(**row["screening"]) if row["screening"] else None,
        kept_until=row["uploaded_at"] + timedelta(hours=settings.uploads_keep_hours)
        if ends
        else None,
    )


def _refused(problem: Unreadable | UploadRefused) -> HTTPException:
    return HTTPException(_STATUS.get(problem.code, 422), problem.says)


def _switched_on(settings: Any) -> None:
    """Uploads are on, and so there is a database: the settings refuse one without the
    other when the service starts."""
    if settings.uploads != "on":
        raise HTTPException(501, OFF)


async def _retriever(request: Request) -> HybridRetriever:
    """The service's own search: an upload's vectors go where its searches read."""
    lazy = request.app.state.retriever
    found = await lazy.get() if lazy is not None else None
    if found is None:
        raise HTTPException(503, NOT_READY)
    return found  # type: ignore[no-any-return]


async def _one(request: Request, doc_id: str, caller: Caller) -> CorpusDocument:
    rows = await documents_for(request.app.state.db_pool, caller.user_id, _acts(caller), doc_id)
    if not rows:
        raise HTTPException(404, "No document you may read has this ID.")
    return _document(rows[0], caller, shipped_files(), request.app.state.settings)


@router.get(
    "",
    operation_id="listDocuments",
    summary="The documents a question searches: the shipped ones, and the uploads you may read",
    description=(
        "Every role. The seven documents that ship with FRIIS, every shared upload, and the "
        "caller's own uploads that are not shared yet. A reviewer who may act also sees the "
        "uploads that wait to be shared. `uploads` says whether uploading is switched on, "
        "and `limits` what an upload may be."
    ),
)
async def list_documents(
    request: Request, caller: CallerDep, settings: AppSettings
) -> DocumentList:
    pool = request.app.state.db_pool
    rows = [] if pool is None else await documents_for(pool, caller.user_id, _acts(caller))
    files = shipped_files()
    return DocumentList(
        uploads=settings.uploads,
        may_share=_acts(caller),
        limits=UploadLimits(
            megabytes=MAX_BYTES // (1024 * 1024),
            pages=MAX_PAGES,
            passages=MAX_CHUNKS,
            each=settings.uploads_each,
            keep_hours=settings.uploads_keep_hours,
        ),
        documents=[_document(row, caller, files, settings) for row in rows],
    )


@router.get(
    "/{doc_id}",
    operation_id="readDocument",
    summary="One document's passages, as an answer would quote them",
    description=(
        "Every role, for a document the caller's questions search. A reviewer who may act "
        "also reads an upload that waits to be shared, so sharing is never blind. 404 for a "
        "document that does not exist and for one the caller may not read: the two are told "
        "apart by nothing."
    ),
    responses={404: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE},
)
async def read_document(request: Request, doc_id: DocId, caller: CallerDep) -> DocumentText:
    pool = request.app.state.db_pool
    if pool is None:
        raise HTTPException(404, "No document you may read has this ID.")
    document = await _one(request, doc_id, caller)
    passages = await passages_of(pool, doc_id, caller.user_id, _acts(caller))
    return DocumentText(
        document=document, passages=[DocumentPassage(**passage) for passage in passages]
    )


@router.get(
    "/{doc_id}/file",
    operation_id="readDocumentFile",
    summary="The PDF of a policy document that ships with FRIIS",
    description=(
        "Every role. The file as it ships, for the page to show. Only a document that ships "
        "with FRIIS has one here: an uploaded document's file is never kept, so its ID and an "
        "ID no document has are both a 404, told apart by nothing."
    ),
    response_class=Response,
    responses={
        200: {
            "description": "The PDF's bytes",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        },
        404: PROBLEM_RESPONSE,
        422: PROBLEM_RESPONSE,
    },
)
async def read_document_file(doc_id: DocId, caller: CallerDep) -> Response:
    path = shipped_files().get(doc_id)
    if path is None:
        raise HTTPException(404, NO_FILE)
    return Response(
        await asyncio.to_thread(path.read_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{path.name}"',
            # It is shown inside a page: the browser may take it for nothing but a PDF.
            "X-Content-Type-Options": "nosniff",
        },
    )


@changes_router.get(
    "/document-changes",
    operation_id="listDocumentChanges",
    summary="What was added to the documents, shared or removed, and when they were ingested",
    description=(
        "Every role, newest first: each document that was added, shared or removed, with its "
        "PDF's name, when, and the role of whoever did it, and one line that says when the "
        "documents that ship with FRIIS were last ingested. A document that is not shared, or "
        "was not when it was removed, is told to its uploader and to a reviewer who may act, "
        "and to nobody else. Nobody is named. Told while uploads are off as well: what was "
        "added before stays added."
    ),
)
async def list_document_changes(request: Request, caller: CallerDep) -> DocumentChanges:
    pool = request.app.state.db_pool
    rows = [] if pool is None else await changes_for(pool, caller.user_id, _acts(caller))
    return DocumentChanges(
        changes=[
            DocumentChange(**{name: row[name] for name in DocumentChange.model_fields})
            for row in rows
        ],
        total=rows[0]["total"] if rows else 0,
    )


@router.post(
    "",
    operation_id="uploadDocument",
    status_code=201,
    response_model=CorpusDocument,
    summary="Upload a policy document: a PDF whose text joins what every question searches",
    description=(
        "Every role, and a visitor in a protected view. The body is the PDF's bytes "
        "(`application/pdf`), at most 5 MB, 40 pages and 400 passages; the file's name is "
        "the header `X-FRIIS-Document-Name`, percent-encoded. FRIIS reads it in a process of "
        "its own with limits on time and memory and takes its text only. The document "
        "screener (agent A9) then takes out every passage that gives its reader an order, "
        "masks personal data and keys with a fixed mark, and measures the document against "
        "the shipped ones: a document about another subject is refused (422), and so is one "
        "of which nothing is left. `screening` in the reply says what was done. The passages "
        "are embedded and stored beside the shipped documents'; the file itself is not kept. "
        "With login on an upload is private, whoever made it: only its uploader's questions "
        "read it until a reviewer shares it, and one that is not shared is removed by itself "
        "(`kept_until`). One upload is read at a time, and the others wait their turn. With "
        "`check=true` nothing is stored: the file is read and screened, and the reply (200) "
        "says what an upload of it would keep, or refuses it as an upload would. 503 when the "
        "document's subject could not be checked. 501 unless `FRIIS_UPLOADS=on`."
    ),
    responses={
        200: {"model": DocumentCheck, "description": "`check=true`: what an upload would keep"},
        409: PROBLEM_RESPONSE,
        413: PROBLEM_RESPONSE,
        415: PROBLEM_RESPONSE,
        422: PROBLEM_RESPONSE,
        501: PROBLEM_RESPONSE,
        503: PROBLEM_RESPONSE,
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload_document(
    request: Request,
    response: Response,
    caller: CallerDep,
    settings: AppSettings,
    request_id: RequestId,
    name: Annotated[
        str | None,
        Header(
            alias=NAME_HEADER,
            max_length=600,
            description=(
                "Required: the file's name, percent-encoded (UTF-8). It travels in a header"
                " and never in the address, because an address is written to access logs."
            ),
            examples=["Vendor%20Risk%20Policy.pdf"],
        ),
    ] = None,
    check: Annotated[
        bool, Query(description="Say what an upload of this file would keep; store nothing")
    ] = False,
) -> Any:
    _switched_on(settings)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/pdf":
        raise HTTPException(
            415, "Send the PDF's bytes as the body, with Content-Type application/pdf."
        )
    if not (name and unquote(name).strip()):
        raise HTTPException(422, f"Say the file's name in the {NAME_HEADER} header.")
    # The body is read in pieces and counted: a length a sender states is not trusted.
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > MAX_BYTES:
            raise HTTPException(413, f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    retriever = await _retriever(request)
    shared: dict[str, Any] = {
        "by": _uploader(caller),
        "private": _private(caller),
        "pool": request.app.state.db_pool,
        "retriever": retriever,
        "each": settings.uploads_each,
        "in_all": settings.uploads_in_all,
        "llm": request.app.state.llm,
    }
    try:
        if check:
            found = await check_upload(bytes(data), unquote(name), **shared)
            would_keep = DocumentCheck(
                name=found.name,
                pages=found.pages,
                passages=found.passages,
                screening=DocumentScreening(**asdict(found.report)),
            )
            return JSONResponse(would_keep.model_dump(mode="json"))
        stored = await store_upload(
            bytes(data), unquote(name), role=_as(caller), request_id=request_id, **shared
        )
    except (Unreadable, UploadRefused) as problem:
        log.info("upload refused: %s", problem.code)  # the kind only: no name, no text
        raise _refused(problem) from None
    except (VectorStoreUnavailable, httpx.HTTPError) as down:
        log.warning("upload not kept: %s", type(down).__name__)
        raise HTTPException(503, NOT_CHECKED if check else NOT_KEPT) from None
    log.info(
        "document uploaded",
        extra={"doc_id": stored.doc_id, "pages": stored.pages, "chunks": stored.chunks},
    )
    if not stored.shared:
        request.app.state.upload_stored.set()  # its time runs (remove_old_uploads)
    response.headers["Location"] = f"{request.url.path}/{stored.doc_id}"
    return await _one(request, stored.doc_id, caller)


@router.post(
    "/{doc_id}/share",
    operation_id="shareDocument",
    summary="Share an upload: every question searches it from now on",
    description=(
        "For a reviewer who may act (no visitor in a protected view). The upload's passages "
        "are opened to every reader, with an audit row that says who shared it. Sharing a "
        "shared document changes nothing, so the call can be made again: `vectors` is false "
        "when the vector store did not follow, and true once it has. 409 when the same file "
        "is shared already as another document. 501 unless `FRIIS_UPLOADS=on`."
    ),
    responses={
        404: PROBLEM_RESPONSE,
        409: PROBLEM_RESPONSE,
        422: PROBLEM_RESPONSE,
        501: PROBLEM_RESPONSE,
        503: PROBLEM_RESPONSE,
    },
)
async def share_document(
    request: Request,
    doc_id: DocId,
    role: ActingReviewer,
    caller: CallerDep,
    settings: AppSettings,
    request_id: RequestId,
) -> SharedDocument:
    _switched_on(settings)
    retriever = await _retriever(request)
    try:
        _, vectors = await share_upload(
            doc_id,
            by=_uploader(caller),
            role=role.value,
            pool=request.app.state.db_pool,
            retriever=retriever,
            request_id=request_id,
        )
    except UploadRefused as problem:
        raise _refused(problem) from None
    log.info("document shared", extra={"doc_id": doc_id, "vectors": vectors})
    return SharedDocument(document=await _one(request, doc_id, caller), vectors=vectors)


@router.delete(
    "/{doc_id}",
    operation_id="removeDocument",
    summary="Remove an upload: its passages and its vectors",
    description=(
        "The uploader removes their own; a reviewer who may act removes any. The vectors "
        "are removed first and then the passages, with an audit row, so a document is never "
        "left half removed: 503 when the vector store does not answer, and nothing is "
        "removed. A shipped document cannot be removed. 404 for an upload that is not the "
        "caller's to remove. 501 unless `FRIIS_UPLOADS=on`."
    ),
    responses={
        404: PROBLEM_RESPONSE,
        422: PROBLEM_RESPONSE,
        501: PROBLEM_RESPONSE,
        503: PROBLEM_RESPONSE,
    },
)
async def remove_document(
    request: Request,
    doc_id: DocId,
    caller: CallerDep,
    settings: AppSettings,
    request_id: RequestId,
) -> CorpusDocument:
    _switched_on(settings)
    retriever = await _retriever(request)
    try:
        removed = await remove_upload(
            doc_id,
            by=_uploader(caller),
            role=_as(caller),
            anybodys=_acts(caller),
            pool=request.app.state.db_pool,
            retriever=retriever,
            request_id=request_id,
        )
    except UploadRefused as problem:
        raise _refused(problem) from None
    except VectorStoreUnavailable:
        raise HTTPException(
            503, "The vector store did not answer, so nothing was removed."
        ) from None
    log.info("document removed", extra={"doc_id": doc_id})
    return CorpusDocument(
        doc_id=removed.doc_id,
        name=removed.name,
        uploaded=True,
        shared=removed.shared,
        yours=removed.uploaded_by == _uploader(caller),
        pages=removed.pages,
        sections=0,
        passages=removed.chunks,
        uploaded_role=removed.uploaded_role,
        uploaded_at=removed.uploaded_at,
        shared_at=removed.shared_at,
    )
