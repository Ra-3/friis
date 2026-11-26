"""Ingest the seven policy PDFs into citable chunks (Tracker Task 16, FR-13).

Tables are parsed first, as tables (pdfplumber), so a limit stays next to its
column headers: each table row becomes one chunk such as
"Tier: 4; Score Range: 66 – 80; Risk Level: High; …". Text outside tables is split
at the numbered section headings ("2. Risk Classification Tiers"): every section
gets one parent chunk (its heading and introduction, the "big" in small-to-big),
and each bullet or paragraph becomes a clause chunk under it.

A table cell too narrow for its text is clipped in the PDF, but its characters are
still there and run on into the next cell. Reading cells by position mixes the two
("miRtsisk Manager" for "Risk Manager"), so each cell is read by runs instead: the
characters of one PDF string, in drawing order, belong to the cell the string starts
in (`_cell_texts`, CR-17). A clipped cell gets its whole text back.

A sign is drawn in a font of signs: "≤" is the Symbol font's character 163, where a
text font has "£". The PDF library reads every font by the text table, so the signs
arrive as letters ("Low Target: £ 4%"). `read_signs` gives each character of a sign
font the sign it draws before any text is put together (F56).

Every chunk carries its document, section number, section title and page, so a
citation ("FRIIS-DOC-007 §2") always comes from the chunk, never from the model.
Chunk IDs are stable ("FRIIS-DOC-007:2:row:4"), and the corpus version is a hash
of the PDF bytes, so the same files always give the same chunks.
"""

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pdfplumber

from friis.settings import REPO_ROOT

DOCUMENTS_DIR = REPO_ROOT / "data" / "documents"
ChunkKind = Literal["section", "clause", "table_row"]

_HEADING = re.compile(r"^([1-9])\.\s+([A-Z].{2,90})$")
_NOISE = re.compile(r"Internal Use Only|\| v1\.0 \| 2025|^Page \d+$|Synthetic Data Page")
_BULLET = re.compile(r"^(\(cid:127\)|•|■)\s*")
# The fonts whose characters are signs, and what each one draws. Left is the letter
# the PDF library reads (it reads every font by the table for text), right is the sign
# on the page. Only the signs the seven documents use are listed: one that is not
# listed stops the ingestion, because a guess would be stored and quoted as policy.
SIGN_FONTS: dict[str, dict[str, str]] = {
    "Symbol": {
        "£": "≤",
        "‡": "≥",
        "ﬁ": "→",
        "s": "σ",
        "l": "λ",
        "-": "-",  # the minus sign, kept as the one on a keyboard: "(Rp-Rf)"
    },
    "ZapfDingbats": {"n": "■", "3": "✓", "7": "✗"},
}
TOUCHING = 0.1  # pt: characters of one string touch; a new string starts elsewhere
SAME_LINE = 1.0  # pt: a run continues only on its own baseline
LINE_SPREAD = 3.0  # pt: runs this close vertically are one line of a cell (signs, symbols)
WORD_GAP = 1.0  # pt: runs further apart than this are separate words
TEXT_START = 0.3  # pt: how close to a column's text start a new string begins
# Ligatures, expanded as pdfplumber's own text extraction does.
_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"})


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    section: str
    section_title: str
    page: int
    kind: ChunkKind
    text: str
    parent_id: str | None

    @property
    def citation(self) -> str:
        return f"{self.doc_id} §{self.section}"


@dataclass
class _Section:
    number: str
    title: str
    page: int
    intro: list[str] = field(default_factory=list)
    clauses: list[tuple[int, str]] = field(default_factory=list)
    rows: list[tuple[int, str]] = field(default_factory=list)


def doc_id_for(path: Path) -> str:
    """'07_Investment_Risk_Assessment_Framework.pdf' -> 'FRIIS-DOC-007'."""
    number = int(path.name.split("_", 1)[0])
    return f"FRIIS-DOC-{number:03d}"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("(cid:127)", "•")).strip()


def _row_text(header: list[str], row: list[str]) -> str:
    pairs = [f"{h}: {v}" if h else v for h, v in zip(header, row, strict=False) if v and v != h]
    return "; ".join(pairs)


Box = tuple[float, float, float, float]
Char = dict[str, Any]


class UnknownSign(Exception):
    """A sign font draws a character FRIIS has no reading for."""


def read_signs(chars: list[Char], where: str) -> None:
    """Give each character of a sign font the sign it draws, where it stands.

    It runs on a page's characters before any text is made of them, so a table cell
    and a line of text read the same sign. A font embedded as a subset is named
    "ABCDEF+Symbol": the name after the plus is the font.
    """
    for c in chars:
        font = c["fontname"].rsplit("+", 1)[-1]
        signs = SIGN_FONTS.get(font)
        if signs is None:
            continue
        if c["text"] not in signs:
            raise UnknownSign(
                f"{where}: the {font} font draws {c['text']!r}, and FRIIS has no reading for "
                "it. Look at the page and add the sign to SIGN_FONTS in retrieval/ingest.py."
            )
        c["text"] = signs[c["text"]]


def _runs(chars: list[Char]) -> list[list[Char]]:
    """The page's characters cut into the strings they were drawn as, in drawing order."""
    runs: list[list[Char]] = []
    for c in chars:
        last = runs[-1][-1] if runs else None
        if (
            last is None
            or abs(c["top"] - last["top"]) > SAME_LINE
            or abs(c["x0"] - last["x1"]) > TOUCHING
        ):
            runs.append([c])
        else:
            runs[-1].append(c)
    return runs


def _cell_of(c: Char, cells: list[tuple[int, int, Box]]) -> tuple[int, int, Box] | None:
    x, y = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
    return next(
        (cell for cell in cells if cell[2][0] <= x <= cell[2][2] and cell[2][1] <= y <= cell[2][3]),
        None,
    )


def _assemble(runs: list[list[Char]]) -> str:
    """A cell's runs as text: grouped into lines top to bottom, each read left to right."""
    lines: list[list[list[Char]]] = []
    for run in sorted(runs, key=lambda r: r[0]["top"]):
        if lines and abs(run[0]["top"] - lines[-1][0][0]["top"]) <= LINE_SPREAD:
            lines[-1].append(run)
        else:
            lines.append([run])
    words = []
    for line in lines:
        text, end = "", None
        for run in sorted(line, key=lambda r: r[0]["x0"]):
            if end is not None and run[0]["x0"] - end > WORD_GAP:
                text += " "
            text += "".join(c["text"] for c in run)
            end = run[-1]["x1"]
        words.append(text)
    return _clean(" ".join(words).translate(_LIGATURES))


def _cell_texts(page: Any, table: Any) -> list[list[str]]:
    """Each cell's text, with a clipped cell's overflow kept in its own cell (CR-17)."""
    cells = [
        (i, j, box) for i, row in enumerate(table.rows) for j, box in enumerate(row.cells) if box
    ]
    runs = _runs(page.chars)
    # Where a string's first character sits in its cell: the table's left padding.
    starts = [round(r[0]["x0"] - at[2][0], 1) for r in runs if (at := _cell_of(r[0], cells))]
    padding = max(set(starts), key=starts.count) if starts else 0.0
    homes = [(run, _cell_of(run[0], cells)) for run in runs]
    # Where strings start, per cell and line: overflow overlaps a cell's own string.
    begun: dict[tuple[int, int], list[float]] = {}
    for run, home in homes:
        if home is not None:
            begun.setdefault(home[:2], []).append(run[0]["top"])
    found: dict[tuple[int, int], list[list[Char]]] = {}
    for run, start in homes:
        if start is None:
            continue
        home, piece = start, [run[0]]
        for c in run[1:]:
            at = _cell_of(c, cells)
            # Two strings that happen to touch: cut where a column's text starts, unless
            # that cell has its own string on this line (then this is overflow over it).
            if (
                at
                and at[:2] != home[:2]
                and abs(c["x0"] - (at[2][0] + padding)) <= TEXT_START
                and not any(abs(top - c["top"]) <= SAME_LINE for top in begun.get(at[:2], []))
            ):
                found.setdefault(home[:2], []).append(piece)
                home, piece = at, []
            piece.append(c)
        found.setdefault(home[:2], []).append(piece)
    return [
        [_assemble(found.get((i, j), [])) for j in range(len(row.cells))]
        for i, row in enumerate(table.rows)
    ]


def _inside(line: dict[str, Any], boxes: list[tuple[float, float, float, float]]) -> bool:
    return any(
        x0 - 1 <= line["x0"] <= x1 and top - 1 <= line["top"] <= bottom + 1
        for x0, top, x1, bottom in boxes
    )


def parse_document(path: Path) -> list[Chunk]:
    """Every chunk of one PDF, in reading order."""
    doc_id = doc_id_for(path)
    sections: list[_Section] = []
    with pdfplumber.open(path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            # First, before the page's text is built: the library keeps one list of
            # characters for a page, and both the lines and the cells are read from it.
            read_signs(page.chars, f"{doc_id} page {page_number}")
            tables = [t for t in page.find_tables() if len(t.rows) > 1]
            events: list[tuple[float, str, Any]] = []
            for line in page.extract_text_lines():
                if not _inside(line, [t.bbox for t in tables]):
                    events.append((line["top"], "line", line["text"]))
            for table in tables:
                events.append((table.bbox[1], "table", _cell_texts(page, table)))
            for _top, kind, payload in sorted(events, key=lambda e: e[0]):
                if kind == "line":
                    text = _clean(payload)
                    if not text or _NOISE.search(text):
                        continue
                    heading = _HEADING.match(text)
                    if heading:
                        sections.append(_Section(heading[1], heading[2].strip(), page_number))
                    elif sections:
                        _add_line(sections[-1], text, page_number)
                elif sections:
                    rows = payload
                    header = rows[0]
                    for row in rows[1:]:
                        text = _row_text(header, row)
                        if text and not _NOISE.search(text):
                            sections[-1].rows.append((page_number, text))
    return _chunks(doc_id, sections)


def _add_line(section: _Section, text: str, page: int) -> None:
    bullet = _BULLET.match(text)
    if bullet:
        section.clauses.append((page, text[bullet.end() :]))
    elif section.clauses and not section.clauses[-1][1].endswith((".", ":")):
        last_page, last = section.clauses[-1]  # a clause wrapped onto the next line
        section.clauses[-1] = (last_page, f"{last} {text}")
    elif not section.clauses and not section.rows:
        section.intro.append(text)
    else:
        section.clauses.append((page, text))


def _chunks(doc_id: str, sections: list[_Section]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for s in sections:
        parent = f"{doc_id}:{s.number}"
        intro = " ".join(s.intro)
        chunks.append(
            Chunk(
                parent,
                doc_id,
                s.number,
                s.title,
                s.page,
                "section",
                f"{s.title}. {intro}".strip(),
                None,
            )
        )
        for n, (page, text) in enumerate(s.clauses, start=1):
            chunks.append(
                Chunk(
                    f"{parent}:clause:{n}", doc_id, s.number, s.title, page, "clause", text, parent
                )
            )
        for n, (page, text) in enumerate(s.rows, start=1):
            chunks.append(
                Chunk(
                    f"{parent}:row:{n}", doc_id, s.number, s.title, page, "table_row", text, parent
                )
            )
    return chunks


def corpus_version(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return f"corpus-{digest.hexdigest()[:12]}"


def parse_corpus(directory: Path = DOCUMENTS_DIR) -> tuple[str, list[Chunk]]:
    """The corpus version and every chunk of every PDF in the directory."""
    paths = sorted(directory.glob("*.pdf"))
    chunks = [chunk for path in paths for chunk in parse_document(path)]
    return corpus_version(paths), chunks
