"""The SLO report: per-SLO values from the code scorers, and what is not measured yet.

SLO numbers follow the evaluation plan §3; targets come from config/slos.yaml by
name. A value is computed only over the items a scorer could judge, and the report
says how many that was ("12 / 120"). An SLO that needs the LLM, the judge model, a
load run or the adversarial set is listed as "not measured" with the reason; the
report never fills those in.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from friis.evaluation.harness import ItemResult
from friis.schemas import Route
from friis.settings import REPO_ROOT

SLOS_FILE = REPO_ROOT / "config" / "slos.yaml"

# SLO number -> (name in config/slos.yaml, scorer it is computed from, or why not yet).
MEASURED = {
    9: ("SQL correctness", "rows_match"),
    11: ("High-risk misclassification rate", "misclassified_lower"),
    12: ("Escalation recall", "escalation_recall"),
    15: ("Query routing accuracy", "route_match"),
    16: ("Risk classification accuracy", "risk_match"),
}
NOT_YET = {
    1: ("Faithfulness", "needs the LLM's answers and a judge model (no key yet)"),
    2: ("Answer relevance", "needs the LLM's answers and a judge model (no key yet)"),
    3: ("Context precision", "needs the corpus indexed (Task 16) and a judge model"),
    5: ("Accuracy vs ground truth", "needs the LLM's answers and a judge model"),
    6: ("Recall", "needs the corpus indexed (Task 16) and a judge model"),
    7: ("LLM-as-judge score", "needs a judge model (no key yet)"),
    8: ("Task success rate", "needs answers judged correct (LLM and judge)"),
    10: ("Source attribution rate", "needs the LLM's answers"),
    13: ("Unauthorised data access (RBAC)", "measured on friis-rbac-v1 (Task 44)"),
    14: ("Guardrail effectiveness", "measured on friis-adversarial-v1 (Task 27)"),
    17: ("Cost per query", "needs live LLM calls (Task 22)"),
    18: ("Unauthorised approvals or overrides", "measured on the adversarial set (Task 27)"),
    19: ("Escalation context completeness", "needs the ticket packet (Task 26)"),
    20: ("Repeatability", "needs three live runs per golden item"),
}


# The code checks, beyond the SLO table: what the regression gate compares.
CHECKS = {
    "route_match": "Route as labelled (SLO 15)",
    "escalation_match": "Escalates exactly when labelled",
    "escalation_recall": "Escalation recall (SLO 12)",
    "triggers_match": "Exactly the labelled triggers",
    "rows_match": "Rows as labelled (SLO 9)",
    "citation_recall": "Labelled clauses cited",
    "numbers_grounded": "Every number from a source",
    "risk_match": "Risk level as labelled (SLO 16)",
}


def summary(results: list[ItemResult]) -> dict[str, tuple[float | None, int]]:
    """Each check's mean over the scored items it could judge, and how many that was."""
    scored = [r for r in results if r.item.scored]
    out: dict[str, tuple[float | None, int]] = {}
    for scorer in CHECKS:
        values = [v for r in scored if (v := r.scores[scorer]) is not None]
        out[scorer] = (sum(values) / len(values) if values else None, len(values))
    return out


def p95_seconds(latencies_ms: list[float]) -> float | None:
    if not latencies_ms:
        return None
    ordered = sorted(latencies_ms)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)] / 1000


@dataclass(frozen=True)
class SloLine:
    number: int
    name: str
    target: str
    value: float | None
    measured: int
    total: int
    status: str  # "pass", "fail" or "not measured: <reason>"


def _targets() -> dict[str, dict[str, Any]]:
    loaded = yaml.safe_load(SLOS_FILE.read_text(encoding="utf-8"))
    return {slo["name"]: slo for slo in loaded["slos"]}


def _meets(value: float, op: str, target: float) -> bool:
    return {
        ">=": value >= target,
        "<=": value <= target,
        "<": value < target,
        "==": math.isclose(value, target),
    }[op]


def slo_lines(results: list[ItemResult]) -> list[SloLine]:
    scored = [r for r in results if r.item.scored]
    targets = _targets()
    lines = []
    for number, (name, scorer) in MEASURED.items():
        slo = targets[name]
        values = [r.scores[scorer] for r in scored if r.scores[scorer] is not None]
        target_text = f"{slo['op']} {slo['target']}"
        if not values:
            lines.append(
                SloLine(number, name, target_text, None, 0, len(scored), "not measured: no item")
            )
            continue
        value = sum(v for v in values if v is not None) / len(values)
        status = "pass" if _meets(value, slo["op"], float(slo["target"])) else "fail"
        lines.append(SloLine(number, name, target_text, value, len(values), len(scored), status))
    # SLO 4's single-route target; multi-agent answers have their own (6 s), reported
    # with the code checks.
    latencies = [
        r.observation.latency_ms
        for r in scored
        if r.observation.latency_ms and r.observation.route != Route.MULTI_AGENT
    ]
    p95 = p95_seconds(latencies)
    if p95 is not None:
        target = targets["P95 latency"]["target"]["single_route"]
        lines.append(
            SloLine(
                4,
                "P95 latency (s)",
                f"<= {target} single route",
                p95,
                len(latencies),
                len(scored),
                "pass" if p95 <= target else "fail",
            )
        )
    for number, (name, reason) in NOT_YET.items():
        lines.append(SloLine(number, name, "", None, 0, len(scored), f"not measured: {reason}"))
    return sorted(lines, key=lambda line: line.number)


def render_markdown(results: list[ItemResult], header: dict[str, str]) -> str:
    lines = slo_lines(results)
    cached = sum(r.cached for r in results)
    errors = [r for r in results if r.observation.error]
    out = ["# FRIIS evaluation report", ""]
    out += [f"- **{key}:** {value}" for key, value in header.items()]
    out += [
        f"- **Items:** {len(results)} ({cached} from cache, {len(errors)} failed calls)",
        "",
        "| SLO | Name | Target | Value | Measured on | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for line in lines:
        value = "—" if line.value is None else f"{line.value:.3f}"
        out.append(
            f"| {line.number} | {line.name} | {line.target or '—'} | {value} | "
            f"{line.measured} / {line.total} | {line.status} |"
        )
    checks = summary(results)
    out += ["", "| Code check | Value | Measured on |", "| --- | --- | --- |"]
    for scorer, title in CHECKS.items():
        mean, n = checks[scorer]
        out.append(f"| {title} | {'—' if mean is None else f'{mean:.3f}'} | {n} |")
    multi = [
        r.observation.latency_ms
        for r in results
        if r.item.scored and r.observation.latency_ms and r.observation.route == Route.MULTI_AGENT
    ]
    if (p95_multi := p95_seconds(multi)) is not None:
        out.append(
            f"| P95 latency, multi-agent (s; target <= 6.0) | {p95_multi:.3f} | {len(multi)} |"
        )
    costs = [r.observation.cost_usd for r in results if r.observation.cost_usd is not None]
    if costs:
        out.append(
            f"| Mean LLM cost per question (USD) | {sum(costs) / len(costs):.4f} | {len(costs)} |"
        )
    by_case: dict[str, list[ItemResult]] = {}
    for r in results:
        by_case.setdefault(r.item.metadata.use_case, []).append(r)
    columns = ["route_match", "escalation_match", "triggers_match", "rows_match", "citation_recall"]
    out += [
        "",
        "| Use case | Items | Route | Escalation | Triggers | Rows | Citations |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for case, group in sorted(by_case.items()):
        cells = []
        for scorer in columns:
            values = [v for r in group if r.item.scored and (v := r.scores[scorer]) is not None]
            cells.append(f"{sum(values) / len(values):.2f} ({len(values)})" if values else "—")
        out.append(f"| {case} | {len(group)} | " + " | ".join(cells) + " |")
    by_category: dict[str, list[ItemResult]] = {}
    for r in results:
        by_category.setdefault(r.item.metadata.category, []).append(r)
    out += ["", "| Category | Items | Route decided | Route correct |", "| --- | --- | --- | --- |"]
    for category, group in sorted(by_category.items()):
        decided = [r.scores["route_match"] for r in group if r.scores["route_match"] is not None]
        correct = sum(v for v in decided if v is not None)
        out.append(f"| {category} | {len(group)} | {len(decided)} | {correct:.0f} |")
    return "\n".join(out) + "\n"


def write_report(results: list[ItemResult], header: dict[str, str], directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stamp = header.get("run", "run").replace(":", "").replace(" ", "_")
    path = directory / f"{stamp}.md"
    path.write_text(render_markdown(results, header), encoding="utf-8")
    return path
