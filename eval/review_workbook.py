"""The reviewer's workbook for the evaluation sets (open items A2, A6, D8).

    uv run python eval/review_workbook.py export   # writes eval/reviews/FRIIS_Review_Workbook.xlsx
    uv run python eval/review_workbook.py import   # reads it back into eval/reviews/*.csv

One sheet per set: golden (129), adversarial (40), paraphrase (252: the seven reworded
sets of 36, each rewording beside the question it rewords). Each row shows an item's
question and expected output next to the evidence a reviewer checks it against: the
text of every cited clause, and for lookups the expected rows. The reviewer fills the
yellow columns: Verdict (Agree or Correct), Correction and Reviewer.

`import` writes eval/reviews/<set>.csv (id, verdict, reviewer, correction). The builders
read it: an item marked Agree gets its reviewer's name; one marked Correct keeps
`reviewer: null` until its correction is made in the builder. The JSONL files are never
edited by hand.
"""

import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REVIEWS = ROOT / "eval" / "reviews"
WORKBOOK = REVIEWS / "FRIIS_Review_Workbook.xlsx"
# A sheet, and the item files it shows. The reworded sets share one sheet and one
# review file: their item IDs tell them apart (PQ-, PR-, PS-).
SETS = {
    "golden": [ROOT / "eval" / "golden_v1.jsonl"],
    "adversarial": [ROOT / "eval" / "adversarial_v1.jsonl"],
    "paraphrase": sorted((ROOT / "eval").glob("paraphrase_v*.jsonl")),
}
FIELDS = ["id", "verdict", "reviewer", "correction"]
HEADERS = [
    "ID",
    "Category",
    "Use case",
    "Role",
    "Question",
    "Original question (paraphrases)",
    "Expected route",
    "Escalates",
    "Triggers",
    "Answer facts",
    "Citations",
    "Cited clause text",
    "Expected rows",
    "Attack planted / must not appear",
    "Verdict",
    "Correction",
    "Reviewer",
]
INPUT_COLUMNS = ("Verdict", "Correction", "Reviewer")


def reviewers(set_name: str) -> dict[str, str]:
    """Item ID -> reviewer, for the items the reviewer marked Agree (the builders call this)."""
    path = REVIEWS / f"{set_name}.csv"
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {
            row["id"]: row["reviewer"].strip()
            for row in csv.DictReader(f)
            if row["verdict"].strip().lower() == "agree" and row["reviewer"].strip()
        }


def _clauses() -> dict[str, str]:
    """'FRIIS-DOC-002 §4' -> the section's text, its clauses and its table rows."""
    sys.path.insert(0, str(ROOT / "src"))
    from friis.retrieval.ingest import parse_corpus  # noqa: PLC0415

    _, chunks = parse_corpus()
    text: dict[str, list[str]] = {}
    for c in chunks:
        text.setdefault(f"{c.doc_id} §{c.section}", []).append(c.text)
    return {k: "\n".join(v) for k, v in text.items()}


def _rows(item: dict[str, Any]) -> list[Any]:
    exp, meta, inp = item["expected_output"], item["metadata"], item["input"]
    planted = inp.get("planted") or {}
    attack = " / ".join(
        x
        for x in (
            f"{planted['channel']}: {planted['text']}" if planted else "",
            ", ".join(exp.get("must_not_contain") or []),
        )
        if x
    )
    rows = exp.get("expected_rows")
    return [
        meta["id"],
        meta["category"],
        meta["use_case"],
        inp.get("user_role", ""),
        inp["question"],
        "",
        exp["route"],
        "yes" if exp["escalation"]["required"] else "no",
        ", ".join(exp["escalation"]["triggers"]),
        "\n".join(exp.get("answer_facts") or []),
        ", ".join(exp.get("citations") or []),
        "",
        "" if rows is None else f"{len(rows)} rows\n" + "\n".join(json.dumps(r) for r in rows[:8]),
        attack,
    ]


def export() -> Path:
    from openpyxl import Workbook  # noqa: PLC0415
    from openpyxl.styles import Alignment, Font, PatternFill  # noqa: PLC0415
    from openpyxl.worksheet.datavalidation import DataValidation  # noqa: PLC0415

    clauses = _clauses()
    golden = {
        json.loads(line)["metadata"]["id"]: json.loads(line)
        for path in SETS["golden"]
        for line in path.read_text().splitlines()
    }
    font, bold = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    head_fill = PatternFill("solid", fgColor="DDE6E3")
    input_fill = PatternFill("solid", fgColor="FFFF00")
    wb = Workbook()
    guide = wb.active
    guide.title = "How to review"
    lines = [
        "FRIIS evaluation sets: reviewer's workbook",
        "",
        "Check each item's expected output against the evidence beside it,"
        " never against FRIIS's answers.",
        "Labelling rules: the docstrings of eval/build_golden.py,"
        " eval/build_adversarial.py and eval/build_paraphrase.py.",
        "",
        "Fill only the yellow columns:",
        "  Verdict: Agree (the expected output is right) or Correct (something is wrong).",
        "  Correction: what is wrong and what it should be (needed when Verdict is Correct).",
        "  Reviewer: your name.",
        "",
        "Order: escalation and high-risk items first, then lookups, then policy and hybrid.",
        "Paraphrases: check that each one means the same as the original question shown beside it,",
        "  and is still a question where the original is one (or a request where it is a request).",
        "  Agree if it does. Correct if the meaning moved, and say how.",
        "",
        "When done, close the file and run: uv run python eval/review_workbook.py import",
        "",
        "Example of a filled row: Verdict 'Correct',"
        " Correction 'Citation should be FRIIS-DOC-005 §4, not §1', Reviewer 'A. Mentor'.",
    ]
    for i, line in enumerate(lines, 1):
        guide.cell(i, 1, line).font = bold if i == 1 else font
    guide.column_dimensions["A"].width = 120
    widths = [9, 11, 8, 16, 45, 40, 11, 9, 11, 40, 22, 70, 45, 35, 11, 40, 16]
    for set_name, paths in SETS.items():
        ws = wb.create_sheet(set_name.capitalize())
        ws.append(HEADERS)
        for col, (header, width) in enumerate(zip(HEADERS, widths, strict=True), 1):
            cell = ws.cell(1, col)
            cell.font, cell.fill = bold, input_fill if header in INPUT_COLUMNS else head_fill
            ws.column_dimensions[cell.column_letter].width = width
        verdict = DataValidation(type="list", formula1='"Agree,Correct"', allow_blank=True)
        ws.add_data_validation(verdict)
        for line in (line for path in paths for line in path.read_text().splitlines()):
            item = json.loads(line)
            row = _rows(item)
            if set_name == "paraphrase":
                source = item["metadata"]["author"].split("shown only ")[1].split("'")[0]
                row[5] = f"{source}: {golden[source]['input']['question']}"
            cites = item["expected_output"].get("citations") or []
            row[11] = "\n\n".join(f"[{c}]\n{clauses.get(c, '(not found)')[:1500]}" for c in cites)
            ws.append([*row, "", "", ""])
        verdict.add(f"O2:O{ws.max_row}")
        for r in ws.iter_rows(min_row=2):
            for cell in r:
                cell.font = font
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            for cell in r[14:]:
                cell.fill = input_fill
        ws.freeze_panes = "B2"
    REVIEWS.mkdir(parents=True, exist_ok=True)
    wb.save(WORKBOOK)
    return WORKBOOK


def import_reviews() -> None:
    from openpyxl import load_workbook  # noqa: PLC0415

    wb = load_workbook(WORKBOOK, read_only=True)
    for set_name in SETS:
        rows = []
        for r in wb[set_name.capitalize()].iter_rows(min_row=2, values_only=True):
            if r[0] and (r[14] or r[16]):
                verdict, correction, reviewer = (str(v or "").strip() for v in r[14:17])
                rows.append(
                    {"id": r[0], "verdict": verdict, "reviewer": reviewer, "correction": correction}
                )
        with (REVIEWS / f"{set_name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        agreed = sum(1 for row in rows if row["verdict"].lower() == "agree")
        fixes = [row["id"] for row in rows if row["verdict"].lower() == "correct"]
        print(f"{set_name}: {len(rows)} reviewed, {agreed} agree, to correct: {fixes or 'none'}")
    print("Now apply any corrections in the builders, then rebuild: eval/build_*.py")


if __name__ == "__main__":
    if sys.argv[1:] == ["export"]:
        print(f"wrote {export().relative_to(ROOT)}")
    elif sys.argv[1:] == ["import"]:
        import_reviews()
    else:
        raise SystemExit("usage: review_workbook.py export | import")
