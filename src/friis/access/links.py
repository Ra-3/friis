"""The link an email carries: proof that FRIIS sent it, for one account, for seven days.

A link is the account's ID and when the link ends, then FRIIS's signature over both
(HMAC-SHA256 with FRIIS_ACCESS_LINK_KEY). Whoever holds a link may approve or deny that
one account and nothing else; nobody without the key can make one or change one.

It travels after the "#" of an address, which a browser never sends to a server, and
the page posts it in a request's body, so it reaches no log.
"""

import base64
import binascii
import hashlib
import hmac
import json
from datetime import datetime, timedelta

DAYS = 7
LONGEST = 1024  # characters: a real link is under 200
# What the signature is for, signed with the rest: this key signs nothing else, and a
# signature made for another purpose would not pass for a link.
PURPOSE = b"friis.access.v1."


class BadLink(Exception):
    """Not a link FRIIS signed: changed, cut, signed with another key, or not a link."""


class EndedLink(BadLink):
    """FRIIS signed it, and its seven days are over."""


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _decode(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text.encode("ascii") + b"=" * (-len(text) % 4))
    except (ValueError, binascii.Error) as exc:  # not ASCII, or not base64
        raise BadLink("not base64") from exc


def _signature(payload: str, key: str) -> bytes:
    return hmac.new(key.encode(), PURPOSE + payload.encode("ascii"), hashlib.sha256).digest()


def sign(subject: str, key: str, now: datetime, days: int = DAYS) -> str:
    """A link's token for the account `subject`, good for `days` from `now`."""
    ends = int((now + timedelta(days=days)).timestamp())
    payload = _encode(json.dumps({"s": subject, "e": ends}, separators=(",", ":")).encode())
    return f"{payload}.{_encode(_signature(payload, key))}"


def read(token: str, key: str, now: datetime) -> str:
    """The account a token names. Raises BadLink, or EndedLink when its time is over.

    The signature is checked first, in constant time, and nothing a caller wrote is
    parsed before it holds.
    """
    if not token or len(token) > LONGEST or token.count(".") != 1:
        raise BadLink("not a link")
    payload, signature = token.split(".")
    try:
        expected = _signature(payload, key)
    except UnicodeEncodeError as exc:
        raise BadLink("not a link") from exc
    if not hmac.compare_digest(_decode(signature), expected):
        raise BadLink("the signature does not match")
    said = json.loads(_decode(payload))  # FRIIS signed these bytes, so FRIIS wrote them
    if now.timestamp() > said["e"]:
        raise EndedLink("this link has ended")
    return str(said["s"])
