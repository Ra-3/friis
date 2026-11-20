"""Update the progress tracker: mark tasks done and write the "Open Items" sheet.

    uv run python scripts/update_tracker.py --done 15 16 18 19 20 --in-progress 34

The workbook is edited at the XML level, because re-saving it with openpyxl drops its
conditional-formatting extensions. A done task's text moves to the Tracker sheet's
Done column (column G then says "Done" by formula). The Sprint Plan sheet's Status
and Remarks come from docs/tracker/sprint-plan.yaml, the SLO sheet's Achieved Value
and Met? from the evaluation reports that docs/tracker/slo.yaml names (never typed in), and Finance Scope's statuses and golden-set
counts from docs/tracker/finance-scope.yaml. The Open Items sheet is
rebuilt from docs/tracker/open-items.yaml with the Tracker sheet's own header and
body styles. Excel recalculates on open (fullCalcOnLoad).

It refuses to run while Excel has the file open (a "~$" lock file next to it):
Excel would overwrite the change when it next saves. With --sync (the default) the
Downloads copy is replaced with the result, so the two copies stay the same.
"""

import argparse
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import yaml

ROOT = Path(__file__).resolve().parents[1]
TRACKER = ROOT / "docs" / "tracker" / "FinalProgressTracker_Finance.xlsx"
DOWNLOADS = Path.home() / "Downloads" / TRACKER.name
OPEN_ITEMS = ROOT / "docs" / "tracker" / "open-items.yaml"
SPRINT_PLAN = ROOT / "docs" / "tracker" / "sprint-plan.yaml"
SLOS = ROOT / "docs" / "tracker" / "slo.yaml"
FINANCE_SCOPE = ROOT / "docs" / "tracker" / "finance-scope.yaml"
SHEET_NAME = "Open Items"
COLUMNS = [
    ("ID", 7),
    ("Kind", 11),
    ("Item", 44),
    ("Unblocks", 60),
    ("How", 60),
    ("Task", 10),
    ("Status", 10),
]


def locked(path: Path) -> bool:
    return (path.parent / f"~${path.name}").exists()


def _sheet_path(files: dict[str, bytes], name: str) -> str | None:
    workbook = files["xl/workbook.xml"].decode()
    match = re.search(rf'<sheet name="{re.escape(name)}" sheetId="\d+" r:id="(rId\d+)"/>', workbook)
    if not match:
        return None
    rels = files["xl/_rels/workbook.xml.rels"].decode()
    target = re.search(rf'Id="{match[1]}" [^>]*Target="([^"]+)"', rels)
    return f"xl/{target[1]}" if target else None


def mark_done(sheet: str, strings: list[str], tasks: list[int]) -> tuple[str, list[str]]:
    """Move each task's text to the Done column; returns the sheet and what moved."""
    moved = []
    for task in tasks:
        label = f"Task {task}"
        for row in re.finditer(r'<row r="(\d+)"[^>]*>.*?</row>', sheet, re.S):
            r, xml = row[1], row[0]
            b = re.search(rf'<c r="B{r}"[^>]*t="s"><v>(\d+)</v></c>', xml)
            if not b or strings[int(b[1])] != label:
                continue
            done = re.search(rf'<c r="E{r}" s="\d+" t="s"><v>(\d+)</v></c>', xml)
            if done:  # already done
                moved.append(f"{label}: already done")
                break
            index, new = None, xml
            for col in "CD":
                cell = re.search(rf'<c r="{col}{r}" s="(\d+)" t="s"><v>(\d+)</v></c>', new)
                if cell:
                    index = cell[2]
                    new = new.replace(cell[0], f'<c r="{col}{r}" s="{cell[1]}"/>')
            if index is None:
                raise SystemExit(f"{label}: no text in To-Do or In-Progress to move")
            new = re.sub(
                rf'<c r="E{r}" s="\d+"/>', f'<c r="E{r}" s="45" t="s"><v>{index}</v></c>', new
            )
            new = re.sub(rf'(<c r="G{r}"[^>]*>.*?<v>)[^<]*(</v></c>)', r"\1Done\2", new)
            sheet = sheet.replace(xml, new)
            moved.append(f"{label}: {strings[int(index)]}")
            break
        else:
            raise SystemExit(f"{label} not found on the Tracker sheet")
    return sheet, moved


STATUSES = ("Not Started", "In Progress", "Done", "Blocked")  # the sheets' dropdowns
MET = ("Yes", "No", "Not measured")


def _text(cell: str, strings: list[str]) -> str:
    shared = re.search(r't="s"><v>(\d+)</v>', cell)
    if shared:
        return strings[int(shared[1])]
    return escape_back(re.sub(r"<[^>]+>", "", cell))


def escape_back(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def write_rows(
    sheet: str,
    strings: list[str],
    entries: list[dict[str, Any]],
    *,
    label: str,
    key: str,
    columns: dict[str, str],
    allowed: dict[str, tuple[str, ...]],
) -> tuple[str, list[str]]:
    """Write fields of the listed rows into their cells, keeping each cell's style.

    A row whose `key` column does not start with the entry's `starts` is refused: the
    sheet moved, and writing by row number would change the wrong line.
    """
    report = []
    for entry in entries:
        r = int(entry["row"])
        for field, values in allowed.items():
            if entry[field] not in values:
                raise SystemExit(f"row {r}: {entry[field]!r} is not one of {', '.join(values)}")
        row = re.search(rf'<row r="{r}"[^>]*>.*?</row>', sheet, re.S)
        named = row and re.search(rf'<c r="{key}{r}"[^>]*>.*?</c>', row[0], re.S)
        if not row or not named or not _text(named[0], strings).startswith(entry["starts"]):
            raise SystemExit(f"row {r} is not {entry['starts']!r}: nothing changed")
        new = row[0]
        for col, field in columns.items():
            cell = re.search(rf'<c r="{col}{r}" s="(\d+)"(?: t="\w+")?(?:/>|>.*?</c>)', new, re.S)
            if not cell:
                raise SystemExit(f"row {r}: no {col} cell")
            value, style = entry[field], int(cell[1])
            written = (
                f'<c r="{col}{r}" s="{style}"><v>{value}</v></c>'  # a number stays a number
                if isinstance(value, int) and not isinstance(value, bool)
                else _cell(f"{col}{r}", str(value), style)
            )
            new = new.replace(cell[0], written)
        sheet = sheet.replace(row[0], new)
        report.append(f"{label} row {r}: {entry[next(iter(columns.values()))]}")
    return sheet, report


def set_activities(
    sheet: str, strings: list[str], rows: list[dict[str, Any]]
) -> tuple[str, list[str]]:
    """Sprint Plan: Status (G) and Remarks (H), checked against the Activity (D)."""
    return write_rows(
        sheet,
        strings,
        rows,
        label="Sprint Plan",
        key="D",
        columns={"G": "status", "H": "evidence"},
        allowed={"status": STATUSES},
    )


_SLO_ROW = re.compile(r"^\| (\d+) \| [^|]+\| [^|]+\| ([^|]+) \| (\d+) / \d+ \| ([^|]+) \|$")


def read_slos(report: str) -> dict[int, tuple[str, int, str]]:
    """The SLO table of an evaluation report: number -> (value, items measured, status)."""
    found = {}
    for line in report.splitlines():
        row = _SLO_ROW.match(line.strip())
        if row:
            found[int(row[1])] = (row[2].strip(), int(row[3]), row[4].strip())
    return found


def slo_entries(spec: dict[str, Any], reports: dict[str, Path]) -> list[dict[str, Any]]:
    """Each SLO row's Achieved Value and Met?, worked out from the named runs.

    Met is Yes when every run that measured the SLO passed it, No when one failed, and
    "Not measured" when none measured it (the first run's reason is shown).
    """
    tables = {name: read_slos(path.read_text(encoding="utf-8")) for name, path in reports.items()}
    entries = []
    for row in spec["rows"]:
        parts, statuses, reason = [], [], ""
        for name in row["from"]:
            if row["slo"] not in tables[name]:
                raise SystemExit(f"SLO {row['slo']} is not in the {name} report")
            value, items, status = tables[name][row["slo"]]
            if status.startswith("not measured"):
                reason = reason or status[:1].upper() + status[1:]
                continue
            parts.append(f"{name} {value} ({items} items)")
            statuses.append(status)
        met = "Not measured" if not statuses else "Yes" if set(statuses) == {"pass"} else "No"
        achieved = "; ".join(parts) or reason
        if row.get("note"):
            achieved += f". {row['note']}"
        entries.append(
            {"row": row["row"], "starts": row["starts"], "achieved": achieved, "met": met}
        )
    return entries


def set_slos(sheet: str, strings: list[str], rows: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """SLO: Achieved Value (F) and Met? (G), checked against the SLO metric (B)."""
    return write_rows(
        sheet,
        strings,
        rows,
        label="SLO",
        key="B",
        columns={"F": "achieved", "G": "met"},
        allowed={"met": MET},
    )


def set_finance_scope(
    sheet: str, strings: list[str], scope: dict[str, list[dict[str, Any]]]
) -> tuple[str, list[str]]:
    """Finance Scope: conflict and dataset-issue Status (G), golden-set Drafted (G)."""
    sheet, report = write_rows(
        sheet,
        strings,
        scope["statuses"],
        label="Finance Scope",
        key="A",
        columns={"G": "status"},
        allowed={"status": ("Open", "Decided", "Fixed")},
    )
    sheet, drafted = write_rows(
        sheet,
        strings,
        scope["golden_drafted"],
        label="Finance Scope",
        key="A",
        columns={"G": "drafted"},
        allowed={},
    )
    return sheet, report + drafted


def mark_in_progress(sheet: str, strings: list[str], tasks: list[int]) -> tuple[str, list[str]]:
    """Move each task's text from To-Do (C) to In-Progress (D); a done task is refused."""
    moved = []
    for task in tasks:
        label = f"Task {task}"
        for row in re.finditer(r'<row r="(\d+)"[^>]*>.*?</row>', sheet, re.S):
            r, xml = row[1], row[0]
            b = re.search(rf'<c r="B{r}"[^>]*t="s"><v>(\d+)</v></c>', xml)
            if not b or strings[int(b[1])] != label:
                continue
            if re.search(rf'<c r="E{r}" s="\d+" t="s">', xml):
                raise SystemExit(f"{label} is done; it cannot move back to In-Progress")
            if re.search(rf'<c r="D{r}" s="\d+" t="s">', xml):
                moved.append(f"{label}: already in progress")
                break
            todo = re.search(rf'<c r="C{r}" s="(\d+)" t="s"><v>(\d+)</v></c>', xml)
            target = re.search(rf'<c r="D{r}" s="(\d+)"/>', xml)
            if not todo or not target:
                raise SystemExit(f"{label}: no To-Do text to move")
            new = xml.replace(todo[0], f'<c r="C{r}" s="{todo[1]}"/>').replace(
                target[0], f'<c r="D{r}" s="{target[1]}" t="s"><v>{todo[2]}</v></c>'
            )
            sheet = sheet.replace(xml, new)
            moved.append(f"{label}: in progress, {strings[int(todo[2])]}")
            break
        else:
            raise SystemExit(f"{label} not found on the Tracker sheet")
    return sheet, moved


def _cell(ref: str, text: str, style: int) -> str:
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>'


def open_items_sheet(items: list[dict[str, str]], header_style: int, body_style: int) -> str:
    letters = "ABCDEFG"
    rows = [
        '<row r="1">'
        + "".join(_cell(f"{letters[i]}1", h, header_style) for i, (h, _) in enumerate(COLUMNS))
        + "</row>"
    ]
    for n, item in enumerate(items, start=2):
        values = [
            item["id"],
            item["kind"],
            item["item"],
            item["unblocks"],
            item["how"],
            str(item["task"]),
            item.get("status", "Open"),
        ]
        rows.append(
            f'<row r="{n}">'
            + "".join(_cell(f"{letters[i]}{n}", v, body_style) for i, v in enumerate(values))
            + "</row>"
        )
    cols = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, (_, w) in enumerate(COLUMNS, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f"<cols>{cols}</cols><sheetData>{''.join(rows)}</sheetData>"
        f'<autoFilter ref="A1:G{len(items) + 1}"/></worksheet>'
    )


def add_sheet(files: dict[str, bytes], name: str, xml: str) -> str:
    """Add (or replace) a worksheet; returns its part name."""
    existing = _sheet_path(files, name)
    if existing:
        files[existing] = xml.encode()
        return existing
    workbook = files["xl/workbook.xml"].decode()
    rels = files["xl/_rels/workbook.xml.rels"].decode()
    sheet_id = max(int(i) for i in re.findall(r'sheetId="(\d+)"', workbook)) + 1
    rid = max(int(i) for i in re.findall(r'Id="rId(\d+)"', rels)) + 1
    number = max(int(i) for i in re.findall(r"worksheets/sheet(\d+)\.xml", rels)) + 1
    part = f"xl/worksheets/sheet{number}.xml"
    workbook = workbook.replace(
        "</sheets>", f'<sheet name="{escape(name)}" sheetId="{sheet_id}" r:id="rId{rid}"/></sheets>'
    )
    rels = rels.replace(
        "</Relationships>",
        f'<Relationship Id="rId{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{number}.xml"/></Relationships>',
    )
    types = (
        files["[Content_Types].xml"]
        .decode()
        .replace(
            "</Types>",
            f'<Override PartName="/{part}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        )
    )
    app = files["docProps/app.xml"].decode()
    titles = re.search(r'<TitlesOfParts><vt:vector size="(\d+)" baseType="lpstr">', app)
    if titles:
        size = int(titles[1])
        app = app.replace(
            titles[0], f'<TitlesOfParts><vt:vector size="{size + 1}" baseType="lpstr">'
        )
        app = app.replace(
            "</vt:vector></TitlesOfParts>",
            f"<vt:lpstr>{escape(name)}</vt:lpstr></vt:vector></TitlesOfParts>",
        )
        app = re.sub(
            r"(<vt:lpstr>Worksheets</vt:lpstr></vt:variant><vt:variant><vt:i4>)(\d+)(</vt:i4>)",
            lambda m: f"{m[1]}{int(m[2]) + 1}{m[3]}",
            app,
        )
    files.update(
        {
            "xl/workbook.xml": workbook.encode(),
            "xl/_rels/workbook.xml.rels": rels.encode(),
            "[Content_Types].xml": types.encode(),
            "docProps/app.xml": app.encode(),
            part: xml.encode(),
        }
    )
    return part


def update(
    path: Path,
    done: list[int],
    items: list[dict[str, str]],
    activities: list[dict[str, Any]] | None = None,
    slos: list[dict[str, Any]] | None = None,
    scope: dict[str, list[dict[str, Any]]] | None = None,
    in_progress: list[int] | None = None,
) -> list[str]:
    with zipfile.ZipFile(path) as z:
        order = z.namelist()
        files = {n: z.read(n) for n in order}
    strings = [
        re.sub(r"<[^>]+>", "", s)
        for s in re.findall(r"<si>(.*?)</si>", files["xl/sharedStrings.xml"].decode(), re.S)
    ]
    strings = [s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">") for s in strings]
    tracker = _sheet_path(files, "Tracker")
    if tracker is None:
        raise SystemExit("no Tracker sheet")
    sheet, report = mark_done(files[tracker].decode(), strings, done)
    sheet, started = mark_in_progress(sheet, strings, in_progress or [])
    report += started
    files[tracker] = sheet.encode()
    plan = _sheet_path(files, "Sprint Plan")
    if activities and plan is not None:
        written, lines = set_activities(files[plan].decode(), strings, activities)
        files[plan] = written.encode()
        report += lines
    slo = _sheet_path(files, "SLO")
    if slos and slo is not None:
        written, lines = set_slos(files[slo].decode(), strings, slos)
        files[slo] = written.encode()
        report += lines
    finance = _sheet_path(files, "Finance Scope")
    if scope and finance is not None:
        written, lines = set_finance_scope(files[finance].decode(), strings, scope)
        files[finance] = written.encode()
        report += lines
    header = re.search(r'<c r="A4" s="(\d+)"', sheet)
    body = re.search(r'<c r="C5" s="(\d+)"', sheet)
    part = add_sheet(
        files,
        SHEET_NAME,
        open_items_sheet(items, int(header[1]) if header else 0, int(body[1]) if body else 0),
    )
    workbook = files["xl/workbook.xml"].decode()
    if "fullCalcOnLoad" not in workbook:
        files["xl/workbook.xml"] = re.sub(
            r"<calcPr([^/]*)/>", r'<calcPr\1 fullCalcOnLoad="1"/>', workbook
        ).encode()
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False, dir=path.parent) as tmp:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name in order + [part] * (part not in order):
                z.writestr(name, files[name])
    Path(tmp.name).replace(path)
    return report + [f"{SHEET_NAME}: {len(items)} items"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--done", type=int, nargs="*", default=[])
    parser.add_argument("--in-progress", type=int, nargs="*", default=[])
    parser.add_argument("--path", type=Path, default=TRACKER)
    parser.add_argument("--no-sync", action="store_true")
    parser.add_argument(
        "--report",
        action="append",
        default=[],
        metavar="NAME=PATH",
        help="read the SLO values from another run, e.g. golden=eval/reports/x.md",
    )
    args = parser.parse_args()
    if locked(args.path):
        print(
            f"{args.path.name} is open in Excel; close it and run again (nothing changed).",
            file=sys.stderr,
        )
        return 1
    items = yaml.safe_load(OPEN_ITEMS.read_text(encoding="utf-8"))["items"]
    activities = yaml.safe_load(SPRINT_PLAN.read_text(encoding="utf-8"))["rows"]
    spec = yaml.safe_load(SLOS.read_text(encoding="utf-8"))
    reports = {name: ROOT / path for name, path in spec["reports"].items()}
    for override in args.report:
        name, _, path = override.partition("=")
        if name not in reports or not path:
            raise SystemExit(f"--report {override!r}: use one of {', '.join(reports)}=PATH")
        reports[name] = Path(path)
    slos = slo_entries(spec, reports)
    scope = yaml.safe_load(FINANCE_SCOPE.read_text(encoding="utf-8"))
    for line in update(args.path, args.done, items, activities, slos, scope, args.in_progress):
        print(line)
    if not args.no_sync and args.path == TRACKER and DOWNLOADS.exists():
        if locked(DOWNLOADS):
            print("the Downloads copy is open in Excel; not synced", file=sys.stderr)
            return 1
        shutil.copy2(TRACKER, DOWNLOADS)
        print(f"synced {DOWNLOADS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
