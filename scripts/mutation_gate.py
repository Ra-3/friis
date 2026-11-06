"""Fail when mutation testing leaves a surviving mutant that is not a reviewed equivalent.

    uv run mutmut run && uv run python scripts/mutation_gate.py

A surviving mutant is a planted bug the tests did not notice. Either a test is
missing (write it) or the mutant cannot change behaviour (an "equivalent" mutant):
then it is listed below with the reason, after review. Any other survivor, or any
mutant that timed out, had no covering test or was suspicious, fails the gate.
Mutant names carry a position number, so editing a mutated function can rename
them; the gate then asks for a fresh review, which is the point.
"""

import json
import subprocess
import sys
from pathlib import Path

STATS = Path("mutants/mutmut-cicd-stats.json")

EQUIVALENT = {
    "friis.tools.approval_route.x__level__mutmut_21": (
        "default max_score 100 -> 101: bands without max_score cover 0-100, and a score "
        "above 100 is refused before banding"
    ),
    "friis.guardrails.numbers.x_extract_numbers__mutmut_6": (
        'identifiers replaced by "XX XX" instead of " ": no digits, so no number appears or merges'
    ),
    "friis.guardrails.numbers.x__value__mutmut_20": (
        'rstrip("XX%XX") instead of rstrip("%"): a numeric token holds no X'
    ),
    "friis.guardrails.numbers.x__value__mutmut_21": (
        "rounding to 7 decimals instead of 6: no figure FRIIS reports differs at the 7th"
    ),
    "friis.guardrails.numbers.x_ungrounded_numbers__mutmut_11": (
        "the same rounding change on the source side"
    ),
    "friis.agents.confidence.x_confidence__mutmut_48": (
        "upper clamp 1.0 -> 2.0: the weights sum to 1.0, so the score never exceeds 1"
    ),
    "friis.retrieval.ranking.x__mmr_score__mutmut_11": (
        "redundancy default 0 -> 1 only on the first pick, where it lowers every "
        "candidate equally: the order does not change"
    ),
    "friis.retrieval.ranking.x__mmr_score__mutmut_22": (
        "rounding to 11 decimals instead of 10: same order"
    ),
    "friis.orchestration.routing.x_stricter__mutmut_4": (
        "> -> >= inside a branch where the two strictness values already differ"
    ),
    "friis.orchestration.routing.x_decide_route__mutmut_13": (
        "reduce(None, finals): only one rule is final today, and reduce never calls the "
        "function on a single item. A second final rule would make this a real survivor"
    ),
    "friis.escalation.triggers.x_evaluate__mutmut_17": (
        "missing tier 0 -> 1: the human-only threshold is tier 4, so 1 never reaches it"
    ),
}


def main() -> int:
    if not STATS.exists():
        subprocess.run(["mutmut", "export-cicd-stats"], check=True, capture_output=True)
    stats = json.loads(STATS.read_text())
    listed = subprocess.run(["mutmut", "results"], check=True, capture_output=True, text=True)
    not_killed = dict(
        line.strip().rsplit(": ", 1) for line in listed.stdout.splitlines() if ": " in line
    )
    unexplained = {name: status for name, status in not_killed.items() if name not in EQUIVALENT}
    stale = sorted(set(EQUIVALENT) - set(not_killed))

    score = stats["killed"] / stats["total"] if stats["total"] else 0.0
    print(
        f"mutants: {stats['total']}, killed {stats['killed']} ({score:.1%}), "
        f"reviewed equivalents {len(EQUIVALENT) - len(stale)}, unexplained {len(unexplained)}"
    )
    for name, status in sorted(unexplained.items()):
        print(f"  {status:<10} {name}   (see: uv run mutmut show {name})")
    for name in stale:
        print(f"  no longer survives, drop it from EQUIVALENT: {name}")
    return 1 if unexplained else 0


if __name__ == "__main__":
    sys.exit(main())
