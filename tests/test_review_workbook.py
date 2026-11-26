"""The reviewer's workbook (open items A2, A6, D8): export, import, and sign-off."""

import csv
import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
review_workbook = importlib.import_module("review_workbook")
openpyxl = pytest.importorskip("openpyxl")


@pytest.fixture
def workbook(tmp_path, monkeypatch):
    monkeypatch.setattr(review_workbook, "REVIEWS", tmp_path)
    monkeypatch.setattr(review_workbook, "WORKBOOK", tmp_path / "review.xlsx")
    return review_workbook.export()


def test_every_item_of_every_set_has_a_row_with_its_evidence(workbook):
    wb = openpyxl.load_workbook(workbook)
    # The three reworded sets share one sheet: 36 rewordings each (open item D8).
    assert [wb[s].max_row - 1 for s in ("Golden", "Adversarial", "Paraphrase")] == [120, 40, 108]
    for r in wb["Golden"].iter_rows(min_row=2, values_only=True):
        if r[10]:  # citations
            assert r[11] and "(not found)" not in r[11], r[0]
    reworded = list(wb["Paraphrase"].iter_rows(min_row=2, values_only=True))
    for r in reworded:
        assert r[5].startswith("GQ-"), r[0]  # the original question, to compare with
    assert [
        sum(r[0].startswith(letters) for r in reworded) for letters in ("PQ-", "PR-", "PS-")
    ] == [
        36,
        36,
        36,
    ]


def test_agreed_items_get_their_reviewer_and_corrected_ones_do_not(workbook, capsys):
    wb = openpyxl.load_workbook(workbook)
    ws = wb["Golden"]
    ws["O2"], ws["Q2"] = "Agree", "A. Mentor"
    ws["O3"], ws["P3"], ws["Q3"] = "Correct", "Citation should be §4", "A. Mentor"
    ws["O4"] = "Agree"  # no name: not a sign-off
    wb.save(workbook)
    review_workbook.import_reviews()
    rows = list(csv.DictReader((workbook.parent / "golden.csv").open()))
    assert [r["id"] for r in rows] == ["GQ-001", "GQ-002", "GQ-003"]
    assert review_workbook.reviewers("golden") == {"GQ-001": "A. Mentor"}
    assert review_workbook.reviewers("adversarial") == {}
    assert "to correct: ['GQ-002']" in capsys.readouterr().out


def test_with_no_reviews_the_sets_say_nobody_has_checked_them():
    """The committed sets carry reviewer: null until eval/reviews/<set>.csv names one."""
    for name, paths in review_workbook.SETS.items():
        signed = review_workbook.reviewers(name)
        for path in paths:
            for line in path.read_text().splitlines():
                meta = json.loads(line)["metadata"]
                assert meta["reviewer"] == signed.get(meta["id"]), meta["id"]
