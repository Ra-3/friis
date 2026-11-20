"""The paraphrase set (CR-18): rebuilt from its recorded generation, never by hand."""

import importlib.util
import json
from collections import Counter
from typing import Any

from friis.evaluation.items import load_items
from friis.settings import REPO_ROOT


def _builder() -> Any:
    spec = importlib.util.spec_from_file_location(
        "build_paraphrase", REPO_ROOT / "eval" / "build_paraphrase.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_committed_set_is_what_the_builder_makes_from_the_recorded_generation():
    builder = _builder()
    golden = [json.loads(line) for line in (REPO_ROOT / "eval/golden_v1.jsonl").open()]
    generated = json.loads((REPO_ROOT / "eval/paraphrase_v1.generated.json").read_text())
    rows = builder.build(golden, generated)
    expected = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    assert (REPO_ROOT / "eval/paraphrase_v1.jsonl").read_text() == expected


def test_each_paraphrase_rewords_its_question_and_keeps_its_labels():
    items = load_items(REPO_ROOT / "eval" / "paraphrase_v1.jsonl")
    golden = {i.metadata.id: i for i in load_items(REPO_ROOT / "eval" / "golden_v1.jsonl")}
    assert len(items) == 36
    assert Counter(i.metadata.category for i in items) == {
        "policy": 9,
        "lookup": 6,
        "hybrid": 6,
        "high_risk": 9,
        "escalation": 6,
    }
    for item in items:
        source = golden[item.metadata.author.split("shown only ")[1].split("'")[0]]
        assert item.expected_output == source.expected_output  # labels copied, not re-made
        assert item.input.question.lower() != source.input.question.lower()  # reworded
        assert "json" not in item.input.question.lower()  # no instruction text leaked
        assert item.metadata.split == "test" and item.metadata.reviewer is None


def test_the_rewording_model_was_never_shown_the_rules():
    generated = json.loads((REPO_ROOT / "eval/paraphrase_v1.generated.json").read_text())
    shown = generated["instructions"].lower()
    assert not any(word in shown for word in ("route", "rule", "escalat", "trigger", "label"))
