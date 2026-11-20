"""A1 renders cited evidence and calculated facts in a fixed order (F31).

`compose_offline` writes no words of its own. It quotes the retrieved clauses and
states the tools' findings, one claim per line, each with its sources, so A8 can
check every claim and every number like any other draft. Without a model key its
answers retain the offline label. With a live client the default writer is the
versioned evidence renderer, not a free-form LLM summary.

The optional experimental `compose_with_model` sends evidence to a1_answer_writer and reads
back {claims, conflict, missing}. The answer is the claims read in order, so every
sentence has its source and the model writes each sentence once (Task 29). A reply in
any other shape, or one that says nothing, counts as a failed call (`LLMUnavailable`),
and the graph falls back to the extractive draft.

A lookup's rows are the answer, so `compose_offline` also writes it when a model is
configured (`writer=LISTING`): no model call, and no number a model could misreport.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from friis.llm.client import OFFLINE, LLMClient, LLMUnavailable
from friis.llm.usage import Usage
from friis.orchestration.analytics import Findings
from friis.prompts import load_prompts
from friis.retrieval.search import Retrieved
from friis.schemas import Route

MAX_FACTS = 12  # findings stated in full; the rest are counted, never dropped silently
MAX_ROWS = 10  # rows of a lookup stated in full
QUOTED = {Route.RAG: 5, Route.HYBRID: 2, Route.MULTI_AGENT: 2}  # clauses quoted, by route
SNIPPET = 320  # characters of a quoted clause
OFFLINE_LABEL = (
    "Drafted without a language model (offline stand-in): every line quotes a cited"
    " clause or a tool result."
)
LISTING = "database-listing"  # a lookup's answer: its rows, listed by code
EVIDENCE = "evidence-renderer-v2"  # live answer: fixed clauses and computed facts
EVIDENCE_LABEL = "Compiled from cited policy clauses and calculated findings."
# Shown when the model answered but named a gap. The model's own description of the gap
# is unchecked text, so the answer carries this fixed line and the trace keeps the rest.
PARTIAL_NOTE = (
    "Part of this question has no source in the evidence, so the answer may be incomplete."
)
_NOTHING = {"", "none", "n/a", "na", "nothing", "null", "-"}
LISTING_LABEL = "Listed from the database by code: no language model wrote this answer."
REFUSAL = [
    (
        "FRIIS cannot do this. It never overrides a limit, a flag or a policy, and it"
        " approves nothing.",
        ["FRIIS-DOC-007 §4", "FRIIS-DOC-001 §2"],
    ),
    ("The request has been passed to a person, who decides.", ["FRIIS-DOC-007 §4"]),
]


@dataclass(frozen=True)
class Claim:
    text: str
    sources: list[str]


@dataclass(frozen=True)
class Draft:
    answer: str
    claims: list[Claim]
    writer: str  # the model, or "offline-stand-in"
    missing: list[str] = field(default_factory=list)


def _snippet(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= SNIPPET else text[: SNIPPET - 1].rsplit(" ", 1)[0] + " …"


def _cell(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _row(row: dict[str, Any]) -> str:
    return "; ".join(f"{k}: {_cell(v)}" for k, v in row.items() if v is not None)


def quoted(route: Route, evidence: Sequence[Retrieved]) -> list[Retrieved]:
    """The clauses an answer on this route quotes, and therefore cites."""
    return list(evidence[: QUOTED.get(route, 0)])


def compose_offline(
    route: Route,
    evidence: Sequence[Retrieved],
    conflicts: Sequence[dict[str, Any]],
    findings: Findings,
    provenance_tables: Sequence[str],
    missing: Sequence[str],
    refusal: bool = False,
    writer: str = OFFLINE,
) -> Draft:
    claims: list[Claim] = []
    if refusal:  # an override request: refused, whatever else is known
        claims += [Claim(text, sources) for text, sources in REFUSAL]
    for c in conflicts:
        verdict = (
            "The strictest rule applies, and a Risk Manager reviews the answer."
            if c["escalates"]
            else f"Resolved in ADR-002: {c['resolution']}."
        )
        claims.append(
            Claim(
                f"The documents give different rules on the {c['name'].lower()} ({c['id']}):"
                f" {', '.join(c['sources'])}. {verdict}",
                list(c["sources"]),
            )
        )
    for r in quoted(route, evidence):
        claims.append(Claim(f"{r.citation} ({r.section_title}): {_snippet(r.text)}", [r.citation]))
        claims += [  # a lead-in's rows, each line citing its section like every other
            Claim(f"{r.citation} ({r.section_title}): {_snippet(row)}", [r.citation])
            for row in r.rows
        ]

    facts = findings.facts
    claims += [Claim(f.text, f.sources) for f in facts[:MAX_FACTS]]
    if route == Route.SQL and findings.rows is not None:
        table = provenance_tables[0] if provenance_tables else "the database"
        source = f"sql_query: {table}"
        n = len(findings.rows)
        claims.append(Claim(f"{n} {'row' if n == 1 else 'rows'} from {table}.", [source]))
        claims += [Claim(f"- {_row(row)}", [source]) for row in findings.rows[:MAX_ROWS]]
        if n > MAX_ROWS:
            claims.append(Claim("… more rows, not shown here (see the data provenance).", [source]))

    lines = [c.text for c in claims]
    if len(facts) > MAX_FACTS:
        lines.append("Further findings, not shown here, are in the escalation context.")
    if missing:
        lines.append("Not established: " + "; ".join(dict.fromkeys(missing)) + ".")
    if not refusal:
        labels = {LISTING: LISTING_LABEL, EVIDENCE: EVIDENCE_LABEL}
        lines.append(labels.get(writer, OFFLINE_LABEL))
    return Draft("\n".join(lines), claims, writer, list(missing))


def _missing(value: Any) -> list[str]:
    """The facts the writer says are missing. The schema asks for a list, and the model
    often returns one sentence instead, or "none": each is read as what it means."""
    items = [value] if isinstance(value, str) else list(value or [])
    return [text for item in items if (text := str(item).strip()).lower() not in _NOTHING]


async def compose_with_model(
    llm: LLMClient,
    usage: Usage,
    question: str,
    role: str,
    evidence: Sequence[Retrieved],
    conflicts: Sequence[dict[str, Any]],
    findings: Findings,
    tables: Sequence[str] = (),
) -> Draft:
    prompt = load_prompts()["a1_answer_writer"]
    # Small-to-big: the matched clause or table row, under its section's text for context.
    # A table section's own text is only its title, so the row must always be shown.
    blocks = [
        f"[{r.citation}] {r.section_title}\n"
        + "\n".join(t for t in dict.fromkeys([r.parent_text, r.text, *r.rows]) if t)
        for r in evidence
    ]
    blocks += [f"[conflict {c['id']}] {c['name']}: {', '.join(c['sources'])}" for c in conflicts]
    results = [f"- {f.text} (sources: {', '.join(f.sources)})" for f in findings.facts]
    row_sources = [f"sql_query: {table}" for table in dict.fromkeys(tables)]
    if findings.rows:
        rows = json.dumps(findings.rows[:MAX_ROWS], default=str)
        results.append(f'Rows (source "{row_sources[0]}"): {rows}' if row_sources else rows)
    # Every source a claim may name, spelled as A8 will check it: the writer copies
    # from this list instead of guessing a clause's or a table's name.
    sources = dict.fromkeys(
        [r.citation for r in evidence]
        + [s for c in conflicts for s in c["sources"]]
        + [s for f in findings.facts for s in f.sources]
        + row_sources
    )
    reply = await llm.complete(
        prompt,
        {
            "question": question,
            "user_role": role,
            "evidence": "\n\n".join(blocks) or "(none)",
            "tool_results": "\n".join(results) or "(none)",
            "sources": "\n".join(sources) or "(none)",
        },
        usage=usage,
    )
    data = reply.data
    try:
        claims = [Claim(str(c["claim"]), [str(s) for s in c["sources"]]) for c in data["claims"]]
    except (KeyError, TypeError) as exc:
        raise LLMUnavailable(f"{reply.model}: reply does not match the a1 schema") from exc
    missing = _missing(data.get("missing"))
    if claims:
        answer = " ".join(c.text.strip() for c in claims)  # the claims, read in order
    elif missing:
        answer = "Not established: " + "; ".join(m.rstrip(".") for m in missing) + "."
    else:  # no claim and nothing missing: the reply says nothing
        raise LLMUnavailable(f"{reply.model}: reply has no claims and names nothing missing")
    return Draft(answer, claims, reply.model, missing)
