"""How a new account gets in when approval by email is on (ADR-016): the question
Auth0's Action asks at login, and the two calls of the page an email's button opens.

None of the three is behind FRIIS's login. The first is proven by the key FRIIS shares
with the Action; the other two by the signed link of one account. Switched off
(FRIIS_ACCESS_APPROVAL=dashboard, the default), each answers 501 and says so.
"""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from friis.access.desk import AccessDesk, NoPlace, NoSuchRequest, View
from friis.access.links import BadLink, EndedLink
from friis.api import examples
from friis.api.errors import PROBLEM_RESPONSE
from friis.schemas import (
    AccessAnswer,
    AccessDecision,
    AccessLink,
    AccessQuestion,
    AccessRequestView,
)

router = APIRouter(prefix="/access-requests", tags=["login"], responses={501: PROBLEM_RESPONSE})
NAME_KEPT = 120  # characters of a name FRIIS stores (access_requests.name)
OFF = (
    "Approval by email is off here (FRIIS_ACCESS_APPROVAL=dashboard): the owner gives a "
    "new account its role in the Auth0 dashboard."
)
ACTION_KEY = HTTPBearer(
    scheme_name="ActionKey",
    description=(
        "The key FRIIS shares with Auth0's post-login Action (FRIIS_ACCESS_ACTION_KEY). "
        "It can ask about a login and nothing else."
    ),
    auto_error=False,
)


def get_desk(request: Request) -> AccessDesk:
    desk: AccessDesk | None = request.app.state.access
    if desk is None:
        raise HTTPException(501, OFF)
    return desk


Desk = Annotated[AccessDesk, Depends(get_desk)]


def for_the_action(
    desk: Desk, key: Annotated[HTTPAuthorizationCredentials | None, Security(ACTION_KEY)]
) -> AccessDesk:
    """The desk, for the holder of the Action's key only. A dependency, so the key is
    checked before the body is read: a caller without it learns nothing from a 422."""
    if key is None or not desk.key_matches(key.credentials):
        raise HTTPException(
            401, "This call is for Auth0's Action, with its key.", {"WWW-Authenticate": "Bearer"}
        )
    return desk


def _shown(view: View) -> AccessRequestView:
    return AccessRequestView(
        email=view.email,
        name=view.name,
        logged_in_with=view.logged_in_with,
        state=view.state,
        seat=view.seat,
        seats=view.seats,
        asked_at=view.asked_at,
        decided_at=view.decided_at,
        choices=list(view.choices),
    )


def _refused(problem: Exception) -> HTTPException:
    """A link that does not hold, in words for the person who pressed it."""
    if isinstance(problem, EndedLink):
        return HTTPException(
            410,
            "This link has ended: a link lasts seven days. The account can still be given "
            "a role in the Auth0 dashboard.",
        )
    if isinstance(problem, NoSuchRequest):
        return HTTPException(404, "FRIIS has no request from the account this link names.")
    return HTTPException(404, "This is not a link FRIIS sent, or it was changed on the way.")


@router.post(
    "",
    operation_id="askAccess",
    summary="Auth0's Action asks about a login that has no role at Auth0",
    description=(
        "Called by Auth0's post-login Action, with the key the two share, for a login "
        "that has no role at Auth0. One of the first Google logins with a confirmed "
        "address takes an open seat and is `seated`; any later account is `asked`, and "
        "the owner is sent an email with Approve and Deny. The answer's `role` is "
        "`cio_protected` for an account that is in and null otherwise: the Action writes "
        "it into the token. No field of the request can name a role. An unconfirmed "
        "address is answered `unconfirmed`, and nothing is written."
    ),
    responses={**examples.ACCESS_ANSWERS, 401: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE},
)
async def ask_access(
    body: Annotated[AccessQuestion, Body(openapi_examples=examples.ACCESS_QUESTION)],
    desk: Annotated[AccessDesk, Depends(for_the_action)],
    background: BackgroundTasks,
) -> AccessAnswer:
    answer, to_tell = await desk.asked(
        body.subject,
        body.email,
        body.email_verified,
        body.name.strip()[:NAME_KEPT],
        body.connection,
    )
    if to_tell is not None:
        # After the answer has left: a slow mail service never slows a login.
        background.add_task(desk.notify, to_tell)
    return AccessAnswer(state=answer.state, role=answer.role)


@router.post(
    "/read",
    operation_id="readAccessRequest",
    summary="The account a link from one of FRIIS's emails is about",
    description=(
        "For the page an email's button opens. The token is what follows `#t=` in the "
        "link: it names one account and is signed by FRIIS. It is sent in the body, so it "
        "is in no log. A changed link answers 404, one older than seven days 410."
    ),
    responses={
        **examples.ACCESS_VIEWS,
        404: PROBLEM_RESPONSE,
        410: PROBLEM_RESPONSE,
        422: PROBLEM_RESPONSE,
    },
)
async def read_access_request(
    body: Annotated[AccessLink, Body(openapi_examples=examples.ACCESS_LINK)], desk: Desk
) -> AccessRequestView:
    try:
        return _shown(await desk.read(body.token))
    except (BadLink, NoSuchRequest) as problem:
        raise _refused(problem) from None


@router.post(
    "/decision",
    operation_id="decideAccessRequest",
    summary="Approve or deny the one account a link names",
    description=(
        "Approve lets the account in, at its next login, as a Chief Investment Officer in "
        "a protected view; no other role can be given here. Deny refuses it, or removes "
        "an account that was in. Pressing the same button twice changes nothing the "
        "second time, and within the link's seven days the decision may be changed. 409 for "
        "an approval while as many visitors are in as may be (`FRIIS_VISITORS_MAX`): "
        "removing one makes room."
    ),
    responses={
        **examples.ACCESS_DECIDED,
        404: PROBLEM_RESPONSE,
        409: PROBLEM_RESPONSE,
        410: PROBLEM_RESPONSE,
        422: PROBLEM_RESPONSE,
    },
)
async def decide_access_request(
    body: Annotated[AccessDecision, Body(openapi_examples=examples.ACCESS_DECISION)], desk: Desk
) -> AccessRequestView:
    try:
        return _shown(await desk.decide(body.token, body.decision))
    except (BadLink, NoSuchRequest) as problem:
        raise _refused(problem) from None
    except NoPlace as full:
        raise HTTPException(
            409,
            f"{full.most} visitors are in, which is the most FRIIS lets in. Remove one first:"
            " the button is in the email about that account.",
        ) from None
