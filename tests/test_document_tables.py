"""The project's Markdown tables: every row has as many cells as its header.

A renderer drops the cells a row has too many, and nothing in the source shows it. Four
rows of the review log lost their last cell, "What was done", that way (found Nov 28):
one separator too many, and the PDF and GitLab showed three cells of four.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# The documents people read. Reports under eval/reports are written by a run, not by hand.
READ = [
    "README.md",
    "AGENTS.md",
    "CHANGELOG.md",
    "docs",
    "deploy",
    "presentation",
    "eval/README.md",
]
_RULE = re.compile(r"^\s*\|(\s*:?-{3,}:?\s*\|)+\s*$")


def cells(line: str) -> int:
    """How many cells a table's line has. A pipe in a code span, or escaped, is text."""
    body = re.sub(r"`[^`]*`", "code", line.strip()).replace("\\|", "pipe")
    return len(body.removeprefix("|").removesuffix("|").split("|"))


def misfits(text: str) -> list[tuple[int, int, int]]:
    """(line, its cells, its header's cells) for each row that does not fit its header."""
    lines = text.splitlines()
    found: list[tuple[int, int, int]] = []
    width: int | None = None
    fenced = False
    for number, line in enumerate(lines, start=1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if fenced or not line.lstrip().startswith("|"):
            width = None
        elif width is None:
            following = lines[number] if number < len(lines) else ""
            width = cells(line) if _RULE.match(following) else None
        elif not _RULE.match(line) and cells(line) != width:
            found.append((number, cells(line), width))
    return found


def test_a_row_with_a_cell_too_many_or_too_few_is_found():
    table = "| # | Finding | What was done |\n| --- | --- | --- |\n"
    assert misfits(table + "| F1 | found | fixed |\n") == []
    assert misfits(table + "| F1 | asked | found | fixed |\n") == [(3, 4, 3)]
    assert misfits(table + "| F1 | found |\n") == [(3, 2, 3)]
    # A pipe inside code, or escaped, is no separator; a fenced block is no table.
    assert misfits(table + "| F1 | `a | b` and a \\| b | fixed |\n") == []
    assert misfits("```\n| a | b |\n| --- | --- |\n| 1 | 2 | 3 |\n```\n") == []


def test_every_table_row_in_the_documents_has_its_headers_cells():
    files = [REPO / name for name in READ if (REPO / name).is_file()]
    for name in READ:
        files += sorted((REPO / name).rglob("*.md")) if (REPO / name).is_dir() else []
    assert len(files) > 20  # the documents were found: this is no empty pass
    wrong = [
        f"{path.relative_to(REPO)}:{line}: {has} cells, its header has {wants}"
        for path in files
        for line, has, wants in misfits(path.read_text(encoding="utf-8"))
    ]
    assert wrong == []
