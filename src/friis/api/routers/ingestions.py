"""Ingest the policy PDFs again, from the Admin screen (reviewers).

One operation with two modes. A preview runs the reading stages of the pipeline and says
what each did, so a person can see how a PDF becomes what an answer quotes; it writes
nothing. A run also replaces the stored chunks and their vectors, and leaves an audit
row that says who did it. The documents are the seven shipped with the service: nothing
is uploaded here.
"""

from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Request

from friis.api.deps import CallerDep, RequestId, ReviewerRole, refuse_protected
from friis.api.errors import PROBLEM_RESPONSE
from friis.retrieval.ingest import UnknownSign
from friis.retrieval.ingestion import NoDatabase, ingest
from friis.schemas import IngestionReport, IngestionRequest

router = APIRouter(prefix="/ingestions", tags=["admin"], responses={403: PROBLEM_RESPONSE})


@router.post(
    "",
    operation_id="startIngestion",
    summary="Read the policy PDFs again: a preview of each stage, or the run that stores them",
    description=(
        "For reviewers. `mode: preview` parses the seven PDFs as the ingest command does and "
        "returns each stage with what it did: the documents read, the table rows found, the "
        "chunks made, the signs read, and a clause and a table row as they would be stored. "
        "It writes nothing. `mode: run` also replaces the stored chunks in one transaction "
        "with an audit row, embeds them again and rebuilds the search index. Nothing is "
        "uploaded: the corpus is the seven documents shipped with the service. A visitor "
        "in a protected view may preview and may not run: 403, with the problem type "
        "`urn:friis:problem:protected-view`."
    ),
    responses={409: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE},
)
async def start_ingestion(
    request: Request,
    role: ReviewerRole,
    caller: CallerDep,
    request_id: RequestId,
    body: Annotated[IngestionRequest, Body()] = IngestionRequest(),  # noqa: B008
) -> IngestionReport:
    if body.mode == "run":
        refuse_protected(caller)  # a preview writes nothing; a run replaces what is stored
    state = request.app.state
    try:
        return await ingest(
            body.mode,
            database=state.database,
            pool=state.db_pool,
            index=state.retriever,
            request_id=request_id,
            role=role.value,
        )
    except NoDatabase as nowhere:
        raise HTTPException(409, str(nowhere)) from None
    except UnknownSign as unread:
        # A sign with no known reading: the documents must be looked at, never guessed.
        raise HTTPException(409, f"Ingestion stopped: {unread}") from None
