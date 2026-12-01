"""Open seats, approval by email and the protected view (ADR-016).

The first Google logins take a seat and are in at once; later ones wait, and the owner
approves or denies from an email. No test reaches Auth0 or a mail service: a stand-in
takes the messages, and the Action's question is asked as the Action asks it.
"""

import asyncio
import base64
import html
import json
import os
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import hypothesis
import psycopg
import pytest
import schemathesis
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_auth0 import ROLE_CLAIM, V1, bearer, token, verifier

from friis.access import PROTECTED_ROLE, links, mail
from friis.access.desk import AccessDesk, Answer, NoPlace, NoSuchRequest
from friis.access.store import (
    AccessRequest,
    AccessStore,
    InMemoryAccessStore,
    PostgresAccessStore,
    State,
)
from friis.api.app import create_app
from friis.auth.auth0 import NoRole
from friis.db.pool import make_pool
from friis.schemas import Role
from friis.settings import Settings

AUTH0: dict[str, Any] = {
    "auth_mode": "auth0",
    "auth0_domain": "friis-test.eu.auth0.com",
    "auth0_audience": "https://friis-api",
    "auth0_client_id": "spa-client-id-123",
}
ACTION_KEY = "action-key-" + "a" * 32
LINK_KEY = "link-key-" + "l" * 32
BY_EMAIL: dict[str, Any] = AUTH0 | {
    "ticket_store": "postgres",
    "access_approval": "email",
    "access_action_key": ACTION_KEY,
    "access_link_key": LINK_KEY,
    "public_url": "https://friis.example",
    "owner_email": "owner@example.com",
    "mail_api_key": "re_dummy_key",
}


def settings(**changes: Any) -> Settings:
    return Settings(_env_file=None, **(BY_EMAIL | changes))


# ---- The switch -------------------------------------------------------------------------


def test_approval_by_email_is_off_unless_it_is_asked_for():
    default = Settings(_env_file=None)
    assert (default.access_approval, default.open_seats) == ("dashboard", 5)
    # However they get in, no more than five visitors are in at once (ADR-021).
    assert default.visitors_max == 5
    for wrong in (0, 101):
        with pytest.raises(ValidationError, match="visitors_max"):
            Settings(_env_file=None, visitors_max=wrong)


def test_switched_on_with_everything_it_needs_the_service_starts():
    on = settings(public_url="https://friis.example/")
    assert on.access_approval == "email"
    assert on.public_url == "https://friis.example"  # links are built on it: no final slash


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"auth_mode": "header"}, "FRIIS_AUTH_MODE=auth0"),
        ({"ticket_store": "memory"}, "FRIIS_TICKET_STORE=postgres"),
        ({"access_action_key": None}, "FRIIS_ACCESS_ACTION_KEY"),
        ({"access_action_key": "short"}, "FRIIS_ACCESS_ACTION_KEY"),
        ({"access_link_key": "short"}, "FRIIS_ACCESS_LINK_KEY"),
        # One key for both would let a leak at Auth0 sign approval links.
        ({"access_link_key": ACTION_KEY}, "must not be the same key"),
        ({"public_url": None}, "FRIIS_PUBLIC_URL"),
        # A link in an email leads to the real site, over HTTPS (or to this machine).
        ({"public_url": "http://friis.example"}, "FRIIS_PUBLIC_URL"),
        ({"owner_email": None}, "FRIIS_OWNER_EMAIL"),
        ({"owner_email": "nobody"}, "FRIIS_OWNER_EMAIL"),
        ({"mail_api_key": None}, "FRIIS_MAIL_API_KEY"),
    ],
)
def test_switched_on_it_refuses_to_start_without_what_it_needs(change, said):
    with pytest.raises(ValidationError, match=said):
        settings(**change)


def test_this_machine_may_be_the_site_for_a_check_on_a_laptop():
    assert settings(public_url="http://localhost:8080").public_url == "http://localhost:8080"


# ---- The links in an email ----------------------------------------------------------------

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
GOOGLE = "google-oauth2|108234567890123456789"
PASSWORD = "auth0|6650a1b2c3"


def test_a_link_names_the_account_it_was_signed_for():
    token = links.sign(GOOGLE, LINK_KEY, NOW)
    assert links.read(token, LINK_KEY, NOW) == GOOGLE
    assert GOOGLE not in token  # the address bar shows no account ID in the clear
    assert re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token)  # safe after a "#"


def test_a_link_ends_after_seven_days():
    token = links.sign(GOOGLE, LINK_KEY, NOW)
    assert links.read(token, LINK_KEY, NOW + timedelta(days=7, seconds=-1)) == GOOGLE
    with pytest.raises(links.EndedLink):
        links.read(token, LINK_KEY, NOW + timedelta(days=7, seconds=1))


def _with_payload(token: str, **changes: Any) -> str:
    """The same signature over a payload somebody edited."""
    payload, signature = token.split(".")
    said = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    edited = base64.urlsafe_b64encode(json.dumps(said | changes).encode()).rstrip(b"=").decode()
    return f"{edited}.{signature}"


@pytest.mark.parametrize(
    ("forged", "why"),
    [
        (lambda t: links.sign(GOOGLE, "another-key-" + "x" * 32, NOW), "signed with another key"),
        (lambda t: _with_payload(t, s=PASSWORD), "names another account"),
        (lambda t: _with_payload(t, e=4102444800), "its end was moved"),
        (lambda t: t.split(".")[0], "has no signature"),
        (lambda t: t + ".extra", "has a third part"),
        (lambda t: t[:-2], "its signature was cut"),
        (lambda t: "", "empty"),
        (lambda t: "not a link", "not a link"),
        (lambda t: "é.é", "not base64"),
        (lambda t: "A" * 5000 + "." + "A" * 43, "far too long"),
    ],
)
def test_a_link_that_was_changed_or_was_signed_by_someone_else_is_refused(forged, why):
    with pytest.raises(links.BadLink):
        links.read(forged(links.sign(GOOGLE, LINK_KEY, NOW)), LINK_KEY, NOW)


def test_an_ended_link_with_a_forged_signature_is_bad_not_ended():
    """Only FRIIS's own signature earns the kinder answer."""
    stale = links.sign(GOOGLE, "another-key-" + "x" * 32, NOW - timedelta(days=30))
    with pytest.raises(links.BadLink) as refused:
        links.read(stale, LINK_KEY, NOW)
    assert not isinstance(refused.value, links.EndedLink)


# ---- The seats and the requests -------------------------------------------------------------


@pytest.fixture(params=["memory", "postgres"])
async def store(request: pytest.FixtureRequest) -> AsyncIterator[AccessStore]:
    """Both stores, held to the same tests: the one tests run on and the one FRIIS runs on."""
    if request.param == "memory":
        yield InMemoryAccessStore()
        return
    url: str = request.getfixturevalue("database_url")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("TRUNCATE access_requests")
    pool = make_pool(Settings(_env_file=None, database_url=url, db_pool_min=1, db_pool_max=10))
    await pool.open(wait=True)
    try:
        yield PostgresAccessStore(pool)
    finally:
        await pool.close()


def google(n: int) -> str:
    return f"google-oauth2|{n:021d}"


async def login(
    store: AccessStore, subject: str, *, seats: int = 5, may_seat: bool = True, most: int = 100
) -> AccessRequest:
    return await store.ask(
        subject,
        f"{subject[-3:]}@example.com",
        "A Visitor",
        "google-oauth2",
        seats=seats,
        may_seat=may_seat,
        most=most,
    )


@pytest.mark.anyio
async def test_the_first_five_logins_take_a_seat_each_and_the_sixth_asks(store: AccessStore):
    taken = [await login(store, google(n)) for n in range(1, 7)]
    assert [(r.state, r.seat) for r in taken[:5]] == [(State.SEATED, n) for n in range(1, 6)]
    assert (taken[5].state, taken[5].seat) == (State.ASKED, None)
    assert all(r.admitted for r in taken[:5]) and not taken[5].admitted


@pytest.mark.anyio
async def test_logging_in_again_changes_nothing(store: AccessStore):
    first = await login(store, google(1))
    for n in range(2, 7):
        await login(store, google(n))
    again = await login(store, google(1), seats=0, may_seat=False)
    assert again == first  # the same seat, asked at the same time
    assert await login(store, google(6)) == await store.get(google(6))  # still asking


@pytest.mark.anyio
async def test_a_seat_is_never_given_back(store: AccessStore):
    for n in range(1, 6):
        await login(store, google(n))
    removed = await store.decide(google(2), State.DENIED, most=100)
    assert removed is not None and (removed.state, removed.seat) == (State.DENIED, 2)
    assert removed.decided_at is not None and not removed.admitted
    # Removing a stranger opens no seat for the next one.
    assert (await login(store, google(6))).state == State.ASKED


@pytest.mark.anyio
async def test_an_account_that_may_not_take_a_seat_asks_while_seats_are_free(store: AccessStore):
    waits = await login(store, PASSWORD, may_seat=False)
    assert (waits.state, waits.seat) == (State.ASKED, None)
    assert (await login(store, google(1))).seat == 1  # and it used none up


@pytest.mark.anyio
async def test_with_no_open_seats_everybody_asks(store: AccessStore):
    assert (await login(store, google(1), seats=0)).state == State.ASKED


@pytest.mark.anyio
async def test_raising_the_number_opens_the_seats_after_the_ones_given(store: AccessStore):
    for n in range(1, 4):
        await login(store, google(n), seats=2)
    assert (await store.get(google(3))).state == State.ASKED  # type: ignore[union-attr]
    assert (await login(store, google(4), seats=3)).seat == 3


@pytest.mark.anyio
async def test_logins_at_the_same_moment_never_share_a_seat_or_make_a_sixth(store: AccessStore):
    taken = await asyncio.gather(*(login(store, google(n)) for n in range(1, 13)))
    seats = sorted(r.seat for r in taken if r.seat is not None)
    assert seats == [1, 2, 3, 4, 5]
    assert sum(r.state == State.ASKED for r in taken) == 7


@pytest.mark.anyio
async def test_the_owner_decides_and_may_change_their_mind(store: AccessStore):
    await login(store, PASSWORD, may_seat=False)
    approved = await store.decide(PASSWORD, State.APPROVED, most=100)
    assert approved is not None and approved.admitted and approved.decided_at is not None
    denied = await store.decide(PASSWORD, State.DENIED, most=100)
    assert denied is not None and not denied.admitted
    assert await store.decide("auth0|nobody", State.APPROVED, most=100) is None  # no such account
    assert await store.get("auth0|nobody") is None


@pytest.mark.anyio
async def test_no_more_visitors_are_in_than_the_cap_however_they_got_in(store: AccessStore):
    """The owner's word of Dec 1: "max hard cap on users is 5 only" (ADR-021)."""
    await login(store, PASSWORD, may_seat=False, most=3)
    for n in (1, 2):  # two seats taken, and one account approved: three are in
        assert (await login(store, google(n), most=3)).state == State.SEATED
    approved = await store.decide(PASSWORD, State.APPROVED, most=3)
    assert approved is not None and approved.admitted

    # Seats 3 to 5 were never given, and no login takes one; nor can the owner let one in.
    waits = await login(store, google(3), most=3)
    assert (waits.state, waits.seat) == (State.ASKED, None)
    assert await store.decide(google(3), State.APPROVED, most=3) is None
    assert (await store.get(google(3))).state == State.ASKED  # type: ignore[union-attr]
    # Refusing and removing need no place.
    assert (await store.decide(google(3), State.DENIED, most=3)) is not None

    # One is removed: the owner may let somebody else in, and again nobody after that.
    assert (await store.decide(google(1), State.DENIED, most=3)) is not None
    back = await store.decide(google(3), State.APPROVED, most=3)
    assert back is not None and back.admitted
    assert await store.decide(google(1), State.APPROVED, most=3) is None


@pytest.mark.anyio
async def test_an_account_is_marked_as_told_once_and_only_so_many_an_hour(store: AccessStore):
    for n in range(1, 4):
        await login(store, google(n), seats=0)
    assert await store.mark_notified(google(1), hourly=2) is True
    assert await store.mark_notified(google(1), hourly=2) is False  # one email an account
    assert await store.mark_notified(google(2), hourly=2) is True
    assert await store.mark_notified(google(3), hourly=2) is False  # the hour is full
    # The email did not leave: the mark comes off, and a later login may send it.
    await store.unmark_notified(google(2))
    assert await store.mark_notified(google(3), hourly=2) is True
    assert (await store.get(google(3))).notified_at is not None  # type: ignore[union-attr]


# ---- The emails ---------------------------------------------------------------------------

SITE = "https://friis.example"
OWNER = "owner@example.com"


def as_read(page: str) -> str:
    """An HTML message as a mail program reads it: a link's "&amp;" is "&" again."""
    return html.unescape(page)


def asking(**changes: Any) -> AccessRequest:
    row = AccessRequest(
        GOOGLE, "priya@example.com", "Priya Nair", "google-oauth2", State.ASKED, None, NOW
    )
    return replace(row, **changes)


def test_the_email_about_a_waiting_account_says_who_and_carries_both_buttons():
    message = mail.asked_message(asking(), f"{SITE}/access/#t=TOKEN", OWNER)
    assert message.to == OWNER
    assert message.subject == "FRIIS: priya@example.com asks to get in"
    for part in (message.text, as_read(message.html)):
        assert "Priya Nair" in part and "priya@example.com" in part and "Google" in part
        assert "Nov 28, 2026, 12:00 UTC" in part
        assert f"{SITE}/access/#t=TOKEN&do=approve" in part
        assert f"{SITE}/access/#t=TOKEN&do=deny" in part
        assert "protected view" in part and "seven days" in part


def test_the_email_about_a_seat_says_which_and_carries_one_button_to_remove():
    seated = asking(state=State.SEATED, seat=3)
    message = mail.seated_message(seated, f"{SITE}/access/#t=TOKEN", OWNER, seats=5)
    assert message.subject == "FRIIS: priya@example.com took seat 3 of 5"
    for part in (message.text, as_read(message.html)):
        assert f"{SITE}/access/#t=TOKEN&do=deny" in part and "do=approve" not in part


def test_what_an_account_holder_typed_reaches_the_email_escaped_and_cut_to_length():
    """A name is whatever its holder typed at Google or at sign-up."""
    typed = asking(
        name='<img src=x onerror="alert(1)"> \r\nBcc: thief@example.com ' + "x" * 300,
        email='a"><script>@example.com',
        connection="<b>saml</b>",
    )
    message = mail.asked_message(typed, f"{SITE}/access/#t=TOKEN", OWNER)
    assert "<img" not in message.html and "<script>" not in message.html
    assert "<b>saml" not in message.html
    assert "&lt;img src=x" in message.html
    assert "\r" not in message.subject and "\n" not in message.subject
    assert "x" * 100 not in message.html and "x" * 100 not in message.text


def test_an_account_that_did_not_log_in_with_google_is_described_as_it_logged_in():
    password = asking(connection="Username-Password-Authentication")
    assert "an email and a password" in mail.asked_message(password, "L", OWNER).text


def resend(handler: Any) -> mail.ResendMailer:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return mail.ResendMailer("re_secret_key", "FRIIS <onboarding@resend.dev>", client)


@pytest.mark.anyio
async def test_a_message_leaves_through_the_mail_service_with_its_key():
    sent: list[httpx.Request] = []

    def accept(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"id": "4ef2"})

    message = mail.asked_message(asking(), f"{SITE}/access/#t=TOKEN", OWNER)
    await resend(accept).send(message)
    [request] = sent
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["Authorization"] == "Bearer re_secret_key"
    assert json.loads(request.content) == {
        "from": "FRIIS <onboarding@resend.dev>",
        "to": [OWNER],
        "subject": message.subject,
        "text": message.text,
        "html": message.html,
    }


@pytest.mark.anyio
@pytest.mark.parametrize("status", [401, 403, 422, 429, 500])
async def test_a_refusal_by_the_mail_service_is_one_error_that_names_no_key(status: int):
    with pytest.raises(mail.MailFailed) as failed:
        await resend(lambda request: httpx.Response(status, json={"message": "no"})).send(
            mail.asked_message(asking(), "L", OWNER)
        )
    assert str(status) in str(failed.value) and "re_secret_key" not in str(failed.value)


@pytest.mark.anyio
async def test_a_mail_service_that_does_not_answer_is_the_same_error():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no answer", request=request)

    with pytest.raises(mail.MailFailed, match="ConnectTimeout"):
        await resend(down).send(mail.asked_message(asking(), "L", OWNER))


# ---- The desk: what the three calls do --------------------------------------------------------


class Outbox:
    """Stands in for the mail service: keeps what was sent, or refuses it."""

    def __init__(self) -> None:
        self.sent: list[mail.Message] = []
        self.down = False

    async def send(self, message: mail.Message) -> None:
        if self.down:
            raise mail.MailFailed("the mail service answered 500")
        self.sent.append(message)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def desk_of(outbox: Outbox, clock: Clock, seats: int = 5, most: int = 100) -> AccessDesk:
    return AccessDesk(
        InMemoryAccessStore(),
        outbox,
        action_key=ACTION_KEY,
        link_key=LINK_KEY,
        public_url=SITE,
        owner_email=OWNER,
        seats=seats,
        most=most,
        now=clock,
    )


async def arrives(
    desk: AccessDesk, subject: str, *, confirmed: bool = True, connection: str = "google-oauth2"
) -> Answer:
    """A login as Auth0's Action reports it, and the email FRIIS sends afterwards."""
    answer, due = await desk.asked(
        subject, f"visitor{subject[-2:]}@example.com", confirmed, "A Visitor", connection
    )
    if due is not None:
        await desk.notify(due)
    return answer


def link_in(message: mail.Message) -> str:
    """The token a message's buttons carry."""
    [token] = set(re.findall(r"/access/#t=([A-Za-z0-9_.-]+)&do=", message.text))
    return token


@pytest.mark.anyio
async def test_a_first_google_login_is_in_at_once_and_the_owner_is_told(outbox, clock):
    desk = desk_of(outbox, clock)
    assert await arrives(desk, google(1)) == Answer("seated", PROTECTED_ROLE)
    [told] = outbox.sent
    assert told.to == OWNER and "took seat 1 of 5" in told.subject
    assert links.read(link_in(told), LINK_KEY, NOW) == google(1)
    # The next login of the same account is answered the same, and nobody is told twice.
    assert await arrives(desk, google(1)) == Answer("seated", PROTECTED_ROLE)
    assert len(outbox.sent) == 1


@pytest.mark.anyio
async def test_the_sixth_waits_and_the_owner_gets_approve_and_deny(outbox, clock):
    desk = desk_of(outbox, clock)
    for n in range(1, 6):
        await arrives(desk, google(n))
    assert await arrives(desk, google(6)) == Answer("asked", None)
    asked = outbox.sent[-1]
    assert "asks to get in" in asked.subject and "do=approve" in asked.text


@pytest.mark.anyio
async def test_an_address_nobody_confirmed_gets_no_seat_no_row_and_no_email(outbox, clock):
    desk = desk_of(outbox, clock)
    assert await arrives(desk, google(1), confirmed=False) == Answer("unconfirmed", None)
    assert outbox.sent == []
    # It used no seat up: the next confirmed login takes the first.
    assert await arrives(desk, google(2)) == Answer("seated", PROTECTED_ROLE)
    assert "took seat 1 of 5" in outbox.sent[0].subject


@pytest.mark.anyio
async def test_only_a_google_login_takes_a_seat(outbox, clock):
    desk = desk_of(outbox, clock)
    assert await arrives(desk, PASSWORD, connection="auth0") == Answer("asked", None)
    assert "an email and a password" in outbox.sent[0].text


@pytest.mark.anyio
async def test_when_the_mail_service_is_down_the_login_is_answered_and_a_later_one_sends(
    outbox, clock, caplog
):
    desk = desk_of(outbox, clock, seats=0)
    outbox.down = True
    assert await arrives(desk, google(1)) == Answer("asked", None)  # answered all the same
    assert outbox.sent == [] and "was not told" in caplog.text
    assert LINK_KEY not in caplog.text and "visitor" not in caplog.text  # no key, no address
    outbox.down = False
    await arrives(desk, google(1))
    assert len(outbox.sent) == 1


@pytest.mark.anyio
async def test_the_page_reads_who_a_link_is_about_and_what_may_be_done(outbox, clock):
    desk = desk_of(outbox, clock, seats=1)
    await arrives(desk, google(1))
    await arrives(desk, google(2))
    seated = await desk.read(link_in(outbox.sent[0]))
    assert (seated.state, seated.seat, seated.seats, seated.choices) == ("seated", 1, 1, ("deny",))
    assert (seated.logged_in_with, seated.email) == ("Google", "visitor01@example.com")
    waiting = await desk.read(link_in(outbox.sent[1]))
    assert (waiting.state, waiting.choices) == ("asked", ("approve", "deny"))


@pytest.mark.anyio
async def test_approve_lets_the_account_in_at_its_next_login_and_deny_refuses_it(outbox, clock):
    desk = desk_of(outbox, clock, seats=0)
    await arrives(desk, google(1))
    await arrives(desk, google(2))
    first, second = (link_in(message) for message in outbox.sent)

    approved = await desk.decide(first, "approve")
    assert (approved.state, approved.choices) == ("approved", ("deny",))
    assert await arrives(desk, google(1)) == Answer("approved", PROTECTED_ROLE)

    denied = await desk.decide(second, "deny")
    assert (denied.state, denied.choices) == ("denied", ("approve",))
    assert await arrives(desk, google(2)) == Answer("denied", None)
    # One account's link decided that account and no other.
    assert (await desk.read(first)).state == "approved"
    assert len(outbox.sent) == 2  # a decision sends nothing


@pytest.mark.anyio
async def test_pressing_a_button_twice_is_harmless_and_a_mind_may_be_changed(outbox, clock):
    desk = desk_of(outbox, clock, seats=1)
    await arrives(desk, google(1))
    link = link_in(outbox.sent[0])
    # Approving somebody who is in already leaves them as they are: seated.
    assert (await desk.decide(link, "approve")).state == "seated"
    removed = await desk.decide(link, "deny")
    assert (removed.state, removed.seat) == ("denied", 1)  # the seat stays used
    first_decided = removed.decided_at
    assert (await desk.decide(link, "deny")).decided_at == first_decided
    assert (await desk.decide(link, "approve")).state == "approved"


@pytest.mark.anyio
async def test_approving_with_no_place_left_changes_nothing_and_says_so(outbox, clock):
    desk = desk_of(outbox, clock, seats=2, most=2)
    for n in (1, 2, 3):
        await arrives(desk, google(n))
    first, _, third = (link_in(message) for message in outbox.sent)
    with pytest.raises(NoPlace) as full:
        await desk.decide(third, "approve")
    assert full.value.most == 2
    assert (await desk.read(third)).choices == ("approve", "deny")  # still waiting, as it was
    assert (await desk.decide(first, "approve")).state == "seated"  # in already: no place taken
    await desk.decide(first, "deny")
    assert (await desk.decide(third, "approve")).state == "approved"


@pytest.mark.anyio
async def test_a_link_that_is_bad_ended_or_about_nobody_decides_nothing(outbox, clock):
    desk = desk_of(outbox, clock, seats=0)
    await arrives(desk, google(1))
    link = link_in(outbox.sent[0])
    with pytest.raises(links.BadLink):
        await desk.decide(link[:-3], "approve")
    nobody = links.sign("google-oauth2|never-seen", LINK_KEY, NOW)
    with pytest.raises(NoSuchRequest):
        await desk.read(nobody)
    clock.now = NOW + timedelta(days=8)
    with pytest.raises(links.EndedLink):
        await desk.decide(link, "approve")
    clock.now = NOW
    assert (await desk.read(link)).state == "asked"  # nothing was decided


def test_the_actions_key_is_compared_whole_and_an_empty_one_never_matches(outbox, clock):
    desk = desk_of(outbox, clock)
    assert desk.key_matches(ACTION_KEY)
    for wrong in ("", ACTION_KEY[:-1], ACTION_KEY + "x", LINK_KEY, "é"):
        assert not desk.key_matches(wrong)


# ---- The protected view ------------------------------------------------------------------------

PROTECTED = {ROLE_CLAIM: [PROTECTED_ROLE]}
TICKET = "00000000-0000-0000-0000-000000000000"


def test_the_protected_role_is_a_cio_who_is_marked_protected():
    visitor = verifier().read(token(**PROTECTED))
    assert (visitor.role, visitor.protected) == (Role.CIO, True)
    # The Action may write one name or a list, with other products' roles beside it.
    assert verifier().read(token(**{ROLE_CLAIM: PROTECTED_ROLE})).protected
    assert verifier().read(token(**{ROLE_CLAIM: [PROTECTED_ROLE, "billing-admin"]})).protected
    # A CIO given the role at Auth0 is no visitor.
    assert not verifier().read(token(**{ROLE_CLAIM: "cio"})).protected


@pytest.mark.parametrize("both", [["cio", PROTECTED_ROLE], ["risk_manager", PROTECTED_ROLE]])
def test_a_full_role_beside_the_protected_one_is_two_roles_and_is_refused(both):
    """FRIIS never picks: not the stronger of the two, and not the weaker."""
    with pytest.raises(NoRole, match="2 FRIIS roles"):
        verifier().read(token(**{ROLE_CLAIM: both}))


@pytest.fixture
def api() -> Iterator[TestClient]:
    """The API with Auth0 login and the stand-in tenant's keys; approval by email off."""
    app = create_app(Settings(_env_file=None, **AUTH0))
    app.state.auth0 = verifier()
    with TestClient(app) as client:
        yield client


def test_the_service_says_a_visitor_is_protected_and_a_reviewer_is_not(api: TestClient):
    visitor = api.get(f"{V1}/auth/me", headers=bearer(**PROTECTED)).json()
    assert (visitor["role"], visitor["protected"]) == ("cio", True)
    assert api.get(f"{V1}/auth/me", headers=bearer()).json()["protected"] is False


def test_a_protected_visitor_reads_what_a_cio_reads(api: TestClient):
    visitor = bearer(**PROTECTED)
    for path in ("/escalations", "/ops/summary", "/admin/configuration", "/ops/requests"):
        assert api.get(f"{V1}{path}", headers=visitor).status_code == 200, path
    # The plan of a question, and the ingestion's preview: both read and write nothing.
    plan = api.post(f"{V1}/queries/plan", headers=visitor, json={"question": "What is VaR?"})
    assert plan.status_code == 200
    preview = api.post(f"{V1}/ingestions", headers=visitor, json={"mode": "preview"})
    assert preview.status_code != 403


def test_a_protected_visitor_may_not_decide_a_ticket_or_run_the_ingestion(api: TestClient):
    visitor = bearer(**PROTECTED)
    decision = {"outcome": "approved", "note": "A visitor tries to decide."}
    refusals = [
        api.post(f"{V1}/escalations/{TICKET}/decision", headers=visitor, json=decision),
        api.post(f"{V1}/ingestions", headers=visitor, json={"mode": "run"}),
    ]
    for refused in refusals:
        assert refused.status_code == 403
        assert refused.json()["type"] == "urn:friis:problem:protected-view"
        assert "protected view" in refused.json()["detail"]


def test_a_cio_with_the_full_role_is_refused_neither(api: TestClient):
    cio = bearer(**{ROLE_CLAIM: "cio"})
    decision = {"outcome": "approved", "note": "The CIO decides."}
    decided = api.post(f"{V1}/escalations/{TICKET}/decision", headers=cio, json=decision)
    assert decided.status_code == 404  # no such ticket: the rule let the CIO through
    run = api.post(f"{V1}/ingestions", headers=cio, json={"mode": "run"})
    assert run.status_code == 409  # no database here: again past the rule


def test_a_portfolio_manager_is_still_told_the_queue_is_for_reviewers(api: TestClient):
    pm = bearer(**{ROLE_CLAIM: "portfolio_manager"})
    refused = api.post(
        f"{V1}/escalations/{TICKET}/decision",
        headers=pm,
        json={"outcome": "approved", "note": "x" * 12},
    )
    assert refused.status_code == 403 and refused.json()["type"] == "about:blank"


# ---- The three calls, in the API ----------------------------------------------------------------

ACCESS = f"{V1}/access-requests"


@pytest.fixture
def by_email(database_url: str, outbox: Outbox) -> Iterator[TestClient]:
    """The API with approval by email on, two open seats, and the stand-in mail service."""
    with with_seats(database_url, outbox, most=100) as client:
        yield client


@pytest.fixture
def by_email_full(database_url: str, outbox: Outbox) -> Iterator[TestClient]:
    """The same, where no more than the two in those seats may be in."""
    with with_seats(database_url, outbox, most=2) as client:
        yield client


@contextmanager
def with_seats(database_url: str, outbox: Outbox, most: int) -> Iterator[TestClient]:
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE access_requests")
    app = create_app(settings(database_url=database_url))
    assert isinstance(app.state.access, AccessDesk)  # switched on, the service builds its own
    app.state.auth0 = verifier()
    app.state.access = AccessDesk(
        PostgresAccessStore(app.state.db_pool),
        outbox,
        action_key=ACTION_KEY,
        link_key=LINK_KEY,
        public_url=SITE,
        owner_email=OWNER,
        seats=2,
        most=most,
    )
    with TestClient(app) as client:
        yield client


def action(client: TestClient, subject: str, key: str | None = ACTION_KEY, **changes: Any) -> Any:
    """Auth0's Action asking about a login."""
    body = {
        "subject": subject,
        "email": "priya@example.com",
        "email_verified": True,
        "name": "Priya Nair",
        "connection": "google-oauth2",
    } | changes
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    return client.post(ACCESS, json=body, headers=headers)


def test_switched_off_the_three_calls_say_so_and_the_page_is_told_how_approval_works(api):
    for path, body in (
        ("", {"subject": GOOGLE, "email": "a@example.com", "connection": "google-oauth2"}),
        ("/read", {"token": "a.b"}),
        ("/decision", {"token": "a.b", "decision": "approve"}),
    ):
        off = api.post(f"{ACCESS}{path}", json=body, headers={"Authorization": "Bearer x"})
        assert off.status_code == 501 and "Approval by email is off" in off.json()["detail"]
    assert api.get(f"{V1}/auth/config").json()["approval"] == "dashboard"
    assert api.app.state.access is None  # type: ignore[attr-defined]


def test_only_the_holder_of_the_actions_key_is_answered(by_email: TestClient, outbox: Outbox):
    for key in (None, "", "wrong-key-" + "w" * 32, LINK_KEY):
        refused = action(by_email, GOOGLE, key=key)
        assert refused.status_code == 401, key
    not_bearer = by_email.post(
        ACCESS, json={"subject": GOOGLE}, headers={"Authorization": f"Basic {ACTION_KEY}"}
    )
    assert not_bearer.status_code == 401
    assert outbox.sent == []  # and nothing was written or sent for any of them
    assert action(by_email, GOOGLE).status_code == 200


def test_a_google_login_is_seated_the_owner_is_told_and_may_remove_them(by_email, outbox):
    assert by_email.get(f"{V1}/auth/config").json()["approval"] == "email"
    seated = action(by_email, google(1))
    assert seated.json() == {"state": "seated", "role": "cio_protected"}
    [told] = outbox.sent  # sent after the answer, by the same request
    token_ = link_in(told)

    seen = by_email.post(f"{ACCESS}/read", json={"token": token_}).json()
    assert (seen["email"], seen["name"], seen["logged_in_with"]) == (
        "priya@example.com",
        "Priya Nair",
        "Google",
    )
    assert (seen["state"], seen["seat"], seen["seats"], seen["choices"]) == (
        "seated",
        1,
        2,
        ["deny"],
    )

    removed = by_email.post(f"{ACCESS}/decision", json={"token": token_, "decision": "deny"})
    assert removed.status_code == 200 and removed.json()["state"] == "denied"
    assert action(by_email, google(1)).json() == {"state": "denied", "role": None}


def test_after_the_seats_a_login_waits_until_the_owner_approves(by_email, outbox):
    for n in (1, 2):
        action(by_email, google(n))
    assert action(by_email, google(3)).json() == {"state": "asked", "role": None}
    assert action(by_email, google(3)).json() == {"state": "asked", "role": None}  # still
    assert len(outbox.sent) == 3  # one email an account
    approved = by_email.post(
        f"{ACCESS}/decision", json={"token": link_in(outbox.sent[2]), "decision": "approve"}
    )
    assert approved.json()["state"] == "approved" and approved.json()["choices"] == ["deny"]
    assert action(by_email, google(3)).json() == {"state": "approved", "role": "cio_protected"}


def test_the_owner_is_told_when_no_place_is_left(by_email_full, outbox):
    for n in (1, 2, 3):
        action(by_email_full, google(n))
    third = link_in(outbox.sent[2])
    full = by_email_full.post(f"{ACCESS}/decision", json={"token": third, "decision": "approve"})
    assert full.status_code == 409
    assert "2 visitors are in" in full.json()["detail"] and "Remove one" in full.json()["detail"]
    assert action(by_email_full, google(3)).json() == {"state": "asked", "role": None}
    first = link_in(outbox.sent[0])
    assert (
        by_email_full.post(f"{ACCESS}/decision", json={"token": first, "decision": "deny"})
    ).status_code == 200
    let_in = by_email_full.post(f"{ACCESS}/decision", json={"token": third, "decision": "approve"})
    assert let_in.json()["state"] == "approved"


def test_an_unconfirmed_address_and_a_password_login_take_no_seat(by_email, outbox):
    unconfirmed = action(by_email, google(1), email_verified=False)
    assert unconfirmed.json() == {"state": "unconfirmed", "role": None}
    password = action(by_email, PASSWORD, connection="auth0")
    assert password.json() == {"state": "asked", "role": None}
    assert action(by_email, google(2)).json()["state"] == "seated"  # seat 1 was still free
    assert "took seat 1 of 2" in outbox.sent[-1].subject


def test_no_request_can_name_the_role_it_wants(by_email):
    """The answer's role is FRIIS's constant, whatever the caller adds to the question."""
    asked = action(by_email, google(1), role="cio", state="approved", seat=1)
    assert asked.json() == {"state": "seated", "role": "cio_protected"}
    assert action(by_email, "").status_code == 422  # no account named
    assert action(by_email, google(9), email="x" * 300 + "@example.com").status_code == 422


def test_a_link_that_is_bad_ended_or_about_nobody_is_refused_in_words(by_email, outbox):
    action(by_email, google(1))
    good = link_in(outbox.sent[0])
    changed = by_email.post(f"{ACCESS}/read", json={"token": good[:-4] + "AAAA"})
    assert changed.status_code == 404 and "not a link FRIIS sent" in changed.json()["detail"]
    ended = links.sign(google(1), LINK_KEY, datetime.now(UTC) - timedelta(days=8))
    over = by_email.post(f"{ACCESS}/decision", json={"token": ended, "decision": "deny"})
    assert over.status_code == 410 and "seven days" in over.json()["detail"]
    nobody = links.sign("google-oauth2|never-seen", LINK_KEY, datetime.now(UTC))
    assert by_email.post(f"{ACCESS}/read", json={"token": nobody}).status_code == 404
    unknown = by_email.post(f"{ACCESS}/decision", json={"token": good, "decision": "promote"})
    assert unknown.status_code == 422
    assert by_email.post(f"{ACCESS}/read", json={"token": good}).json()["state"] == "seated"


def test_neither_key_nor_link_nor_address_reaches_the_log(by_email, outbox, caplog):
    caplog.set_level("DEBUG")
    action(by_email, google(1))
    token_ = link_in(outbox.sent[0])
    by_email.post(f"{ACCESS}/read", json={"token": token_})
    by_email.post(f"{ACCESS}/decision", json={"token": token_, "decision": "deny"})
    for secret in (ACTION_KEY, token_, "priya@example.com", "Priya Nair"):
        assert secret not in caplog.text


def test_a_token_with_the_role_the_action_wrote_gets_the_visitor_in(by_email):
    """The whole path: FRIIS answers the role, the Action writes it, and the token works."""
    role = action(by_email, google(1)).json()["role"]
    me = by_email.get(f"{V1}/auth/me", headers=bearer(sub=google(1), **{ROLE_CLAIM: [role]}))
    assert (me.json()["role"], me.json()["protected"]) == ("cio", True)


@pytest.mark.parametrize("field", ["subject", "email", "name", "connection"])
def test_a_control_character_in_what_the_action_sends_is_refused_not_stored(by_email, field):
    """PostgreSQL cannot store NUL, and a line break has no place in a name or an address."""
    for bad in ("\x00", "\n", "\r", "\x1b"):
        body = {"subject": google(1), "email": "a@example.com", "name": "A", "connection": "auth0"}
        body[field] = f"a{bad}b@example.com"
        refused = by_email.post(
            ACCESS, json=body, headers={"Authorization": f"Bearer {ACTION_KEY}"}
        )
        assert refused.status_code == 422, (field, bad)


def test_a_token_with_a_character_no_link_has_is_refused_before_it_is_read(by_email):
    for bad in ("a.b c", "a.b\x00", "<script>.x", "a.b/../c"):
        assert by_email.post(f"{ACCESS}/read", json={"token": bad}).status_code == 422, bad


# ---- The three calls, fuzzed from the contract with approval switched on -----------------------


@pytest.fixture(scope="module")
def access_server(database_url: str, server_for: Any) -> Iterator[Any]:
    app = create_app(settings(database_url=database_url))
    app.state.access = AccessDesk(
        PostgresAccessStore(app.state.db_pool),
        Outbox(),
        action_key=ACTION_KEY,
        link_key=LINK_KEY,
        public_url=SITE,
        owner_email=OWNER,
        seats=2,
        most=100,
    )
    with server_for(app) as live:
        yield live


@pytest.fixture
def access_api(access_server: Any) -> Any:
    return schemathesis.openapi.from_url(f"{access_server.url}/openapi.json")


# Filters go on the lazy schema: ones applied inside the fixture are ignored.
access_schema = schemathesis.pytest.from_fixture("access_api").include(
    path_regex="/access-requests"
)


@pytest.mark.fuzz
@access_schema.parametrize()
@hypothesis.settings(
    max_examples=300 if os.environ.get("FRIIS_TEST_DEPTH") == "deep" else 40,
    deadline=None,
    suppress_health_check=list(hypothesis.HealthCheck),
)
def test_the_three_calls_honour_their_contract_with_approval_switched_on(case: Any) -> None:
    """Whatever a caller sends, each answers as its contract says, and never a 500."""
    case.call_and_validate(headers={"Authorization": f"Bearer {ACTION_KEY}"})


@pytest.mark.parametrize("loose", [1, 0, "true", "yes", "1", None])
def test_confirmed_is_a_plain_yes_or_no_and_nothing_that_reads_like_one(by_email, loose):
    """Found by fuzzing the contract: 1 and "true" were taken for a confirmed address.
    The flag decides whether an account may take a seat, so only true is true."""
    assert action(by_email, google(1), email_verified=loose).status_code == 422


# ---- Found on the final read: paths the tests above did not reach -----------------------------


@pytest.mark.anyio
async def test_a_login_that_loses_its_seat_to_another_in_the_same_instant_takes_the_next(
    database_url: str,
):
    """Two logins both find seat 1 free. A seat's number is unique, so the database
    refuses the second, and the store looks again. The gathered logins above ran one
    after another on the pool's first connection and never collided; here another
    login holds seat 1 in a transaction that has not ended, so the collision is forced."""
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE access_requests")
    pool = make_pool(Settings(_env_file=None, database_url=database_url, db_pool_min=1))
    await pool.open(wait=True)
    try:
        store = PostgresAccessStore(pool)
        async with await psycopg.AsyncConnection.connect(database_url) as other:
            await other.execute(
                "INSERT INTO access_requests (subject, email, connection, state, seat)"
                " VALUES ('google-oauth2|first', 'first@example.com', 'google-oauth2', 'seated', 1)"
            )
            second = asyncio.create_task(login(store, google(2)))
            await asyncio.sleep(0.3)
            assert not second.done()  # it found seat 1 free, and waits on the other's row
            await other.commit()
        taken = await second
        assert (taken.state, taken.seat) == (State.SEATED, 2)
    finally:
        await pool.close()


@pytest.mark.anyio
async def test_a_login_that_loses_the_last_place_in_the_same_instant_asks(database_url: str):
    """One place is left and two logins find it free, with seats to spare. Both look for the
    lowest seat, so the second is refused that seat, counts again and waits for the owner
    (ADR-021). Forced as above: the first holds its seat in a transaction not yet ended."""
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE access_requests")
    pool = make_pool(Settings(_env_file=None, database_url=database_url, db_pool_min=1))
    await pool.open(wait=True)
    try:
        store = PostgresAccessStore(pool)
        async with await psycopg.AsyncConnection.connect(database_url) as other:
            await other.execute(
                "INSERT INTO access_requests (subject, email, connection, state, seat)"
                " VALUES ('google-oauth2|first', 'first@example.com', 'google-oauth2', 'seated', 1)"
            )
            second = asyncio.create_task(login(store, google(2), seats=5, most=1))
            await asyncio.sleep(0.3)
            assert not second.done()  # it counted nobody in, and waits on the other's row
            await other.commit()
        asked = await second
        assert (asked.state, asked.seat) == (State.ASKED, None)
    finally:
        await pool.close()


@pytest.mark.anyio
async def test_the_mail_service_is_reached_by_a_client_of_its_own_with_a_time_limit(monkeypatch):
    """What FRIIS runs with: no client is handed in, and a call may take ten seconds."""
    made: list[dict[str, Any]] = []
    sent: list[httpx.Request] = []
    real = httpx.AsyncClient

    def accept(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"id": "4ef2"})

    def client(**options: Any) -> httpx.AsyncClient:
        made.append(options)
        return real(transport=httpx.MockTransport(accept), **options)

    monkeypatch.setattr(mail.httpx, "AsyncClient", client)
    await mail.ResendMailer("re_secret_key", "FRIIS <onboarding@resend.dev>").send(
        mail.asked_message(asking(), f"{SITE}/access/#t=TOKEN", OWNER)
    )
    assert made == [{"timeout": 10.0}]
    assert str(sent[0].url) == "https://api.resend.com/emails"
    assert sent[0].headers["Authorization"] == "Bearer re_secret_key"


@pytest.mark.anyio
async def test_telling_the_owner_twice_about_one_account_sends_one_email(outbox, clock):
    desk = desk_of(outbox, clock, seats=0)
    _, due = await desk.asked(google(1), "a@example.com", True, "A Visitor", "google-oauth2")
    assert due is not None
    assert await desk.notify(due) is True
    assert await desk.notify(due) is False  # two requests of one login, a moment apart
    assert len(outbox.sent) == 1
