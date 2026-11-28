"""Reads an uploaded PDF into passages (ADR-018). It runs in a process of its own.

    python -m friis.retrieval.upload_reader < some.pdf     # prints JSON (to a terminal or
                                                           # a pipe: it may write no file)

An uploaded file is whatever its sender made it. So the API never parses one itself: it
starts this module as a child process, sends the bytes on standard input and reads one
line of JSON back (retrieval/uploads.py). The child limits its own processor time and
memory before it opens the file, and the parent stops it when it takes too long, so a
file made to exhaust the service cannot. It may write no file, and it is started with an
environment that holds no key. The parent checks what comes back against the limits
below before it stores anything.

Only text is taken. Nothing in a PDF is run or followed: no script, no embedded file,
no link. A file with no text (a scan) is refused, because FRIIS does not read images.

An uploaded document has no layout FRIIS knows, where the seven shipped ones do
(retrieval/ingest.py). So a passage is cited by its page: section "p3" is the third
page, and "p3b" what follows the next heading on it. A paragraph, a bullet and a table
row are each a passage; a heading titles what follows it, on its page and the next.
A sign drawn in a font of signs is read as in the shipped documents, and one with no
reading stops the upload: a guess would be stored and quoted as policy.
"""

import contextlib
import io
import json
import re
import sys
from dataclasses import dataclass
from typing import Any

from friis.retrieval.ingest import (
    ChunkKind,
    UnknownSign,
    _cell_texts,
    _inside,
    _row_text,
    read_signs,
)

MAX_BYTES = 5 * 1024 * 1024  # the file
MAX_PAGES = 40
MAX_CHUNKS = 400  # passages
MAX_CHARS = 1200  # one passage
LEAST_TEXT = 200  # characters in all: less is a scan, or nothing to read
CPU_S = 20  # processor seconds the child may use
MEMORY_BYTES = 768 * 1024 * 1024  # address space the child may take, where the OS limits it

# "3. Risk limits", "3.2 Concentration": a number with its dot, then a short title that
# is no sentence. A line of a numbered list is longer, or ends its sentence. Both parts
# are bounded, so a heading is at most TITLE_CHARS long.
_HEADING = re.compile(r"^(\d{1,2}\.|\d{1,2}(\.\d{1,2}){1,4}\.?)\s+[A-Z][^.!?]{2,56}$")
TITLE_CHARS = 80
# What starts a list item. The shipped documents use three marks (ingest.py); a document
# from anywhere may use a hyphen, a dash or an asterisk as well.
_BULLET = re.compile(r"^(\(cid:127\)|[•■▪◦‣–—*-])\s+")
_PAGE_NUMBER = re.compile(r"^(page\s+)?\d{1,3}(\s*(of|/)\s*\d{1,3})?$", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.;:!?])\s+")
# Characters that hide text from a person and not from a model or a search. They are
# removed before the guard reads a passage, so the guard and a reviewer read what an
# answer would quote. The set:
#   - the controls;
#   - every code point Unicode lets a display leave out (its Default_Ignorable_Code_Point
#     property): the soft hyphen, zero-width characters, the marks that turn or isolate a
#     line's direction, variation selectors, fillers, and the tag letters, which are a
#     copy of ASCII that no screen draws;
#   - half a surrogate pair, which PostgreSQL cannot store, and the noncharacters.
# This file holds none of those characters itself: the pattern names each by its number,
# in a raw string that the regular-expression engine reads.
_HIDDEN = re.compile(
    r"[\u0000-\u001f\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    r"\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ud800-\udfff\ufe00-\ufe0f\ufeff\uffa0"
    r"\ufff0-\ufffb\ufffe\uffff\U0001bca0-\U0001bca3\U0001d173-\U0001d17a"
    r"\U000e0000-\U000e0fff]"
)
_LETTERS = "bcdefghijklmnopqrstuvwxyz"


# Every refusal this reader has. The parent takes no other code from its child.
CODES = frozenset(
    {
        "too_large",
        "not_a_pdf",
        "too_many_pages",
        "unknown_sign",
        "unreadable",
        "no_text",
        "too_many_passages",
    }
)


class Unreadable(Exception):
    """Why an upload is refused: `code` for the API's reply, `says` for a person."""

    def __init__(self, code: str, says: str) -> None:
        super().__init__(says)
        self.code = code
        self.says = says


@dataclass(frozen=True)
class Passage:
    """A chunk before its document has a number: `tail` follows the document's ID."""

    tail: str  # ":p3", ":p3:clause:2", ":p3b:row:1"
    section: str  # "p3", "p3b"
    title: str | None  # the heading it stands under; None: the document's own name
    page: int
    kind: ChunkKind
    text: str
    parent: str | None  # the tail of its section's passage, when the section has one


@dataclass(frozen=True)
class Reading:
    pages: int
    passages: list[Passage]


def clean(text: str) -> str:
    """One line of text as it is stored: no hidden character, single spaces. A break of
    any kind is a space first, so two words never join where a line or a page ended."""
    spaced = re.sub(r"\s", " ", text.replace("(cid:127)", "•"))
    return re.sub(r" +", " ", _HIDDEN.sub("", spaced)).strip()


def _pieces(text: str, most: int = MAX_CHARS) -> list[str]:
    """A paragraph as passages of at most `most` characters, cut at the end of a sentence."""
    if len(text) <= most:
        return [text]
    pieces: list[str] = []
    current = ""
    for part in _SENTENCE_END.split(text):
        sentence = part
        while len(sentence) > most:  # one sentence longer than a passage: cut at a space
            if current:
                pieces.append(current)
                current = ""
            cut = sentence.rfind(" ", 0, most)
            cut = cut if cut > 0 else most
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        if current and len(current) + 1 + len(sentence) > most:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


@dataclass
class _Section:
    name: str  # "p3", "p3b"
    page: int
    title: str | None
    headed: bool  # opened by a heading: it has a passage of its own
    intro: str = ""
    clauses: list[str] | None = None
    rows: list[str] | None = None


def _taken(section: _Section) -> bool:
    """The section already holds something: an introduction, a passage or a row."""
    return bool(section.intro or section.clauses or section.rows)


def _untitled(section: _Section) -> bool:
    """A page's opening section with nothing in it yet: the first heading titles it."""
    return not section.headed and not _taken(section)


def _paragraphs(lines: list[dict[str, Any]]) -> list[tuple[float, str]]:
    """A page's lines outside its tables, joined into paragraphs: a bullet or a gap wider
    than a line starts a new one. Each with where it starts on the page."""
    found: list[tuple[float, str]] = []
    before: dict[str, Any] | None = None
    for line in lines:
        text = clean(line["text"])
        if not text or _PAGE_NUMBER.match(text):
            continue
        height = line["bottom"] - line["top"]
        apart = before is not None and line["top"] - before["bottom"] > 0.6 * height
        starts = before is None or apart or _BULLET.match(text) or _HEADING.match(text)
        if starts or _HEADING.match(found[-1][1]):
            found.append((line["top"], text))
        else:
            found[-1] = (found[-1][0], f"{found[-1][1]} {text}")
        before = line
    return found


def read_pdf(data: bytes) -> Reading:
    """Every passage of an uploaded PDF, in reading order. Raises Unreadable."""
    import pdfplumber  # noqa: PLC0415 - only the child process needs the library

    if len(data) > MAX_BYTES:
        raise Unreadable("too_large", f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    if b"%PDF-" not in data[:1024]:
        raise Unreadable("not_a_pdf", "The file is not a PDF.")
    sections: list[_Section] = []
    running: str | None = None  # the heading that titles what follows
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            count = len(pdf.pages)
            if count > MAX_PAGES:
                raise Unreadable(
                    "too_many_pages", f"The PDF has {count} pages; FRIIS reads {MAX_PAGES} at most."
                )
            for number, page in enumerate(pdf.pages, start=1):
                read_signs(page.chars, f"page {number}")
                tables = [t for t in page.find_tables() if len(t.rows) > 1]
                boxes = [t.bbox for t in tables]
                outside = [ln for ln in page.extract_text_lines() if not _inside(ln, boxes)]
                events: list[tuple[float, str, Any]] = [
                    (top, "text", text) for top, text in _paragraphs(outside)
                ]
                events += [(t.bbox[1], "table", _cell_texts(page, t)) for t in tables]
                sections.append(_Section(f"p{number}", number, running, headed=False))
                on_page = 1
                for _top, kind, payload in sorted(events, key=lambda e: e[0]):
                    current = sections[-1]
                    if kind == "table":
                        header = [clean(cell) for cell in payload[0]]
                        for row in payload[1:]:
                            text = _row_text(header, [clean(cell) for cell in row])
                            if text:
                                current.rows = [*(current.rows or []), text]
                    elif _HEADING.match(payload) and (
                        on_page <= len(_LETTERS) or _untitled(current)
                    ):
                        # A heading titles what follows. On a page that has used every
                        # letter for a section, a further heading is read as a passage
                        # (the branch below): two sections never share a name.
                        running = payload
                        if _untitled(current):
                            current.title, current.headed = running, True
                        else:
                            letter = _LETTERS[on_page - 1]
                            on_page += 1
                            sections.append(_Section(f"p{number}{letter}", number, running, True))
                    else:
                        bullet = _BULLET.match(payload)
                        text = payload[bullet.end() :] if bullet else payload
                        # A heading's first paragraph introduces its section, as in the
                        # shipped documents; everything after it is a passage of its own.
                        if current.headed and not bullet and not _taken(current):
                            current.intro = text
                        else:
                            current.clauses = [*(current.clauses or []), text]
    except Unreadable:
        raise
    except UnknownSign as unread:
        raise Unreadable(
            "unknown_sign",
            f"{str(unread).split(':')[0].capitalize()} uses a sign FRIIS has no reading for."
            " A sign is never guessed: it would be quoted as policy.",
        ) from None
    except Exception as exc:  # the PDF library's own errors: a broken or locked file
        raise Unreadable(
            "unreadable", f"FRIIS could not read this PDF ({type(exc).__name__})."
        ) from None

    passages: list[Passage] = []
    for s in sections:
        parent = f":{s.name}" if s.headed else None
        clauses = list(s.clauses or [])
        if s.headed:
            # The heading's passage holds its first paragraph, up to a passage's size. What
            # is left of a longer one follows as the section's first passages.
            title = str(s.title)
            first, *more = _pieces(s.intro, MAX_CHARS - len(title) - 2) if s.intro else [""]
            head = f"{title}. {first}" if first else title
            clauses = [*more, *clauses]
            passages.append(Passage(f":{s.name}", s.name, s.title, s.page, "section", head, None))
        n = 0
        for clause in clauses:
            for piece in _pieces(clause):
                n += 1
                tail = f":{s.name}:clause:{n}"
                passages.append(Passage(tail, s.name, s.title, s.page, "clause", piece, parent))
        for n, row in enumerate(s.rows or [], start=1):
            tail = f":{s.name}:row:{n}"
            text = row[:MAX_CHARS]
            passages.append(Passage(tail, s.name, s.title, s.page, "table_row", text, parent))
    if len({p.tail for p in passages}) != len(passages):  # never stored: an ID is one passage
        raise Unreadable("unreadable", "FRIIS could not tell this PDF's passages apart.")
    if sum(len(p.text) for p in passages) < LEAST_TEXT:
        raise Unreadable(
            "no_text",
            "The PDF has no text to read. A scan is a picture of a page, and FRIIS does not"
            " read images.",
        )
    if len(passages) > MAX_CHUNKS:
        raise Unreadable(
            "too_many_passages",
            f"The PDF has {len(passages)} passages; FRIIS stores {MAX_CHUNKS} at most.",
        )
    return Reading(count, passages)


def _limit_myself() -> None:  # pragma: no cover - it would limit the tests' own process
    """Before the file is opened: this process may use so much time and memory, and may
    write no file at all. Its answer goes down a pipe, which is no file. The OS stops it
    past the first two and refuses the third. A system that cannot set one of them leaves
    that one to the parent's clock. This is a limit on what a reader gone wrong can use
    and leave behind; it is no sandbox: the reader runs as the service's own user."""
    try:
        import resource  # noqa: PLC0415 - not on every platform
    except ImportError:
        return
    for limit, most in (
        (resource.RLIMIT_CPU, CPU_S),
        (resource.RLIMIT_AS, MEMORY_BYTES),
        (resource.RLIMIT_FSIZE, 0),
    ):
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(limit, (most, most))


def main() -> None:
    _limit_myself()
    try:
        reading = read_pdf(sys.stdin.buffer.read(MAX_BYTES + 1))
        reply: dict[str, Any] = {
            "pages": reading.pages,
            "passages": [
                [p.tail, p.section, p.title, p.page, p.kind, p.text, p.parent]
                for p in reading.passages
            ],
        }
    except Unreadable as refused:
        reply = {"refused": {"code": refused.code, "says": refused.says}}
    sys.stdout.write(json.dumps(reply))


if __name__ == "__main__":
    main()
