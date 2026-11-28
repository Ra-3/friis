"""The two emails the owner gets, and the mail service they leave through (ADR-016).

A message is written here and sent by a `Mailer`. The first mailer is Resend's HTTPS
API: without a domain of one's own it delivers only to the address of the account that
owns the key, which is the owner's, and exactly this use. Another service is another
class with the same one method (ADR-009: no vendor named in a route).

Everything taken from an account is escaped and cut to length before it is put into a
message: a name is whatever its holder typed at Google or at sign-up.
"""

import html
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from friis.access.store import AccessRequest

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_S = 10.0
NAME_CHARS = 80
ADDRESS_CHARS = 120
# How an account logged in, in a reader's words, by the name Auth0 gives the connection.
LOGGED_IN_WITH = {
    "google-oauth2": "Google",
    "Username-Password-Authentication": "an email and a password",
    "auth0": "an email and a password",
}
PROTECTED = (
    "a Chief Investment Officer in the protected view: every screen and questions, "
    "no decision on a ticket and no ingestion run"
)
ONCE_MORE = (
    "A button opens a page of FRIIS that shows the account and asks once more; "
    "nothing happens before that. The links in this message end in seven days."
)


@dataclass(frozen=True)
class Message:
    to: str
    subject: str
    text: str
    html: str


class MailFailed(Exception):
    """The mail service refused the message or did not answer. It never names the key."""


class Mailer(Protocol):
    async def send(self, message: Message) -> None: ...


class ResendMailer:
    def __init__(self, api_key: str, sender: str, client: httpx.AsyncClient | None = None) -> None:
        self._key = api_key
        self._sender = sender
        self._client = client

    async def send(self, message: Message) -> None:
        body = {
            "from": self._sender,
            "to": [message.to],
            "subject": message.subject,
            "text": message.text,
            "html": message.html,
        }
        headers = {"Authorization": f"Bearer {self._key}"}
        try:
            if self._client is not None:
                reply = await self._client.post(RESEND_URL, json=body, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
                    reply = await client.post(RESEND_URL, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise MailFailed(f"the mail service did not answer ({type(exc).__name__})") from exc
        if reply.status_code >= 300:
            raise MailFailed(f"the mail service answered {reply.status_code}")


def _plain(value: str, limit: int) -> str:
    """One line of what an account holder typed: no line break, no control character,
    and no longer than a name or an address is."""
    line = re.sub(r"[\x00-\x1f\x7f]+", " ", value).strip()
    return line if len(line) <= limit else f"{line[:limit]}…"


def _who(request: AccessRequest) -> tuple[str, str, str, str]:
    """The account as a message shows it: name, address, how it logged in, and when."""
    name = _plain(request.name, NAME_CHARS) or "No name given"
    address = _plain(request.email, ADDRESS_CHARS)
    how = LOGGED_IN_WITH.get(request.connection) or _plain(request.connection, NAME_CHARS)
    when = f"{request.asked_at:%b} {request.asked_at.day}, {request.asked_at:%Y, %H:%M} UTC"
    return name, address, how, when


def _button(link: str, label: str, colour: str) -> str:
    return (
        f'<a href="{html.escape(link, quote=True)}" style="display:inline-block;'
        f"padding:10px 18px;margin:0 8px 8px 0;border-radius:6px;background:{colour};"
        f'color:#ffffff;text-decoration:none;font-weight:600">{label}</a>'
    )


def _page(lines: list[str], buttons: str) -> str:
    paragraphs = "".join(f"<p>{html.escape(line)}</p>" for line in lines[:1])
    rest = "".join(f'<p style="color:#555555">{html.escape(line)}</p>' for line in lines[1:])
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;'
        f'color:#111111;max-width:560px">{paragraphs}<p>{buttons}</p>{rest}</div>'
    )


def asked_message(request: AccessRequest, link: str, to: str) -> Message:
    """Somebody is waiting: who, and the two buttons."""
    name, address, how, when = _who(request)
    first = f"{name} ({address}) logged in to FRIIS with {how} on {when} and is waiting."
    then = [f"Approve lets them in as {PROTECTED}.", "Deny refuses them.", ONCE_MORE]
    approve, deny = f"{link}&do=approve", f"{link}&do=deny"
    text = "\n\n".join([first, f"Approve: {approve}", f"Deny: {deny}", *then])
    buttons = _button(approve, "Approve", "#1f5fd1") + _button(deny, "Deny", "#b3261e")
    return Message(to, f"FRIIS: {address} asks to get in", text, _page([first, *then], buttons))


def seated_message(request: AccessRequest, link: str, to: str, seats: int) -> Message:
    """Somebody took one of the open seats and is in: who, and one button to remove them."""
    name, address, how, when = _who(request)
    first = (
        f"{name} ({address}) logged in to FRIIS with {how} on {when} and took seat "
        f"{request.seat} of {seats}. They are in, as {PROTECTED}."
    )
    then = ["Remove takes that away at their next login. A seat is not given back.", ONCE_MORE]
    remove = f"{link}&do=deny"
    text = "\n\n".join([first, f"Remove this visitor: {remove}", *then])
    subject = f"FRIIS: {address} took seat {request.seat} of {seats}"
    buttons = _button(remove, "Remove this visitor", "#b3261e")
    return Message(to, subject, text, _page([first, *then], buttons))
