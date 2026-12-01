"""What the three access calls do (ADR-016): answer Auth0's Action about a login, tell the
owner, and read or decide one request for the page an email's button opens.

The desk holds no state of its own. Who asked is in the store; what the owner may do is
proven by a link; and the only role it ever answers is the constant PROTECTED_ROLE.
"""

import hmac
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from friis.access import PROTECTED_ROLE, links
from friis.access.mail import LOGGED_IN_WITH, Mailer, asked_message, seated_message
from friis.access.store import AccessRequest, AccessStore, State

log = logging.getLogger("friis.access")

GOOGLE = "google-oauth2"  # how Auth0 names a login with Google: the one that may take a seat
EMAILS_AN_HOUR = 20  # a flood of sign-ups cannot flood the owner's inbox
Decision = Literal["approve", "deny"]
# What the owner may still do about an account, by where it stands.
CHOICES: dict[State, tuple[Decision, ...]] = {
    State.ASKED: ("approve", "deny"),
    State.SEATED: ("deny",),
    State.APPROVED: ("deny",),
    State.DENIED: ("approve",),
}


class NoSuchRequest(LookupError):
    """A link FRIIS signed, for an account FRIIS has no row of."""


class NoPlace(Exception):
    """Nobody more can be let in: `most` accounts are in already (ADR-021)."""

    def __init__(self, most: int) -> None:
        super().__init__(f"{most} visitors are in")
        self.most = most


@dataclass(frozen=True)
class Answer:
    """What Auth0's Action is told about a login."""

    # "unconfirmed": the address is not confirmed yet, so nothing was written.
    state: Literal["seated", "asked", "approved", "denied", "unconfirmed"]
    role: str | None  # PROTECTED_ROLE for an account that is in, and never anything else


@dataclass(frozen=True)
class View:
    """One request, as the page an email's button opens shows it."""

    email: str
    name: str
    logged_in_with: str
    state: str
    seat: int | None
    seats: int
    asked_at: datetime
    decided_at: datetime | None
    choices: tuple[Decision, ...]


def _now() -> datetime:
    return datetime.now(UTC)


class AccessDesk:
    def __init__(
        self,
        store: AccessStore,
        mailer: Mailer,
        *,
        action_key: str,
        link_key: str,
        public_url: str,
        owner_email: str,
        seats: int,
        most: int,
        now: Callable[[], datetime] = _now,
    ) -> None:
        self._store = store
        self._mailer = mailer
        self._action_key = action_key
        self._link_key = link_key
        self._public_url = public_url
        self._owner_email = owner_email
        self._seats = seats
        self._most = most
        self._now = now

    def key_matches(self, presented: str) -> bool:
        """Whether a caller holds the key FRIIS shares with Auth0's Action. Compared
        whole and in constant time, so the answer time tells a caller nothing."""
        return bool(presented) and hmac.compare_digest(
            presented.encode(), self._action_key.encode()
        )

    async def asked(
        self, subject: str, email: str, email_verified: bool, name: str, connection: str
    ) -> tuple[Answer, AccessRequest | None]:
        """Answer the Action about a login that has no role at Auth0.

        Returns the answer and, when the owner has not been told about this account
        yet, the row to tell them about: the caller sends that email after it has
        answered, so a slow mail service never slows a login.
        """
        if not email_verified:
            # Anybody can type anybody's address at sign-up. Until its holder has
            # confirmed it, the account takes no seat and causes no email.
            return Answer("unconfirmed", None), None
        row = await self._store.ask(
            subject,
            email,
            name,
            connection,
            seats=self._seats,
            may_seat=connection == GOOGLE,
            most=self._most,
        )
        answer = Answer(row.state.value, PROTECTED_ROLE if row.admitted else None)
        waiting_to_tell = row.notified_at is None and row.state in (State.SEATED, State.ASKED)
        return answer, row if waiting_to_tell else None

    async def notify(self, request: AccessRequest) -> bool:
        """Tell the owner about an account, once. True when the email left."""
        if not await self._store.mark_notified(request.subject, hourly=EMAILS_AN_HOUR):
            return False  # told already, or this hour's emails are used up
        token = links.sign(request.subject, self._link_key, self._now())
        link = f"{self._public_url}/access/#t={token}"
        if request.state == State.SEATED:
            message = seated_message(request, link, self._owner_email, self._seats)
        else:
            message = asked_message(request, link, self._owner_email)
        try:
            await self._mailer.send(message)
        except Exception as exc:  # whatever went wrong, a later login may try again
            await self._store.unmark_notified(request.subject)
            # The kind of fault only: no address, no name, no link.
            log.warning("the owner was not told of an access request: %s", type(exc).__name__)
            return False
        return True

    def _view(self, row: AccessRequest) -> View:
        return View(
            email=row.email,
            name=row.name,
            logged_in_with=LOGGED_IN_WITH.get(row.connection, row.connection),
            state=row.state.value,
            seat=row.seat,
            seats=self._seats,
            asked_at=row.asked_at,
            decided_at=row.decided_at,
            choices=CHOICES[row.state],
        )

    async def _named_by(self, token: str) -> AccessRequest:
        subject = links.read(token, self._link_key, self._now())
        row = await self._store.get(subject)
        if row is None:
            raise NoSuchRequest(subject)
        return row

    async def read(self, token: str) -> View:
        """The request a link is about. Raises BadLink, EndedLink or NoSuchRequest."""
        return self._view(await self._named_by(token))

    async def decide(self, token: str, decision: Decision) -> View:
        """Approve or deny the one account a link names. Pressing the same button
        twice changes nothing the second time. Raises NoPlace for an approval while as
        many visitors are in as may be."""
        row = await self._named_by(token)
        if decision not in CHOICES[row.state]:
            return self._view(row)  # already as asked: in, or refused
        wanted = State.APPROVED if decision == "approve" else State.DENIED
        decided = await self._store.decide(row.subject, wanted, most=self._most)
        if decided is None and wanted is State.APPROVED:
            raise NoPlace(self._most)
        return self._view(decided or row)
