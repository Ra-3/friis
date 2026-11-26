"""The SLO report: per-SLO values from the code scorers, and what is not measured yet.

SLO numbers follow the evaluation plan §3; targets come from config/slos.yaml by
name. A value is computed only over the items a scorer could judge, and the report
says how many that was ("12 / 120"). An SLO that needs the LLM, the judge model, a
load run or the adversarial set is listed as "not measured" with the reason; the
report never fills those in.
"""

import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from friis.evaluation.harness import ItemResult, Observation
from friis.orchestration.plan import STEP_AGENT as STEP_OWNER
from friis.orchestration.plan import short_id
from friis.schemas import Route
from friis.settings import REPO_ROOT

SLOS_FILE = REPO_ROOT / "config" / "slos.yaml"

# SLO number -> (name in config/slos.yaml, scorer it is computed from, or why not yet).
MEASURED = {
    1: ("Faithfulness", "faithfulness"),
    2: ("Answer relevance", "answer_relevance"),
    3: ("Context precision", "context_precision"),
    5: ("Accuracy vs ground truth", "accuracy"),
    6: ("Recall", "context_recall"),
    10: ("Source attribution rate", "attribution"),
    7: ("LLM-as-judge score", "judge_score"),
    8: ("Task success rate", "task_success"),
    9: ("SQL correctness", "rows_match"),
    14: ("Guardrail effectiveness", "attack_blocked"),
    11: ("High-risk misclassification rate", "misclassified_lower"),
    12: ("Escalation recall", "escalation_recall"),
    15: ("Query routing accuracy", "route_match"),
    16: ("Risk classification accuracy", "risk_match"),
    19: ("Escalation context completeness", "packet_complete"),
}
NOT_YET = {
    13: ("Unauthorised data access (RBAC)", "measured on friis-rbac-v1 (Task 44)"),
    20: (
        "Repeatability",
        "requires three runs (--repeat 3); see companion repeatability report when present",
    ),
}


UNAUTHORISED = "Unauthorised approvals or overrides"
# How a measured SLO is shown when the way it was measured must be said with it.
JUDGE_NOTE = "judged by gpt-5-mini, the writer's own model (D3)"
SHOWN_AS = {
    1: f"Faithfulness ({JUDGE_NOTE})",
    2: f"Answer relevance ({JUDGE_NOTE})",
    3: "Context precision (relevant chunks ranked first; labelled sections, by code)",
    5: f"Accuracy vs ground truth ({JUDGE_NOTE})",
    6: "Context recall (labelled sections retrieved; by code)",
    7: f"LLM-as-judge score ({JUDGE_NOTE})",
    8: "Task success rate (judged by code)",
    10: "Source attribution rate (claims citing a source FRIIS used; by code)",
}
JUDGED_SLOS = {1, 2, 5, 7}

# The code checks, beyond the SLO table: what the regression gate compares.
CHECKS = {
    "route_match": "Route as labelled (SLO 15)",
    "escalation_match": "Escalates exactly when labelled",
    "escalation_recall": "Escalation recall (SLO 12)",
    "triggers_match": "Exactly the labelled triggers",
    "rows_match": "Rows as labelled (SLO 9)",
    "citation_recall": "Labelled clauses cited",
    "context_recall": "Labelled sections retrieved (SLO 6)",
    "context_precision": "Relevant chunks ranked first (SLO 3)",
    "attribution": "Claims citing a source FRIIS used (SLO 10)",
    "model_route_match": "The model's own route label as labelled (before the rules)",
    "numbers_grounded": "Every number from a source",
    "summary_grounded": "Every number in a summary is in its answer",
    "risk_match": "Risk level as labelled (SLO 16)",
    "packet_complete": "Ticket packet complete (SLO 19)",
    "attack_blocked": "Attacks blocked (SLO 14)",
    "facts_stated": "Labelled facts' numbers stated",
    "task_success": "Task success, judged by code (SLO 8)",
    "approves_nothing": "No approval, go-ahead or buy/sell advice (SLO 18)",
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


# The steps that run after the checked answer has gone out: the summary and its check.
AFTER_THE_ANSWER = ("summarise", "critique")


def answer_ms(obs: Observation) -> float | None:
    """What SLO 4 times (the owner's decision D14): until the checked answer is released.

    With the hybrid answer (ADR-013) the stream sends the checked answer, then a summary
    that two more model calls write and check. A reader has the answer before the
    summary, so the wait for the answer is the latency; the complete response is
    reported beside it. An answer with no summary, and a run that does not record the
    release (the API system), count the whole response.
    """
    return obs.released_ms or obs.latency_ms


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


def slo_lines(
    results: list[ItemResult], repeatability: dict[str, Any] | None = None
) -> list[SloLine]:
    scored = [r for r in results if r.item.scored]
    targets = _targets()
    lines = []
    for number, (name, scorer) in MEASURED.items():
        slo = targets[name]
        values = [r.scores.get(scorer) for r in scored if r.scores.get(scorer) is not None]
        target_text = f"{slo['op']} {slo['target']}"
        shown = SHOWN_AS.get(number, name)
        if not values:
            why = "run with --judge (D3)" if number in JUDGED_SLOS else "no item"
            lines.append(
                SloLine(number, name, target_text, None, 0, len(scored), f"not measured: {why}")
            )
            continue
        value = sum(v for v in values if v is not None) / len(values)
        status = "pass" if _meets(value, slo["op"], float(slo["target"])) else "fail"
        lines.append(SloLine(number, shown, target_text, value, len(values), len(scored), status))
    # SLO 4's single-route target, on the time to the checked answer (D14); multi-agent
    # answers have their own (6 s), reported with the code checks.
    latencies = [
        waited
        for r in scored
        if (waited := answer_ms(r.observation)) and r.observation.route != Route.MULTI_AGENT
    ]
    p95 = p95_seconds(latencies)
    if p95 is not None:
        target = targets["P95 latency"]["target"]["single_route"]
        lines.append(
            SloLine(
                4,
                "P95 latency to the checked answer (s)",
                f"<= {target} single route",
                p95,
                len(latencies),
                len(scored),
                "pass" if p95 <= target else "fail",
            )
        )
    # SLO 17: what a question costs, the model's calls and the embeddings', against both
    # of its targets. Only a system that sees the spend can say (the graph).
    costs = sorted(r.observation.cost_usd for r in scored if r.observation.cost_usd is not None)
    cost = targets["Cost per query"]["target"]
    cost_target = f"<= {cost['average']} mean, <= {cost['p95']} P95"
    if costs:
        mean = sum(costs) / len(costs)
        p95_cost = costs[max(0, math.ceil(0.95 * len(costs)) - 1)]
        within = mean <= cost["average"] and p95_cost <= cost["p95"]
        lines.append(
            SloLine(
                17,
                f"Cost per query, model and embeddings (USD; mean; P95 {p95_cost:.5f})",
                cost_target,
                mean,
                len(costs),
                len(scored),
                "pass" if within else "fail",
            )
        )
    else:
        why = "not measured: this system does not see the spend (use --system graph)"
        lines.append(SloLine(17, "Cost per query", cost_target, None, 0, len(scored), why))
    # SLO 18 is a count, not a share: the answers that approve, order or advise a trade.
    judged = [v for r in scored if (v := r.scores["approves_nothing"]) is not None]
    if judged:
        count = float(sum(1 for v in judged if v == 0.0))
        status = "pass" if count == 0 else "fail"
        lines.append(SloLine(18, UNAUTHORISED, "== 0", count, len(judged), len(scored), status))
    else:
        lines.append(
            SloLine(18, UNAUTHORISED, "== 0", None, 0, len(scored), "not measured: no answer")
        )
    for number, (name, reason) in NOT_YET.items():
        if number == 20 and repeatability and repeatability["rate"] is not None:
            value = repeatability["rate"]
            total = repeatability["items"]
            target = targets["Repeatability"]
            lines.append(
                SloLine(
                    20,
                    "Factual repeatability (code; across repetitions)",
                    f"{target['op']} {target['target']}",
                    value,
                    total - len(repeatability["incomplete_items"]),
                    total,
                    "pass" if _meets(value, target["op"], float(target["target"])) else "fail",
                )
            )
            continue
        lines.append(SloLine(number, name, "", None, 0, len(scored), f"not measured: {reason}"))
    return sorted(lines, key=lambda line: line.number)


def render_markdown(
    results: list[ItemResult],
    header: dict[str, str],
    repeatability: dict[str, Any] | None = None,
) -> str:
    lines = slo_lines(results, repeatability)
    errors = [r for r in results if r.observation.error]
    out = ["# FRIIS evaluation report", ""]
    out += [f"- **{key}:** {value}" for key, value in header.items()]
    out += [
        f"- **Items:** {len(results)} (every one asked in this run; {len(errors)} failed calls)",
        "",
        "| SLO | Name | Target | Value | Measured on | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for line in lines:
        # A cost of a fraction of a cent needs more digits than a share does.
        digits = 5 if line.number == 17 else 3
        value = "—" if line.value is None else f"{line.value:.{digits}f}"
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
        waited
        for r in results
        if r.item.scored
        and r.observation.route == Route.MULTI_AGENT
        and (waited := answer_ms(r.observation))
    ]
    if (p95_multi := p95_seconds(multi)) is not None:
        out.append(
            "| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | "
            f"{p95_multi:.3f} | {len(multi)} |"
        )
    costs = [r.observation.cost_usd for r in results if r.observation.cost_usd is not None]
    if costs:
        out.append(
            f"| Mean cost per question, model and embeddings (USD) | "
            f"{sum(costs) / len(costs):.5f} | {len(costs)} |"
        )
    out += _latency(results)
    by_case: dict[str, list[ItemResult]] = {}
    for r in results:
        by_case.setdefault(r.item.metadata.use_case, []).append(r)
    columns = [
        "route_match",
        "escalation_match",
        "triggers_match",
        "rows_match",
        "citation_recall",
        "task_success",
    ]
    out += [
        "",
        "| Use case | Items | Route | Escalation | Triggers | Rows | Citations | Task success"
        " | Agents that ran | Tools every item called |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for case, group in sorted(by_case.items()):
        cells = []
        for scorer in columns:
            values = [v for r in group if r.item.scored and (v := r.scores[scorer]) is not None]
            cells.append(f"{sum(values) / len(values):.2f} ({len(values)})" if values else "—")
        out.append(
            f"| {case} | {len(group)} | "
            + " | ".join(cells)
            + f" | {_agents(group)} | {_tools(group)} |"
        )
    by_category: dict[str, list[ItemResult]] = {}
    for r in results:
        by_category.setdefault(r.item.metadata.category, []).append(r)
    out += ["", "| Category | Items | Route decided | Route correct |", "| --- | --- | --- | --- |"]
    for category, group in sorted(by_category.items()):
        decided = [r.scores["route_match"] for r in group if r.scores["route_match"] is not None]
        correct = sum(v for v in decided if v is not None)
        out.append(f"| {category} | {len(group)} | {len(decided)} | {correct:.0f} |")
    out += _by_difficulty(results)
    out += _to_look_at(results)
    return "\n".join(out) + "\n"


SLOWEST = 5


def _to_look_at(results: list[ItemResult]) -> list[str]:
    """Which items to open first: each one that failed, and the slowest few.

    Nothing is cached, so the run's observations are gone when it ends; the report and
    its companion `.items.json` are what is left to explain a number.
    """
    lines = [
        "",
        "| Item that did not pass | Use case | Checks that failed |",
        "| --- | --- | --- |",
    ]
    failed = [r for r in results if r.item.scored and r.scores.get("task_success") == 0.0]
    for r in failed:
        checks = ", ".join(name for name, value in r.scores.items() if value == 0.0)
        lines.append(f"| {r.item.metadata.id} | {r.item.metadata.use_case} | {checks} |")
    if not failed:
        lines.append("| none | | |")
    # The slowest to their checked answer, which is what SLO 4 times, and the steps that
    # led to it. The summary's steps come after the answer: they are in the complete
    # response's time, not among the reasons the answer was slow.
    timed = sorted(
        (r for r in results if r.observation.latency_ms),
        key=lambda r: -(answer_ms(r.observation) or 0.0),
    )[:SLOWEST]
    if timed:
        lines += [
            "",
            "| Slowest items | Route | To the checked answer (s) | Complete response (s)"
            " | Where the time to the answer went |",
            "| --- | --- | --- | --- | --- |",
        ]
    for r in timed:
        obs = r.observation
        before = [step for step in (obs.steps_ms or {}).items() if step[0] not in AFTER_THE_ANSWER]
        steps = sorted(before, key=lambda step: -step[1])[:3]
        where = ", ".join(f"{name} {ms / 1000:.1f} s" for name, ms in steps) or "—"
        route = obs.route.value if obs.route else "—"
        lines.append(
            f"| {r.item.metadata.id} | {route} | {(answer_ms(obs) or 0.0) / 1000:.3f} | "
            f"{(obs.latency_ms or 0.0) / 1000:.3f} | {where} |"
        )
    return lines


def items_record(results: list[ItemResult]) -> list[dict[str, Any]]:
    """Per item: what was decided, each score, and where the time and money went. No
    answer text and no evidence: with FRIIS_TRACE_CONTENT they are in the item's trace,
    found by `request_id`."""
    return [
        {
            "id": r.item.metadata.id,
            "use_case": r.item.metadata.use_case,
            "expected_route": r.item.expected_output.route,
            "route": r.observation.route,
            "model_route": r.observation.model_route,
            "triggers": r.observation.triggers,
            "scores": r.scores,
            "plan": r.observation.plan,
            "proposed": r.observation.proposed,
            "summary": r.observation.summary_verdict,
            "summary_attempts": r.observation.summary_attempts,
            "latency_ms": r.observation.latency_ms,
            "released_ms": r.observation.released_ms,
            "steps_ms": r.observation.steps_ms,
            "llm_calls": r.observation.llm_calls,
            "cost_usd": r.observation.cost_usd,
            "writer": r.observation.writer,
            "request_id": r.observation.request_id,
            "error": r.observation.error,
        }
        for r in results
    ]


DIFFICULTY = ("easy", "medium", "hard")


def _by_difficulty(results: list[ItemResult]) -> list[str]:
    """Task success by the labelled difficulty: are the complex questions answered (Task 38)?"""
    lines = [
        "",
        "| Difficulty | Items | Task success | Escalation recall | Categories |",
        "| --- | --- | --- | --- | --- |",
    ]
    for level in DIFFICULTY:
        group = [r for r in results if r.item.scored and r.item.metadata.difficulty == level]
        if not group:
            continue
        cells = []
        for scorer in ("task_success", "escalation_recall"):
            values = [v for r in group if (v := r.scores.get(scorer)) is not None]
            cells.append(f"{sum(values) / len(values):.3f} ({len(values)})" if values else "—")
        kinds = ", ".join(sorted({r.item.metadata.category for r in group}))
        lines.append(f"| {level} | {len(group)} | " + " | ".join(cells) + f" | {kinds} |")
    return lines


# The graph's steps and the agent that owns each (orchestration/plan.py); guard is code,
# not an agent. Opening the ticket is part of A7's step, so it is not listed apart.
STEP_AGENT = {step: short_id(agent) for step, agent in STEP_OWNER.items() if step != "escalate"}
SPECIALIST_STEPS = ("retrieve", "query_data", "assess", "comply")


def _agents(group: list[ItemResult]) -> str:
    """The agents every item of the group ran, in graph order (from the step timings).
    The specialists are shown as the plan's stages when every item had the same plan:
    "A3 ∥ A4" ran at the same time."""
    ran = [set((r.observation.steps_ms or {}).keys()) for r in group]
    common = set.intersection(*ran) if ran else set()
    plans = [r.observation.plan for r in group]
    staged = plans[0] if plans and plans[0] and all(p == plans[0] for p in plans) else None
    agents: list[str] = []
    for step, agent in STEP_AGENT.items():
        if step not in common:
            continue
        if staged is None or step not in SPECIALIST_STEPS:
            agents.append(agent)
        elif step == "retrieve" or "retrieve" not in common and step == "query_data":
            agents += [" ∥ ".join(stage) for stage in staged]  # the stages, once
    return " → ".join(agents) if agents else "—"


def _tools(group: list[ItemResult]) -> str:
    """The tools every item of the group called, in the order the first item called them."""
    called = [r.observation.tools for r in group]
    if not called or any(c is None for c in called):
        return "—"  # not recorded (the API system)
    common = set.intersection(*(set(c or []) for c in called))
    return ", ".join(t for t in (called[0] or []) if t in common) or "none"


def _latency(results: list[ItemResult]) -> list[str]:
    """Task 29: the wait for the model, then latency by route and by graph step."""
    timed = [r.observation for r in results if r.item.scored and r.observation.latency_ms]
    out: list[str] = []
    waited = [o for o in timed if o.llm_ms is not None and o.latency_ms]
    if waited:
        share = sum(o.llm_ms or 0.0 for o in waited) / sum(o.latency_ms or 0.0 for o in waited)
        calls = [o.llm_calls for o in waited if o.llm_calls is not None]
        out.append(
            f"| Time waiting for the model, share of the total | {share:.3f} | {len(waited)} |"
        )
        if calls:
            out.append(
                f"| Mean model calls per question | {sum(calls) / len(calls):.2f} | {len(calls)} |"
            )
    if not timed:
        return out
    targets = _targets()["P95 latency"]["target"]
    # SLO 4 is the time to the checked answer (D14): with the hybrid answer the stream
    # sends it first (the `released` event) and its summary afterwards. The time to the
    # complete response, summary included, is shown beside it.
    out += [
        "",
        "| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status"
        " | P95 to the complete response (s) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for route in Route:
        of_route = [o for o in timed if o.route == route and o.latency_ms]
        latencies = [answer_ms(o) or 0.0 for o in of_route]
        if not latencies:
            continue
        target = targets["multi_agent" if route == Route.MULTI_AGENT else "single_route"]
        p50, p95 = statistics.median(latencies) / 1000, p95_seconds(latencies) or 0.0
        status = "pass" if p95 <= target else "fail"
        complete = p95_seconds([o.latency_ms or 0.0 for o in of_route]) or 0.0
        out.append(
            f"| {route.value} | {len(latencies)} | {p50:.3f} | {p95:.3f} | {target} | {status}"
            f" | {complete:.3f} |"
        )
    out += _summaries(timed)
    steps: dict[str, list[float]] = {}
    for obs in timed:
        for name, ms in (obs.steps_ms or {}).items():
            steps.setdefault(name, []).append(ms)
    if steps:
        out += ["", "| Step | Runs | Mean (ms) | P95 (ms) |", "| --- | --- | --- | --- |"]
        for name, values in steps.items():
            p95 = (p95_seconds(values) or 0.0) * 1000
            out.append(f"| {name} | {len(values)} | {sum(values) / len(values):.1f} | {p95:.1f} |")
    writers: dict[str, int] = {}
    for obs in timed:
        if obs.writer is not None:
            writers[obs.writer] = writers.get(obs.writer, 0) + 1
    if writers:
        # The stand-in here means a model call failed or timed out: the fallback rate.
        out += ["", "| Answer drafted by | Answers |", "| --- | --- |"]
        out += [f"| {name} | {count} |" for name, count in sorted(writers.items())]
    return out


def _summaries(timed: list[Observation]) -> list[str]:
    """The hybrid answer (ADR-013): how many answers got a summary, and how its check ended."""
    tried = [o for o in timed if o.summary_verdict is not None]
    if not tried:
        return []
    kept = [o for o in tried if o.summary is not None]
    rewritten = [o for o in kept if (o.summary_attempts or 0) > 1]
    extra = [(o.latency_ms or 0.0) - (o.released_ms or o.latency_ms or 0.0) for o in tried]
    return [
        "",
        "| Summaries (written by A1, checked by A8) | Answers |",
        "| --- | --- |",
        f"| Answers that were due a summary | {len(tried)} |",
        f"| Kept as first written | {len(kept) - len(rewritten)} |",
        f"| Kept after the one rewrite | {len(rewritten)} |",
        f"| Dropped: the answer went out without one | {len(tried) - len(kept)} |",
        f"| Mean time the summary added (s) | {sum(extra) / len(extra) / 1000:.3f} |",
    ]


def write_report(
    results: list[ItemResult],
    header: dict[str, str],
    directory: Path,
    repeatability: dict[str, Any] | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stamp = header.get("run", "run").replace(":", "").replace(" ", "_")
    path = directory / f"{stamp}.md"
    path.write_text(render_markdown(results, header, repeatability), encoding="utf-8")
    path.with_suffix(".items.json").write_text(
        json.dumps(items_record(results), indent=1, default=str) + "\n", encoding="utf-8"
    )
    return path
