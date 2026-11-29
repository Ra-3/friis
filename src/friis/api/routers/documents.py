"""The documents a question searches, and uploading one (ADR-018).

Five operations. Two read: the list of documents (the seven that ship with FRIIS and the
uploads the caller may read), and one document's passages as an answer would quote
them. Three change something, and answer 501 unless uploads are switched on
(`FRIIS_UPLOADS=on`): upload a PDF, share an upload with every question, remove one.

Who may do what:

- **Upload:** anybody who has logged in, a visitor in a protected view included. A
  visitor's upload is private: only their own questions read it until a reviewer shares
  it. An upload by one of the four roles is shared at once.
- **Share:** a reviewer who may act (Risk Manager, Compliance Officer, CIO; no visitor).
- **Remove:** the uploader, their own; a reviewer who may act, any.

A PDF arrives as the request's body, as bytes (`application/pdf`), with its name in a
header (`X-FRIIS-Document-Name`, percent-encoded), never in the address. FRIIS reads it
in a child process with limits and keeps its passages, never the file. Before anything
is stored the document screener, A9, takes out every passage that gives its reader an
order, masks personal data and keys, and refuses a document that is not about what the
shipped documents are about (ADR-019). What it did is part of the document's record.
"""

import logging
from typing import Annotated, Any
from urllib.parse import unquote

import httpx
from fastapi import APIRouter, Header, HTTPException, Path, Request, Response

from friis.api.deps import ActingReviewer, AppSettings, CallerDep, RequestId
from friis.api.errors import PROBLEM_RESPONSE
from friis.auth import Caller
from friis.retrieval.screening import UploadRefused
from friis.retrieval.search import HybridRetriever
from friis.retrieval.upload_reader import MAX_BYTES, MAX_CHUNKS, MAX_PAGES, Unreadable
from friis.retrieval.uploads import (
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
    DocumentList,
    DocumentPassage,
    DocumentScreening,
    DocumentText,
    SharedDocument,
    UploadLimits,
)

log = logging.getLogger("friis.documents")
router = APIRouter(prefix="/documents", tags=["documents"], responses={403: PROBLEM_RESPONSE})

OFF = "Uploads are off here. FRIIS answers from the documents that ship with it."
# Where an upload's file name travels. Not in the address: a server's access log writes
# every address it is asked for, and a file's name is its owner's business.
NAME_HEADER = "X-FRIIS-Document-Name"
NOT_READY = "The search index is not ready. Try again in a moment."
NOT_KEPT = "The vector store did not answer, so nothing was kept. Try again in a moment."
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


def _document(row: dict[str, Any], caller: Caller) -> CorpusDocument:
    return CorpusDocument(
        doc_id=row["doc_id"],
        name=row["name"],
        uploaded=row["uploaded"],
        shared=row["shared"],
        yours=row["uploaded"] and row["uploaded_by"] == _uploader(caller),
        pages=row["pages"],
        sections=row["sections"],
        passages=row["passages"],
        uploaded_role=row["uploaded_role"],
        uploaded_at=row["uploaded_at"],
        shared_at=row["shared_at"],
        # An upload stored before the screener existed has an empty record.
        screening=DocumentScreening(**row["screening"]) if row["screening"] else None,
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
    return _document(rows[0], caller)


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
    return DocumentList(
        uploads=settings.uploads,
        may_share=_acts(caller),
        limits=UploadLimits(
            megabytes=MAX_BYTES // (1024 * 1024),
            pages=MAX_PAGES,
            passages=MAX_CHUNKS,
            each=settings.uploads_each,
        ),
        documents=[_document(row, caller) for row in rows],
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


@router.post(
    "",
    operation_id="uploadDocument",
    status_code=201,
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
        "An upload by one of the four roles is shared with every question at once, unless a "
        "passage was taken out of it: then, like a visitor's, it is private (only its "
        "uploader's questions read it) until a reviewer shares it. 503 when the document's "
        "subject could not be checked. 501 unless `FRIIS_UPLOADS=on`."
    ),
    responses={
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
) -> CorpusDocument:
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
    try:
        stored = await store_upload(
            bytes(data),
            unquote(name),
            by=_uploader(caller),
            role=_as(caller),
            private=caller.protected,
            pool=request.app.state.db_pool,
            retriever=retriever,
            request_id=request_id,
            each=settings.uploads_each,
            in_all=settings.uploads_in_all,
            llm=request.app.state.llm,
        )
    except (Unreadable, UploadRefused) as problem:
        log.info("upload refused: %s", problem.code)  # the kind only: no name, no text
        raise _refused(problem) from None
    except (VectorStoreUnavailable, httpx.HTTPError) as down:
        log.warning("upload not kept: %s", type(down).__name__)
        raise HTTPException(503, NOT_KEPT) from None
    log.info(
        "document uploaded",
        extra={"doc_id": stored.doc_id, "pages": stored.pages, "chunks": stored.chunks},
    )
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
