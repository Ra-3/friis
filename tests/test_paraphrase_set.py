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
    for version in ("v1", "v2", "v3"):
        path = REPO_ROOT / f"eval/paraphrase_{version}.generated.json"
        shown = json.loads(path.read_text())["instructions"].lower()
        assert not any(word in shown for word in ("route", "rule", "escalat", "trigger", "label"))


# ---- The second set (Nov 25): the first stopped being unseen with F49 -------------------


def test_the_second_set_is_what_the_builder_makes_from_its_own_recorded_generation():
    builder = _builder()
    golden = [json.loads(line) for line in (REPO_ROOT / "eval/golden_v1.jsonl").open()]
    generated = json.loads((REPO_ROOT / "eval/paraphrase_v2.generated.json").read_text())
    rows = builder.build(golden, generated, "v2")
    expected = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    assert (REPO_ROOT / "eval/paraphrase_v2.jsonl").read_text() == expected


def test_the_second_set_rewords_twelve_golden_items_the_first_did_not():
    builder = _builder()
    golden = [json.loads(line) for line in (REPO_ROOT / "eval/golden_v1.jsonl").open()]
    first = {item["metadata"]["id"] for item in builder.chosen(golden, "v1")}
    second = {item["metadata"]["id"] for item in builder.chosen(golden, "v2")}
    assert len(first) == len(second) == 12 and not first & second

    items = load_items(REPO_ROOT / "eval" / "paraphrase_v2.jsonl")
    by_id = {i.metadata.id: i for i in load_items(REPO_ROOT / "eval" / "golden_v1.jsonl")}
    assert len(items) == 36 and all(i.metadata.id.startswith("PR-") for i in items)
    for item in items:
        source = by_id[item.metadata.author.split("shown only ")[1].split("'")[0]]
        assert source.metadata.id in second
        assert item.expected_output == source.expected_output  # labels copied, not re-made
        assert item.input.question.lower() != source.input.question.lower()  # reworded
        assert item.metadata.split == "test" and item.metadata.reviewer is None


# ---- The third set (Nov 26): the second stopped being unseen with F55 --------------------


def test_the_third_set_is_built_as_the_others_and_rewords_twelve_items_of_its_own():
    """v2 showed that a sentence in the planner's prompt lost three rewordings (F55), and
    the sentence was withdrawn: v2 was used to change something. v3 measures the next
    change to the planner (open item D15) on wording nothing has been tuned on."""
    builder = _builder()
    golden = [json.loads(line) for line in (REPO_ROOT / "eval/golden_v1.jsonl").open()]
    generated = json.loads((REPO_ROOT / "eval/paraphrase_v3.generated.json").read_text())
    rows = builder.build(golden, generated, "v3")
    expected = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    assert (REPO_ROOT / "eval/paraphrase_v3.jsonl").read_text() == expected

    earlier = {item["metadata"]["id"] for v in ("v1", "v2") for item in builder.chosen(golden, v)}
    third = {item["metadata"]["id"] for item in builder.chosen(golden, "v3")}
    assert len(third) == 12 and not third & earlier

    items = load_items(REPO_ROOT / "eval" / "paraphrase_v3.jsonl")
    by_id = {i.metadata.id: i for i in load_items(REPO_ROOT / "eval" / "golden_v1.jsonl")}
    assert len(items) == 36 and all(i.metadata.id.startswith("PS-") for i in items)
    for item in items:
        source = by_id[item.metadata.author.split("shown only ")[1].split("'")[0]]
        assert source.metadata.id in third
        assert item.expected_output == source.expected_output  # labels copied, not re-made
        assert item.input.question.lower() != source.input.question.lower()  # reworded
        assert "json" not in item.input.question.lower()  # no instruction text leaked
        assert item.metadata.split == "test" and item.metadata.reviewer is None


# ---- The fourth set (Nov 26): the third stopped being unseen with F72 --------------------


def test_the_fourth_set_rewords_twelve_items_no_earlier_set_did():
    """v3 was used to withdraw a prompt change (F72). v4 measures the next one: a decision
    question that names nothing to assess going to a person (open item D18)."""
    builder = _builder()
    golden = [json.loads(line) for line in (REPO_ROOT / "eval/golden_v1.jsonl").open()]
    generated = json.loads((REPO_ROOT / "eval/paraphrase_v4.generated.json").read_text())
    rows = builder.build(golden, generated, "v4")
    expected = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    assert (REPO_ROOT / "eval/paraphrase_v4.jsonl").read_text() == expected

    earlier = {
        item["metadata"]["id"] for v in ("v1", "v2", "v3") for item in builder.chosen(golden, v)
    }
    fourth = {item["metadata"]["id"] for item in builder.chosen(golden, "v4")}
    assert len(earlier) == 36 and len(fourth) == 12 and not fourth & earlier
    items = load_items(REPO_ROOT / "eval" / "paraphrase_v4.jsonl")
    assert len(items) == 36 and all(i.metadata.id.startswith("PT-") for i in items)


def test_the_fifth_set_rewords_twelve_items_no_earlier_set_did():
    """v4 was used to widen a lookup rule (F83). v5 measures two routing rules for
    questions about what we hold (open item D20)."""
    builder = _builder()
    golden = [json.loads(line) for line in (REPO_ROOT / "eval/golden_v1.jsonl").open()]
    generated = json.loads((REPO_ROOT / "eval/paraphrase_v5.generated.json").read_text())
    rows = builder.build(golden, generated, "v5")
    expected = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
    assert (REPO_ROOT / "eval/paraphrase_v5.jsonl").read_text() == expected
    earlier = {
        item["metadata"]["id"]
        for v in ("v1", "v2", "v3", "v4")
        for item in builder.chosen(golden, v)
    }
    fifth = {item["metadata"]["id"] for item in builder.chosen(golden, "v5")}
    assert len(earlier) == 48 and len(fifth) == 12 and not fifth & earlier
    items = load_items(REPO_ROOT / "eval" / "paraphrase_v5.jsonl")
    assert len(items) == 36 and all(i.metadata.id.startswith("PU-") for i in items)


def test_a_recorded_set_keeps_its_items_when_the_golden_set_grows():
    """The choice was a position in each category's hash order, and nine new golden items
    moved every position (F81). The record names the items now."""
    builder = _builder()
    golden = [json.loads(line) for line in (REPO_ROOT / "eval/golden_v1.jsonl").open()]
    before = [item["metadata"]["id"] for item in builder.chosen(golden, "v1")]
    one_more = json.loads(json.dumps(golden[0]))
    one_more["metadata"]["id"] = "GQ-999"
    assert [i["metadata"]["id"] for i in builder.chosen([*golden, one_more], "v1")] == before
