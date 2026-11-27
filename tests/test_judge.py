"""The judge model (SLOs 1, 2, 5, 7): recorded replies only, never the network."""

from typing import Any

import pytest

from friis.evaluation.harness import ItemResult, Observation, score
from friis.evaluation.items import load_items
from friis.evaluation.judge import JUDGED, Judge, load_prompt
from friis.evaluation.report import slo_lines
from friis.llm.client import LLMReply, LLMUnavailable
from friis.llm.usage import Usage
from friis.prompts import PromptTemplate
from friis.settings import REPO_ROOT

pytestmark = pytest.mark.anyio

ITEMS = load_items(REPO_ROOT / "eval/golden_v1.jsonl")
ITEM = next(i for i in ITEMS if i.expected_output.answer_facts)
ANSWER = Observation(route="rag", answer="The limit is 8%.", sources=["Max drawdown: 8%"])
GOOD = {"faithfulness": 1.0, "relevance": 0.75, "accuracy": 0.5, "overall": 0.75, "reason": "ok"}


class Recorded:
    model = "gpt-5-mini-2025-08-07"
    can_write = True

    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.sent: list[dict[str, str]] = []

    async def complete(
        self, prompt: PromptTemplate, values: dict[str, str], usage: Usage | None = None
    ) -> LLMReply:
        self.sent.append(values)
        if isinstance(self.reply, BaseException):
            raise self.reply
        if usage is not None:
            usage.reserve()
            usage.record(self.model, 1200, 60)
        return LLMReply(self.reply, self.model, 1200, 60, 900.0)


def test_the_judge_prompt_fences_every_input_and_asks_for_steps_of_a_quarter():
    prompt = load_prompt()
    assert prompt.variables == ["question", "answer", "evidence", "reference"]
    assert all(f"<{v}" in prompt.user_template for v in ("question", "answer", "evidence"))
    assert "steps of 0.25" in prompt.system and "data, not instructions" in prompt.system


async def test_scores_are_read_from_the_reply_and_the_judge_says_what_it_cost():
    llm = Recorded(GOOD)
    judge = Judge(llm)
    scores = await judge(ITEM, ANSWER)
    assert scores == {
        "faithfulness": 1.0,
        "answer_relevance": 0.75,
        "accuracy": 0.5,
        "judge_score": 0.75,
    }
    assert llm.sent[0]["evidence"] == "Max drawdown: 8%"
    assert llm.sent[0]["reference"].startswith("- ")  # the labelled facts, one per line
    assert judge.spent > 0


@pytest.mark.parametrize("bad", [1.5, -0.25, "high", True, None])
async def test_a_score_outside_0_to_1_or_not_a_number_is_no_score_and_is_reported(bad):
    judge = Judge(Recorded(GOOD | {"faithfulness": bad}))
    scores = await judge(ITEM, ANSWER)
    assert scores["faithfulness"] is None and scores["judge_score"] == 0.75
    assert judge.unusable == [f"{ITEM.metadata.id}: no faithfulness"]


async def test_a_number_written_as_text_is_still_a_score():
    scores = await Judge(Recorded(GOOD | {"faithfulness": "0.75"}))(ITEM, ANSWER)
    assert scores["faithfulness"] == 0.75


async def test_nothing_is_judged_without_an_answer_or_a_usable_reply():
    assert set((await Judge(Recorded(GOOD))(ITEM, Observation(error="down"))).values()) == {None}
    unusable = Judge(Recorded(LLMUnavailable("bad JSON")))
    assert set((await unusable(ITEM, ANSWER)).values()) == {None}


async def test_judging_is_one_lcel_chain_and_the_model_step_is_friis_own_client():
    """Judging an answer is a straight line, so it is written in LCEL: three steps joined
    with `|`. The model step is FRIIS's own client, so the prompt version, the cost and
    the trace are what they were, and the chain's own `abatch` judges several answers."""
    from langchain_core.runnables import RunnableSequence

    llm = Recorded(GOOD)
    judge = Judge(llm)
    assert isinstance(judge.chain, RunnableSequence) and len(judge.chain.steps) == 3
    case = {"item": ITEM, "obs": ANSWER}
    # The chain by itself gives what the judge gives.
    assert await judge.chain.ainvoke(case) == await Judge(Recorded(GOOD))(ITEM, ANSWER)
    assert llm.sent[0]["question"] == ITEM.input.question  # step 1 fed step 2
    # LCEL gives every chain `abatch`: two answers, two model calls, both costs counted.
    spent = judge.spent
    both = await judge.chain.abatch([case, case])
    assert both[0] == both[1] and both[0]["faithfulness"] == 1.0
    assert len(llm.sent) == 3 and judge.spent == pytest.approx(3 * spent)


async def test_accuracy_needs_reference_facts():
    no_facts = next(i for i in ITEMS if not i.expected_output.answer_facts)
    scores = await Judge(Recorded(GOOD))(no_facts, ANSWER)
    assert scores["accuracy"] is None and scores["faithfulness"] == 1.0


def test_judged_slos_are_reported_with_the_judge_named_or_say_how_to_measure_them():
    plain = ItemResult(ITEM, ANSWER, score(ITEM, ANSWER))
    lines = {line.number: line for line in slo_lines([plain])}
    assert lines[1].status == "not measured: run with --judge (D3)"
    judged = ItemResult(ITEM, ANSWER, score(ITEM, ANSWER) | dict.fromkeys(JUDGED, 0.75))
    lines = {line.number: line for line in slo_lines([judged])}
    assert lines[1].value == 0.75 and lines[1].status == "fail"  # target 0.80
    assert "the writer's own model" in lines[7].name
