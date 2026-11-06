"""Endpoints that are designed but not built yet (ADR-005, order of work).

Each one is in the contract so Swagger shows the whole API, and answers 501 Not
Implemented with problem JSON that names the step that builds it, so a client
learns plainly what is missing instead of guessing from a 404. Nothing is done
and nothing is stored. When a step lands, its route moves to its own router.
"""

from typing import NoReturn

from fastapi import APIRouter, HTTPException

from friis.api.errors import PROBLEM_RESPONSE

TAG = "to be completed"

router = APIRouter(tags=[TAG], responses={501: PROBLEM_RESPONSE})


def _to_be_completed(what: str, step: str) -> NoReturn:
    raise HTTPException(501, f"{what} is to be completed in {step}. Nothing was done.")


@router.post(
    "/auth/token",
    operation_id="issueToken",
    # 501 is the only answer, so it is the documented status (no 200 that never happens).
    status_code=501,
    response_model=None,
    response_description="Not Implemented",
    summary="To be completed (step 6): log in and get a JWT",
    description=(
        "Will exchange a username and password for a short-lived JWT carrying the "
        "caller's role, replacing the `X-FRIIS-Role` header (closes CR-06). Until then, "
        "choose a role with **Authorize**."
    ),
)
def issue_token() -> None:
    _to_be_completed("Login", "step 6 (users and JWT login)")


@router.get(
    "/threads/{thread_id}",
    operation_id="getThread",
    # 501 is the only answer, so it is the documented status (no 200 that never happens).
    status_code=501,
    response_model=None,
    response_description="Not Implemented",
    summary="To be completed (step 12): a conversation's history",
    description=(
        "Will return the turns of one conversation thread from the LangGraph "
        "checkpointer, for its owner and for reviewers."
    ),
)
def get_thread(thread_id: str) -> None:
    _to_be_completed("Conversation history", "step 12 (the agent graph)")


@router.post(
    "/ingestions",
    operation_id="startIngestion",
    # 501 is the only answer, so it is the documented status (no 200 that never happens).
    status_code=501,
    response_model=None,
    response_description="Not Implemented",
    summary="To be completed (step 9): re-ingest the policy PDFs",
    description=(
        "Will start an offline job that parses, chunks, embeds and indexes the seven "
        "FRIIS documents into pgvector (admin only); it needs the embedding model choice."
    ),
)
def start_ingestion() -> None:
    _to_be_completed("Document ingestion", "step 9 (RAG ingestion)")


@router.post(
    "/payments/webhook",
    operation_id="receivePaymentWebhook",
    # 501 is the only answer, so it is the documented status (no 200 that never happens).
    status_code=501,
    response_model=None,
    response_description="Not Implemented",
    summary="To be completed (step 7): payment provider webhook",
    description=(
        "Will receive the payment provider's signed notifications, verify the signature, "
        "record each event once and update the subscription behind the paywall. No card "
        "details are ever received or stored (ADR-005). The provider is still to be chosen."
    ),
)
def receive_payment_webhook() -> None:
    _to_be_completed("The payment webhook", "step 7 (subscriptions and payments)")
