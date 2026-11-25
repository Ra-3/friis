"""Fact repeatability across separate executions; this is not a semantic judge."""

from typing import Any

from friis.evaluation.harness import ItemResult, Observation
from friis.evaluation.report import _targets
from friis.guardrails.numbers import extract_numbers


def signature(obs: Observation) -> dict[str, Any]:
    """The factual fields in SLO 20, ignoring order of citations and triggers."""
    return {
        "route": obs.route,
        "risk_level": obs.risk_level,
        "escalation_required": obs.escalation_required,
        "triggers": sorted(obs.triggers or []),
        "citations": sorted(set(obs.citations or [])),
        "numbers": sorted(extract_numbers(obs.answer or "")),
        "tools": sorted(set(obs.tools or [])),  # Task 33: the same tools every time
        "plan": obs.plan or [],  # ADR-013: the same specialists, in the same stages
    }


def compare(runs: list[list[ItemResult]], system: str) -> dict[str, Any]:
    """A failed or missing repetition cannot establish repeatability."""
    if len(runs) < 3:
        raise ValueError("repeatability needs at least three runs")
    groups = [{r.item.metadata.id: r for r in run if r.item.scored} for run in runs]
    ids = sorted(set().union(*(g.keys() for g in groups)))
    unstable, incomplete, changed_answers = [], [], []
    differences = {}
    for item_id in ids:
        results = [g.get(item_id) for g in groups]
        if any(r is None or r.observation.error for r in results):
            incomplete.append(item_id)
            continue
        facts = [signature(r.observation) for r in results if r is not None]
        answers = [r.observation.answer for r in results if r is not None]
        if any(answer != answers[0] for answer in answers[1:]):
            changed_answers.append(item_id)
        if any(f != facts[0] for f in facts[1:]):
            unstable.append(item_id)
            differences[item_id] = {
                key: [f[key] for f in facts]
                for key in facts[0]
                if any(f[key] != facts[0][key] for f in facts[1:])
            }
    stable = len(ids) - len(unstable) - len(incomplete)
    return {
        "system": system,
        "repetitions": len(runs),
        "items": len(ids),
        "stable_items": stable,
        "unstable_items": unstable,
        "incomplete_items": incomplete,
        "differences": differences,
        "rate": stable / len(ids) if ids else None,
        "fields": list(signature(Observation())),
        "scorer": "code; factual repeatability only; semantic equivalence not measured",
        "answer_cache": "off",
        "exact_answer_stable_items": len(ids) - len(changed_answers) - len(incomplete),
        "exact_answer_changed_items": changed_answers,
        "target": _targets()["Repeatability"]["target"],
    }
