"""The tracker script writes Sprint Plan statuses only to the row it was told about."""

import importlib.util

import pytest

from friis.settings import REPO_ROOT

_SPEC = importlib.util.spec_from_file_location(
    "update_tracker", REPO_ROOT / "scripts" / "update_tracker.py"
)
assert _SPEC and _SPEC.loader
tracker = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tracker)

STRINGS = ["Hybrid route: policy limit", "Not Started"]
SHEET = (
    '<sheetData><row r="49"><c r="D49" s="3" t="s"><v>0</v></c>'
    '<c r="G49" s="55" t="s"><v>1</v></c><c r="H49" s="56"/></row></sheetData>'
)
ENTRY = {"row": 49, "starts": "Hybrid route", "status": "Done", "evidence": "UC-03 & limits <live>"}


def test_status_and_evidence_are_written_to_the_named_row():
    sheet, report = tracker.set_activities(SHEET, STRINGS, [ENTRY])
    assert '<c r="G49" s="55" t="inlineStr"><is><t xml:space="preserve">Done</t></is></c>' in sheet
    assert "UC-03 &amp; limits &lt;live&gt;" in sheet  # escaped, style kept
    assert '<c r="H49" s="56" t="inlineStr">' in sheet
    assert report == ["Sprint Plan row 49: Done"]


def test_a_row_that_moved_is_refused():
    with pytest.raises(SystemExit, match="row 49 is not 'Escalation Manager'"):
        tracker.set_activities(SHEET, STRINGS, [ENTRY | {"starts": "Escalation Manager"}])


def test_only_the_sheet_dropdown_values_are_accepted():
    with pytest.raises(SystemExit, match="not one of"):
        tracker.set_activities(SHEET, STRINGS, [ENTRY | {"status": "Finished"}])


def test_every_sprint_plan_row_names_a_dropdown_status():
    import yaml

    rows = yaml.safe_load((REPO_ROOT / "docs/tracker/sprint-plan.yaml").read_text())["rows"]
    assert rows and all(r["status"] in tracker.STATUSES and r["evidence"] for r in rows)
    assert len({r["row"] for r in rows}) == len(rows)


REPORT = """| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | Faithfulness | — | — | 0 / 40 | not measured: needs an independent judge model (D3) |
| 4 | P95 latency (s) | <= 3.0 single route | 3.644 | 96 / 120 | fail |
| 12 | Escalation recall | == 1.0 | 1.000 | 60 / 120 | pass |
| 15 | Query routing accuracy | >= 0.95 | 1.000 | 120 / 120 | pass |"""
OTHER = REPORT.replace(
    "| 15 | Query routing accuracy | >= 0.95 | 1.000 | 120 / 120 | pass |",
    "| 15 | Query routing accuracy | >= 0.95 | 0.889 | 36 / 36 | fail |",
)


def test_slo_values_come_from_the_runs_not_from_the_sheet(tmp_path):
    (tmp_path / "a.md").write_text(REPORT)
    (tmp_path / "b.md").write_text(OTHER)
    spec = {
        "rows": [
            {"row": 3, "starts": "F", "slo": 1, "from": ["a"]},
            {"row": 6, "starts": "L", "slo": 4, "from": ["a"], "note": "From the laptop"},
            {"row": 14, "starts": "E", "slo": 12, "from": ["a", "b"]},
            {"row": 17, "starts": "Q", "slo": 15, "from": ["a", "b"]},
        ]
    }
    got = {
        e["row"]: (e["met"], e["achieved"])
        for e in tracker.slo_entries(spec, {"a": tmp_path / "a.md", "b": tmp_path / "b.md"})
    }
    assert got[3] == ("Not measured", "Not measured: needs an independent judge model (D3)")
    assert got[6] == ("No", "a 3.644 (96 items). From the laptop")
    assert got[14] == ("Yes", "a 1.000 (60 items); b 1.000 (60 items)")
    assert got[17] == ("No", "a 1.000 (120 items); b 0.889 (36 items)")  # one run failed


def test_every_slo_row_reads_a_named_report():
    import yaml

    spec = yaml.safe_load((REPO_ROOT / "docs/tracker/slo.yaml").read_text())
    reports = {name: REPO_ROOT / path for name, path in spec["reports"].items()}
    entries = tracker.slo_entries(spec, reports)
    assert len(entries) == 19 and all(e["met"] in tracker.MET for e in entries)


def test_golden_counts_on_the_finance_scope_sheet_match_the_golden_file():
    import collections
    import json

    import yaml

    scope = yaml.safe_load((REPO_ROOT / "docs/tracker/finance-scope.yaml").read_text())
    lines = (REPO_ROOT / "eval/golden_v1.jsonl").read_text().splitlines()
    counted = collections.Counter(json.loads(line)["metadata"]["category"] for line in lines)
    assert {r["category"]: r["drafted"] for r in scope["golden_drafted"]} == dict(counted)


def test_a_number_is_written_as_a_number():
    sheet = '<row r="60"><c r="A60" s="1" t="s"><v>0</v></c><c r="G60" s="67"><v>1</v></c></row>'
    entry = {"row": 60, "starts": "Hybrid", "drafted": 36}
    written, _ = tracker.write_rows(
        sheet, STRINGS, [entry], label="t", key="A", columns={"G": "drafted"}, allowed={}
    )
    assert '<c r="G60" s="67"><v>36</v></c>' in written


TASK_ROW = (
    '<row r="43"><c r="B43" s="1" t="s"><v>0</v></c><c r="C43" s="43" t="s"><v>1</v></c>'
    '<c r="D43" s="44"/><c r="E43" s="44"/></row>'
)


def test_a_started_task_moves_from_to_do_to_in_progress_and_a_done_one_cannot():
    strings = ["Task 34", "Multi-Agent Orchestration"]
    sheet, report = tracker.mark_in_progress(TASK_ROW, strings, [34])
    assert '<c r="C43" s="43"/>' in sheet and '<c r="D43" s="44" t="s"><v>1</v></c>' in sheet
    assert report == ["Task 34: in progress, Multi-Agent Orchestration"]
    done = TASK_ROW.replace('<c r="E43" s="44"/>', '<c r="E43" s="45" t="s"><v>1</v></c>')
    with pytest.raises(SystemExit, match="is done"):
        tracker.mark_in_progress(done, strings, [34])
