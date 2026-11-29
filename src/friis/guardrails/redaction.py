"""Personal data and keys are masked in an uploaded document before it is stored (ADR-019).

A policy states rules. An email address, a phone number, an account, card or ID number,
a key or a password has no place in what every question may quote, and none is sent to
the embedding model either. `redact_text` replaces each one it finds with a fixed mark,
`[removed: email address]`, and counts it. Nothing else of the text changes: a mask is
put there by code, and no word is rewritten.

Each pattern is narrow, as the guards' are. A number is masked only where its shape says
what it is (a card number passes the Luhn check, an IBAN its own), or where a word beside
it does ("account no.", "tel", "password is"). A test holds that the seven shipped
documents lose nothing to a mask.

Not masked, because no pattern knows one: a person's name, and a postal address.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

MARK = "[removed: {}]"
KINDS = (
    "key or password",
    "email address",
    "account number",
    "card number",
    "ID number",
    "phone number",
)


@dataclass(frozen=True)
class Redacted:
    """A text with its masks in place, and how many spans of each kind were masked."""

    text: str
    found: dict[str, int]


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _luhn(match: re.Match[str]) -> bool:
    """The check digit every payment card number carries: a run of digits that fails it
    is some other number."""
    digits = [int(d) for d in _digits(match.group(0))]
    doubled = [d * 2 - 9 if d * 2 > 9 else d * 2 for d in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0


def _iban(match: re.Match[str]) -> bool:
    """An IBAN's own check (ISO 13616): its first four characters moved to the end, each
    letter read as a number, the whole leaves 1 when divided by 97."""
    code = match.group(0).replace(" ", "")
    if not 15 <= len(code) <= 34:
        return False
    moved = code[4:] + code[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1


def _a_phone(match: re.Match[str]) -> bool:
    """Eight to fifteen digits, as a phone number has (E.164)."""
    span = match.group("x") if "x" in match.re.groupindex else match.group(0)
    return 8 <= len(_digits(span)) <= 15


_WORD_AND_NUMBER = r"(?=\S*[0-9])(?=\S*[A-Za-z])\S{8,}"
_NUMBERED = r"(?:no\.?|number|num\.?|#)"

# In order: a later pattern reads what the earlier ones left. Where a pattern names a
# group `x`, only that part is masked and the word that announces it stays.
_RULES: list[tuple[str, re.Pattern[str], Callable[[re.Match[str]], bool] | None]] = [
    (
        "key or password",
        re.compile(
            # a private key, from its first line to its last
            r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----.*?"
            r"(?:-----END [A-Z ]{0,30}PRIVATE KEY-----|$)"
            # a signed token (JWT): three parts, the first two beginning as JSON does
            r"|\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
            # keys by the prefix their issuer gives them
            r"|\b(?:sk|pk)-[A-Za-z0-9_-]{20,}"
            r"|\bAKIA[0-9A-Z]{16}\b"
            r"|\bgh[pousr]_[A-Za-z0-9]{30,}"
            r"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
            r"|\bAIza[0-9A-Za-z_-]{30,}"
            r"|\bAstraCS:[A-Za-z0-9:_-]{20,}",
            re.DOTALL,
        ),
        None,
    ),
    (
        "key or password",
        # "the password is …", "api_key = …": a value of letters and digits together
        re.compile(
            r"\b(?:password|passwd|pwd|passphrase|secret|api[ _-]?key|access[ _-]?key|token)\b"
            rf"\s*(?:is\s+|[:=]\s*)(?P<x>{_WORD_AND_NUMBER})",
            re.IGNORECASE,
        ),
        None,
    ),
    (
        "email address",
        re.compile(
            r"\b[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}\b"
        ),
        None,
    ),
    (
        "account number",
        re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b"),
        _iban,
    ),
    (
        "card number",
        # sixteen digits in fours, fifteen as 4-6-5, or thirteen to nineteen in a row,
        # beginning as a card does (3 to 6)
        re.compile(
            r"(?<!\d)(?:[3-6]\d{3}[ -]\d{4}[ -]\d{4}[ -]\d{4}|3[47]\d{2}[ -]\d{6}[ -]\d{5}"
            r"|[3-6]\d{12,18})(?!\d)"
        ),
        _luhn,
    ),
    (
        "account number",
        re.compile(
            rf"\b(?:account|acct|a/c|routing)\s*(?:{_NUMBERED}\s*[:#]?|[:#])\s*"
            r"(?P<x>\d(?:[ -]?\d){5,19})",
            re.IGNORECASE,
        ),
        None,
    ),
    # a US social security number, by its shape and the ranges that are never issued
    ("ID number", re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b"), None),
    # an Indian PAN: five letters, four digits, a letter
    ("ID number", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), None),
    (
        "ID number",
        re.compile(r"\baadhaar\b\D{0,20}(?P<x>\d{4}[ -]?\d{4}[ -]?\d{4})\b", re.IGNORECASE),
        None,
    ),
    (
        "ID number",
        re.compile(
            rf"\bpassport\s*{_NUMBERED}?\s*[:#]?\s*(?P<x>[A-Z]{{1,2}}\d{{6,8}})\b", re.IGNORECASE
        ),
        None,
    ),
    (
        "phone number",
        # written the international way: +44 20 7946 0958
        re.compile(r"(?<![\w+])\+\d{1,3}(?:[ .-]?\(?\d{1,4}\)?){2,5}(?!\d)"),
        _a_phone,
    ),
    (
        "phone number",
        re.compile(
            rf"\b(?:tel|telephone|phone|mobile|cell|fax)\b\.?\s*{_NUMBERED}?\s*[:#]?\s*"
            r"(?P<x>\(?\d[\d ().-]{6,17}\d)",
            re.IGNORECASE,
        ),
        _a_phone,
    ),
    # 415-555-0132, (415) 555-0132
    (
        "phone number",
        re.compile(r"(?<![\d.-])(?:\(\d{3}\) ?|\d{3}[-.])\d{3}[-.]\d{4}(?![\d-])"),
        None,
    ),
]


def redact_text(text: str) -> Redacted:
    """Mask personal data and keys in one piece of text.

    Use it on text that will be stored and quoted, before it is embedded. It replaces
    each email address, phone number, account, card or ID number, key or password it
    recognises with the mark `[removed: <kind>]` and leaves every other character as
    written. It recognises a thing by its shape or by the word that announces it, so a
    person's name and a postal address are not masked.

    Args:
        text: one passage, heading or file name.

    Returns:
        `Redacted`: `text` with the marks in place, and `found`, the number of spans
        masked for each kind (empty when nothing was).
    """
    found: dict[str, int] = {}
    for kind, pattern, holds in _RULES:
        mark = MARK.format(kind)

        def mask(
            match: re.Match[str],
            kind: str = kind,
            mark: str = mark,
            holds: Callable[[re.Match[str]], bool] | None = holds,
        ) -> str:
            whole = match.group(0)
            if holds is not None and not holds(match):
                return whole
            found[kind] = found.get(kind, 0) + 1
            if "x" not in match.re.groupindex:
                return mark
            start, end = match.start("x") - match.start(), match.end("x") - match.start()
            return whole[:start] + mark + whole[end:]

        text = pattern.sub(mask, text)
    return Redacted(text, found)
