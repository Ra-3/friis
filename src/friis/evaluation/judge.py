"""The judge model: SLOs 1, 2, 5 and 7, for an evaluation run with --judge.

FRIIS's own checks are code (route, triggers, rows, numbers). What code cannot read is
whether the answer's statements are supported, whether it answers the question, and
whether it states the labelled facts in other words. The judge reads the question, the
labelled reference facts, the evidence FRIIS quoted and the answer, and scores each in
steps of 0.25 (eval/prompts/eval_judge.v1.yaml).

The judge is gpt-5-mini, the writer's own model (owner decision D3): a model judging its
own family's answers may score them kindly, so reports name it. It runs only in an
evaluation, never in the app, and tests use recorded replies.
"""

from pathlib import Path
from typing import Any

import yaml

from friis.evaluation.harness import Observation, shown
from friis.evaluation.items import EvalItem
from friis.llm.client import LLMClient, LLMUnavailable
from friis.llm.usage import Usage
from friis.prompts import PromptTemplate
from friis.settings import REPO_ROOT

PROMPT = REPO_ROOT / "eval" / "prompts" / "eval_judge.v1.yaml"
# Score key in the report -> field of the judge's reply.
JUDGED = {
    "faithfulness": "faithfulness",
    "answer_relevance": "relevance",
    "accuracy": "accuracy",
    "judge_score": "overall",
}
MAX_EVIDENCE_CHARS = 8_000  # the quoted clauses and rows; enough for five sections


def load_prompt(path: Path = PROMPT) -> PromptTemplate:
    return PromptTemplate.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _score(value: Any) -> float | None:
    """A reply's score, kept only when it is a number from 0 to 1 ("0.75" counts)."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if 0.0 <= number <= 1.0 else None


class Judge:
    """Scores one observed answer; `spent` is what the judge has cost so far (USD)."""

    def __init__(self, llm: LLMClient, prompt: PromptTemplate | None = None) -> None:
        self._llm = llm
        self._prompt = prompt or load_prompt()
        self.spent = 0.0
        self.unusable: list[str] = []  # items whose reply could not be read, and why

    @property
    def model(self) -> str:
        return str(self._llm.model)

    async def __call__(self, item: EvalItem, obs: Observation) -> dict[str, float | None]:
        nothing: dict[str, float | None] = dict.fromkeys(JUDGED)
        if obs.error or not obs.answer:
            return nothing  # nothing was answered: the code checks already say so
        facts = item.expected_output.answer_facts
        values = {
            "question": item.input.question,
            # What a reader is shown: the summary, when A8 kept one, above the answer.
            "answer": shown(obs) or obs.answer,
            "evidence": "\n".join(obs.sources)[:MAX_EVIDENCE_CHARS] or "(none)",
            "reference": "\n".join(f"- {fact}" for fact in facts) or "(none)",
        }
        usage = Usage()
        try:
            reply = await self._llm.complete(self._prompt, values, usage)
        except LLMUnavailable as exc:
            self.unusable.append(f"{item.metadata.id}: {str(exc)[:80]}")
            return nothing  # an unusable reply is not a score
        finally:
            self.spent += usage.cost_usd
        scores = {key: _score(reply.data.get(field)) for key, field in JUDGED.items()}
        if not facts:
            scores["accuracy"] = None  # nothing to be accurate about
        unread = [
            field
            for key, field in JUDGED.items()
            if scores[key] is None and (facts or key != "accuracy")
        ]
        if unread:  # a reply that skipped a score is said, never silently averaged away
            self.unusable.append(f"{item.metadata.id}: no {', '.join(unread)}")
        return scores
