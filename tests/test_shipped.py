"""The policy documents that ship with FRIIS, as files (ADR-020)."""

from pathlib import Path

import pytest

from friis.retrieval.ingest import DOCUMENTS_DIR
from friis.retrieval.shipped import shipped_files


def test_the_seven_are_found_by_their_ids():
    files = shipped_files()
    assert list(files) == [f"FRIIS-DOC-00{n}" for n in range(1, 8)]
    assert all(path.parent == DOCUMENTS_DIR and path.is_file() for path in files.values())
    assert files["FRIIS-DOC-006"].name == "06_Basel_III_Risk_Management_Summary.pdf"


def test_a_file_the_corpus_would_not_name_is_no_document(tmp_path: Path):
    """A note left in the directory, or a PDF with a name of its own, is never shown."""
    for name in ("07_Framework.pdf", "notes.pdf", "7_Short.pdf", "08_Draft.docx", ".hidden.pdf"):
        (tmp_path / name).write_bytes(b"%PDF-1.4")
    assert list(shipped_files(tmp_path)) == ["FRIIS-DOC-007"]


@pytest.mark.parametrize("missing", ["empty", "absent"])
def test_with_no_files_there_are_none(tmp_path: Path, missing: str):
    assert shipped_files(tmp_path if missing == "empty" else tmp_path / "nowhere") == {}
