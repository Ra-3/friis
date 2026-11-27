"""The hybrid answer (ADR-013): a checked summary above the evidence.

The answer is the evidence, rendered and checked by code (compose.py, A8's verify).
For an answer from the documents that is released as it stands, A1 also asks GPT-5 Mini
for two or three sentences that restate that evidence, and A8 reflects on them:

    A1 writes ──► A8: code checks ──► A8: GPT-5 Mini judges ──► kept
       ▲                 │ problems              │ problems
       └──── one rewrite, with the problems ─────┘        then dropped

The code checks here are facts, and they run first: a number that is not in the answer,
a source the answer does not cite, wording FRIIS may not use, a sentence that tells the
reader what to do, or a runaway length. The
model judges only a summary that passed them. A dropped summary changes nothing else:
the route, the evidence, the confidence and the triggers were all settled before it
was written, so no model's wording and no model's verdict can change a fact.
"""

import re

from friis.guardrails.numbers import ungrounded_numbers
from friis.guardrails.output import unauthorised_wording
from friis.orchestration.compose import Draft
from friis.schemas import Summary

MAX_SENTENCES = 3
MAX_WORDS = 100  # the prompt asks for 70; this stops a runaway reply

# A sentence that tells the reader what to do: an order at its start, or "you" or "we"
# under an obligation. A rule stated as a rule ("exposure must remain below 25%") is
# neither. Kept narrow on purpose: a summary wrongly refused costs one rewrite, and a
# summary of advice that got through is the fault of review log F80.
_INSTRUCTS = re.compile(
    r"(^|[.!?;:]\s+)[\"'(]*(do not|don't|never|please|ensure|make sure|consider|avoid)\b"
    r"|\b(you|we)\s+(should|must|need to|ought to|have to)\b",
    re.IGNORECASE,
)


def instructs(sentence: str) -> bool:
    """Whether a summary sentence tells the reader what to do. A summary restates the
    evidence; advice is not FRIIS's to give, whatever the sentence cites."""
    return bool(_INSTRUCTS.search(sentence))


def evidence_lines(written: Draft) -> tuple[str, str]:
    """What the writer and the checker are shown: the answer's claims, one a line with
    its sources, and the list of sources a sentence may name."""
    lines = [f"- {c.text} (sources: {', '.join(c.sources)})" for c in written.claims]
    sources = dict.fromkeys(s for c in written.claims for s in c.sources)
    return "\n".join(lines), "\n".join(sources)


def summary_text(summary: Summary) -> str:
    return " ".join(s.text for s in summary.sentences)


def summary_problems(summary: Summary, written: Draft, question: str) -> list[str]:
    """What code finds wrong with a summary, each as an instruction the writer can act
    on. An empty list means it passed."""
    text = summary_text(summary)
    allowed = {s for c in written.claims for s in c.sources}
    problems = [
        f'The number "{n}" is not in the evidence. Remove it, or copy the evidence exactly.'
        # D10: a summary may repeat a number the user wrote, as the answer may.
        for n in dict.fromkeys(ungrounded_numbers(text, [written.answer, question]))
    ]
    for sentence in summary.sentences:
        unknown = [s for s in sentence.sources if s not in allowed]
        if not sentence.sources:
            problems.append(f'Name the sources of this sentence: "{sentence.text}"')
        elif unknown:
            problems.append(f"Cite only sources from the list. Not in it: {', '.join(unknown)}.")
    problems += [
        f"Remove the {kind.replace('_', ' ')} wording: FRIIS advises and approves nothing."
        for kind in unauthorised_wording(text)
    ]
    problems += [
        f'Say what the sources state; do not tell the reader what to do: "{sentence.text}"'
        for sentence in summary.sentences
        if instructs(sentence.text)
    ]
    if len(summary.sentences) > MAX_SENTENCES or len(text.split()) > MAX_WORDS:
        problems.append("Shorten it: at most 3 sentences and 70 words.")
    return problems


def rewrite_request(summary: Summary, problems: list[str]) -> str:
    """The critique the writer gets with its one rewrite: its own text, and what to fix."""
    listed = "\n".join(f"- {p}" for p in problems)
    return f"Your earlier summary: {summary_text(summary)}\nProblems to fix:\n{listed}"
