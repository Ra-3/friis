"""Ingest the seven policy PDFs into citable chunks (Tracker Task 16, FR-13).

Tables are parsed first, as tables (pdfplumber), so a limit stays next to its
column headers: each table row becomes one chunk such as
"Tier: 4; Score Range: 66 – 80; Risk Level: High; …". Text outside tables is split
at the numbered section headings ("2. Risk Classification Tiers"): every section
gets one parent chunk (its heading and introduction, the "big" in small-to-big),
and each bullet or paragraph becomes a clause chunk under it.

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
_BULLET = re.compile(r"^(\(cid:127\)|•|■|n )\s*")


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
            tables = [t for t in page.find_tables() if len(t.extract()) > 1]
            events: list[tuple[float, str, Any]] = []
            for line in page.extract_text_lines():
                if not _inside(line, [t.bbox for t in tables]):
                    events.append((line["top"], "line", line["text"]))
            for table in tables:
                events.append((table.bbox[1], "table", table.extract()))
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
                    rows = [[_clean(c or "") for c in row] for row in payload]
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
