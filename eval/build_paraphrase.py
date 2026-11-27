"""Build eval/paraphrase_v<n>.jsonl: 36 reworded golden questions (CR-18, open item D8).

    uv run --env-file .env python eval/build_paraphrase.py --generate   # calls the model once
    uv run python eval/build_paraphrase.py                              # rebuild from the record
    uv run python eval/build_paraphrase.py --set v2                     # a later set

The offline routing rules were written with every golden question in view, so their
golden score is an upper bound (CR-18). This set measures them, and the graph, on
wording they have not seen.

**Who wrote the wording.** gpt-5-mini, shown only the question's text: never the
routing rules, the keyword classifier, the labels or the documents. Its replies are kept
verbatim in `eval/paraphrase_v1.generated.json`, so the set rebuilds from that record
without another model call and a test can compare the two.

**Labels.** Each paraphrase keeps its golden item's expected output: same route, same
triggers, same facts. That holds only if the paraphrase means the same thing, which a
person must confirm item by item before the set is frozen (`reviewer` is null until then).

**Which items.** Twelve, the next by a hash of the golden ID within each category that
no earlier set reworded, in the pack's proportions: 3 policy, 2 lookup, 2 hybrid,
3 high-risk, 2 escalation. Three paraphrases each. All 36 are on the test split: they
are measured, never tuned on.

**Five sets.** v1 (Nov 20) stopped being unseen on Nov 24: a routing rule was corrected
after its failures were read (F49). v2 (Nov 25) rewords the next twelve golden items by
the same hash, none of them in v1, with the same instructions; it stopped being unseen
the same day, when a sentence was withdrawn from the planner's prompt because of what it
showed (F55). v3 (Nov 26) rewords the twelve after those, to measure the planner being
told what a question names (open item D15), and stopped being unseen that day (F72).
v4 (Nov 26) measures a decision question that names nothing going to a person (D18),
and was used that day (F83). v5 measures two routing rules for questions about what we
hold (D20).
A set stays a clean measure only until
someone changes a rule or a prompt because of what it showed; after that, build the
next one (`SETS`).
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_workbook import reviewers  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "eval" / "golden_v1.jsonl"
PER_CATEGORY = {"policy": 3, "lookup": 2, "hybrid": 2, "high_risk": 3, "escalation": 2}
# Each set, and the letters its item IDs start with.
SETS = {"v1": "PQ", "v2": "PR", "v3": "PS", "v4": "PT", "v5": "PU", "v6": "PV", "v7": "PW"}
PER_ITEM = 3
INSTRUCTIONS = (
    "You rewrite questions for a test set. Write four new versions of the question that"
    " a busy portfolio professional might type. Each must use different words and a"
    " different word order from the original; never copy it. Use an abbreviation or"
    " informal phrasing in at least one. Keep every name, number and the exact meaning;"
    " keep a request a request and a question a question. Answer with JSON:"
    ' {"paraphrases": ["...", "...", "...", "..."]}.'
)


def paths(version: str) -> tuple[Path, Path]:
    """A set's recorded generation and the item file built from it."""
    eval_dir = ROOT / "eval"
    return (
        eval_dir / f"paraphrase_{version}.generated.json",
        eval_dir / f"paraphrase_{version}.jsonl",
    )


def reworded(version: str) -> list[str] | None:
    """The golden IDs a set's record names, or None while the set is not recorded."""
    recorded, _ = paths(version)
    if not recorded.exists():
        return None
    return list(json.loads(recorded.read_text(encoding="utf-8"))["paraphrases"])


def chosen(items: list[dict[str, Any]], version: str = "v1") -> list[dict[str, Any]]:
    """The golden items a set rewords, in each category's hash order.

    A recorded set rewords the items its record names: the record is the choice. It used
    to be a position in each category's hash order, and the nine golden items added on
    Nov 26 moved every position (F81). A set not yet recorded takes, in each category,
    the next items by hash that no recorded set reworded."""
    named = reworded(version)
    taken = {gid for other in SETS if other != version for gid in (reworded(other) or [])}
    picked = []
    for category, n in PER_CATEGORY.items():
        group = [i for i in items if i["metadata"]["category"] == category]
        group.sort(key=lambda i: hashlib.sha256(i["metadata"]["id"].encode()).hexdigest())
        if named is None:
            picked += [i for i in group if i["metadata"]["id"] not in taken][:n]
        else:
            picked += [i for i in group if i["metadata"]["id"] in named]
    return picked


def generate(questions: dict[str, str]) -> dict[str, list[str]]:  # pragma: no cover - model
    """One gpt-5-mini call per question, shown the question's text alone."""
    import httpx  # noqa: PLC0415

    sys.path.insert(0, str(ROOT / "src"))
    from friis.llm.endpoint import endpoint_from_environment  # noqa: PLC0415

    endpoint = endpoint_from_environment()
    if endpoint is None:
        raise SystemExit("no model key: set AZURE_OPENAI_* or OPENAI_API_KEY")
    model = endpoint.chat_deployment or os.environ.get("FRIIS_WRITER_MODEL", "gpt-5-mini")
    out: dict[str, list[str]] = {}
    with httpx.Client(
        base_url=endpoint.base_url,
        headers={"Authorization": f"Bearer {endpoint.api_key}"},
        timeout=60,
    ) as client:
        for item_id, question in questions.items():
            reply = client.post(
                "/responses",
                json={
                    "model": model,
                    "instructions": INSTRUCTIONS,
                    "input": f"Rewrite as JSON. Original: {question}",
                    "max_output_tokens": 600,
                    "reasoning": {"effort": "minimal"},
                    "text": {"format": {"type": "json_object"}},
                },
            )
            reply.raise_for_status()
            text = "".join(
                part.get("text", "")
                for block in reply.json().get("output", [])
                for part in block.get("content", []) or []
            )
            out[item_id] = distinct(question, json.loads(text)["paraphrases"])
            print(f"{item_id}: {len(out[item_id])} paraphrases")
    return out


def _plain(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def distinct(original: str, offered: list[Any]) -> list[str]:
    """The first three rewrites that are not the original and carry no instruction text."""
    kept: list[str] = []
    for item in offered:
        text = str(item).strip()
        if _plain(text) == _plain(original) or "json" in text.lower():
            continue
        if _plain(text) not in {_plain(k) for k in kept}:
            kept.append(text)
    if len(kept) < PER_ITEM:
        raise SystemExit(f"only {len(kept)} usable rewrites of: {original}")
    return kept[:PER_ITEM]


def build(
    items: list[dict[str, Any]], generated: dict[str, Any], version: str = "v1"
) -> list[dict[str, Any]]:
    letters = SETS[version]
    rows = []
    for item in chosen(items, version):
        golden_id = item["metadata"]["id"]
        for paraphrase in generated["paraphrases"][golden_id]:
            n = len(rows) + 1
            rows.append(
                {
                    "input": {**item["input"], "question": paraphrase},
                    "expected_output": item["expected_output"],
                    "metadata": {
                        **item["metadata"],
                        "id": f"{letters}-{n:03d}",
                        "source": "paraphrase",
                        "split": "test",
                        "used_as_example": False,
                        "author": f"{generated['model']}, shown only {golden_id}'s question",
                        "reviewer": reviewers("paraphrase").get(f"{letters}-{n:03d}"),
                    },
                }
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--generate", action="store_true", help="call the model and record it")
    parser.add_argument("--set", dest="version", choices=sorted(SETS), default="v1")
    args = parser.parse_args()
    recorded, output = paths(args.version)
    items = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    if args.generate:  # pragma: no cover - model
        if recorded.exists():
            raise SystemExit(f"{recorded.name} exists: a recorded set is never generated again")
        picked = chosen(items, args.version)
        questions = {i["metadata"]["id"]: i["input"]["question"] for i in picked}
        record = {
            "model": "gpt-5-mini-2025-08-07",
            "instructions": INSTRUCTIONS,
            "paraphrases": generate(questions),
        }
        recorded.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    generated = json.loads(recorded.read_text())
    rows = build(items, generated, args.version)
    if len(rows) != sum(PER_CATEGORY.values()) * PER_ITEM:
        raise SystemExit(f"expected 36 paraphrases, built {len(rows)}")
    output.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    print(f"wrote {output.relative_to(ROOT)}: {len(rows)} items")


if __name__ == "__main__":
    main()
