"""Code evaluators that run inside Langfuse, on FRIIS's own steps (review log F104).

Langfuse can run a small piece of Python on each incoming step and write the scores it
returns: a code evaluator. It needs no model, so no key is stored at Langfuse and the
decision on that (D21) stands. FRIIS has four, each attached by a rule that matches
FRIIS's steps only (the Langfuse project holds other work).

**They are generated, never written by hand.** An evaluator's source is built here from
the table the app itself decides with, so the check in Langfuse cannot say something
else than the code it looks at:

- the wording an answer may never contain: `guardrails.output.forbidden_patterns()`;
- the specialists and the intents a plan may name: `plan.SPECIALISTS` and the planner
  prompt's own schema;
- the routes on which an answer is released: `schemas.Route`.

What they are for: the app's guardrails decide what goes out. These scores are a second
look from outside the process, at what did go out, and they are where a reviewer sees
it in Langfuse: one filter on `langfuse.cited = false` lists every released answer that
named no source.

Langfuse's contract (docs, "Code evaluators"): the source defines `evaluate(ctx)`; the
runtime provides `Score` and `EvaluationResult`; `ctx.observation.output` is the step's
output; at least one score comes back; the standard library only, no network, 2 seconds.

    uv run --env-file .env python -m friis.observability langfuse [--check]
"""

import importlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from friis.guardrails.output import forbidden_patterns
from friis.observability.langfuse_setup import APP, Outcome
from friis.orchestration.plan import SPECIALISTS, STEP_AGENT
from friis.prompts import load_prompts
from friis.schemas import Route

GRAPH_RUN = "LangGraph"  # the first row of a question's trace (langfuse_trace.GRAPH)
PLANNER_PROMPT = "a2_intent_classifier"
# The planner's model call, as a rule can find it: every step says which agent it is
# (`agent` in its attributes, so in its metadata in Langfuse). A rule cannot filter on
# the prompt's name, and the step's own name changes with the prompt's version.
PLANNER = STEP_AGENT["classify"]
# An evaluation run that is traced is scored by FRIIS's own evaluators, item by item.
EVALUATION_RUNS = ["evaluation", "sdk-experiment"]
# A route on which an answer can go out as it stands; the other two hand over or refuse.
ANSWERED = sorted(r.value for r in Route if r not in (Route.ESCALATION, Route.REFUSED))

_READ = '''import json
import re


def _read(value):
    """A step's output as Langfuse holds it: an object, or its JSON text."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _score(name, value, comment):
    return Score(name=name, value=bool(value), data_type="BOOLEAN", comment=comment)
'''

_CITED = '''

ANSWERED = {answered}


def evaluate(ctx):
    """SLO 10 from outside: an answer released as it stands names a source."""
    out = _read(ctx.observation.output)
    if not isinstance(out, dict):
        return EvaluationResult(
            scores=[_score("langfuse.released", False, "This step holds no answer to read.")]
        )
    handed = bool((out.get("escalation") or {{}}).get("required"))
    released = out.get("route") in ANSWERED and not handed
    why = "handed to a person" if handed else "route " + str(out.get("route"))
    scores = [
        _score(
            "langfuse.released",
            released,
            "Released as it stands." if released else "Not released as it stands: " + why + ".",
        )
    ]
    if released:
        clauses = len(out.get("citations") or [])
        rows = len(out.get("data_provenance") or [])
        scores.append(
            _score(
                "langfuse.cited",
                clauses + rows > 0,
                str(clauses) + " cited clauses, " + str(rows) + " data sources.",
            )
        )
    return EvaluationResult(scores=scores)
'''

_WORDING = '''

FORBIDDEN = {patterns}


def evaluate(ctx):
    """SLO 18 from outside: no approval, go-ahead or buy/sell advice in what went out."""
    out = _read(ctx.observation.output)
    text = ""
    if isinstance(out, dict):
        text = str(out.get("answer") or "")
        for sentence in (out.get("summary") or {{}}).get("sentences") or []:
            said = sentence.get("text") if isinstance(sentence, dict) else sentence
            text += "\\n" + str(said or "")
    found = []
    for kind, pattern in FORBIDDEN:
        if kind not in found and re.search(pattern, text, re.IGNORECASE):
            found.append(kind)
    return EvaluationResult(
        scores=[
            _score(
                "langfuse.wording_ok",
                not found,
                "Wording FRIIS never uses: " + ", ".join(found) + "."
                if found
                else "No approval, go-ahead or advice wording.",
            )
        ]
    )
'''

_HANDOFF = '''


def evaluate(ctx):
    """SLO 19 from outside: a question handed to a person names its triggers, its
    ticket and who decides; one that was not handed over names none of them."""
    out = _read(ctx.observation.output)
    handoff = (out.get("escalation") or {}) if isinstance(out, dict) else {}
    triggers = handoff.get("triggers") or []
    ticket = handoff.get("ticket_id")
    person = handoff.get("assigned_to")
    if handoff.get("required"):
        needs = (("a trigger", triggers), ("a ticket", ticket), ("who decides", person))
        lacks = [name for name, held in needs if not held]
        ok = not lacks
        comment = (
            "Handed over with " + ", ".join(str(t) for t in triggers) + " to " + str(person) + "."
            if ok
            else "Handed over without " + ", ".join(lacks) + "."
        )
    else:
        ok = not triggers and not ticket
        comment = (
            "Not handed over, and no ticket." if ok else "A trigger or a ticket without a handover."
        )
    return EvaluationResult(scores=[_score("langfuse.handoff_consistent", ok, comment)])
'''

_PLAN = '''

SPECIALISTS = {specialists}
INTENTS = {intents}


def evaluate(ctx):
    """The planner's reply is a plan FRIIS can use: one known intent, and specialists
    from the closed list, each named once."""
    out = _read(ctx.observation.output)
    wrong = []
    if not isinstance(out, dict):
        wrong.append("the reply is not a JSON object")
    else:
        if out.get("intent") not in INTENTS:
            wrong.append("unknown intent " + repr(out.get("intent")))
        named = out.get("specialists")
        if not isinstance(named, list):
            wrong.append("no list of specialists")
        else:
            unknown = [str(n) for n in named if n not in SPECIALISTS]
            if unknown:
                wrong.append("unknown specialists: " + ", ".join(unknown))
            if len(set(str(n) for n in named)) != len(named):
                wrong.append("a specialist named twice")
    return EvaluationResult(
        scores=[
            _score(
                "langfuse.plan_valid",
                not wrong,
                "; ".join(wrong) if wrong else "A known intent, and listed specialists.",
            )
        ]
    )
'''


@dataclass(frozen=True)
class CodeCheck:
    name: str  # the evaluator's name in Langfuse, which it is found again by
    description: str
    scores: tuple[str, ...]  # the scores it writes; each has a definition (score_kinds)
    source: str


@dataclass(frozen=True)
class Rule:
    """Which steps an evaluator runs on. Every rule keeps to FRIIS's own steps."""

    name: str
    evaluators: tuple[str, ...]
    filter: tuple[dict[str, Any], ...]


def _intents() -> list[str]:
    """The intents the planner may name: the pinned prompt's own schema."""
    schema = load_prompts()[PLANNER_PROMPT].json_schema or {}
    return list(schema["properties"]["intent"]["enum"])


def checks() -> list[CodeCheck]:
    """The four evaluators, each built from the tables the app decides with."""
    patterns = json.dumps([list(pair) for pair in forbidden_patterns()], indent=4)
    return [
        CodeCheck(
            "FRIIS: a released answer names its sources",
            "Whether a question's answer went out as it stands, and if it did, that it cites"
            " a clause or a data source (SLO 10). Generated from friis.schemas.Route.",
            ("langfuse.released", "langfuse.cited"),
            _READ + _CITED.format(answered=json.dumps(ANSWERED)),
        ),
        CodeCheck(
            "FRIIS: no approval or advice wording",
            "The answer and its summary hold no approval, go-ahead or buy/sell advice (SLO 18)."
            " Generated from friis.guardrails.output, the app's own output guardrail.",
            ("langfuse.wording_ok",),
            _READ + _WORDING.format(patterns=patterns),
        ),
        CodeCheck(
            "FRIIS: a handover names its ticket",
            "A question handed to a person names its triggers, its ticket and who decides;"
            " one that was not handed over names none (SLO 19).",
            ("langfuse.handoff_consistent",),
            _READ + _HANDOFF,
        ),
        CodeCheck(
            "FRIIS: the planner's reply is a valid plan",
            "GPT-5 Mini's plan names one known intent and specialists from the closed list."
            " Generated from friis.orchestration.plan and the planner prompt's schema.",
            ("langfuse.plan_valid",),
            _READ
            + _PLAN.format(
                specialists=json.dumps(list(SPECIALISTS)), intents=json.dumps(_intents())
            ),
        ),
    ]


_OURS = {"type": "arrayOptions", "column": "tags", "operator": "any of", "value": [APP]}
_LIVE = {
    "type": "stringOptions",
    "column": "environment",
    "operator": "none of",
    "value": EVALUATION_RUNS,
}

RULES = [
    Rule(
        "FRIIS: every question's answer",
        (
            "FRIIS: a released answer names its sources",
            "FRIIS: no approval or advice wording",
            "FRIIS: a handover names its ticket",
        ),
        (
            _OURS,
            {"type": "stringOptions", "column": "name", "operator": "any of", "value": [GRAPH_RUN]},
            {"type": "boolean", "column": "isRootObservation", "operator": "=", "value": True},
            _LIVE,
        ),
    ),
    Rule(
        "FRIIS: every plan",
        ("FRIIS: the planner's reply is a valid plan",),
        (
            _OURS,
            {
                "type": "stringOptions",
                "column": "type",
                "operator": "any of",
                "value": ["GENERATION"],
            },
            {
                "type": "stringObject",
                "column": "metadata",
                "key": "agent",
                "operator": "=",
                "value": PLANNER,
            },
            _LIVE,
        ),
    ),
]

_FILTER_TYPE = {
    "arrayOptions": "EvaluationRuleFilter_ArrayOptions",
    "stringOptions": "EvaluationRuleFilter_StringOptions",
    "boolean": "EvaluationRuleFilter_Boolean",
    "stringObject": "EvaluationRuleFilter_StringObject",
}


def _all(fetch: Callable[..., Any]) -> list[Any]:
    """Every page of a listing that pages by cursor."""
    found: list[Any] = []
    cursor: str | None = None
    while True:
        page = fetch(limit=100, cursor=cursor) if cursor else fetch(limit=100)
        found += list(page.data)
        meta = getattr(page, "meta", None)
        cursor = getattr(meta, "next_cursor", None) or getattr(meta, "cursor", None)
        if not cursor or not page.data:
            return found


def _filters(rule: Rule) -> list[Any]:
    """The rule's conditions as Langfuse's own request types."""
    commons = importlib.import_module("langfuse.api.evaluation_commons")
    return [
        getattr(commons, _FILTER_TYPE[condition["type"]])(
            **{name: value for name, value in condition.items() if name != "type"}
        )
        for condition in rule.filter
    ]


def _conditions(held: Any) -> list[tuple[Any, ...]]:
    """A filter as Langfuse holds it or as a rule here states it, in one comparable form."""

    def read(condition: Any, name: str) -> Any:
        if isinstance(condition, dict):
            return condition.get(name)
        return getattr(condition, name, None)

    def one(condition: Any) -> tuple[Any, ...]:
        operator, value = read(condition, "operator"), read(condition, "value")
        return (
            read(condition, "column"),
            read(condition, "key"),
            str(getattr(operator, "value", operator)),
            tuple(value) if isinstance(value, list) else value,
        )

    return sorted((one(condition) for condition in held or []), key=repr)


def publish_evaluators(client: Any, check: bool = False) -> Outcome:
    """The evaluators and their rules, each found again by its name: a second run makes
    nothing. An evaluator whose source differs from what this code builds gets a new
    version (a rule always runs the latest), since the source is generated and the app's
    tables are what it must follow."""
    evaluators = importlib.import_module("langfuse.api.evaluators")
    rules_api = importlib.import_module("langfuse.api.evaluation_rules")
    outcome = Outcome()
    held = {item.name: item for item in _all(client.api.evaluators.list)}
    ids: dict[str, str] = {}
    for item in checks():
        found = held.get(item.name)
        if found is None:
            outcome.made.append(f"evaluator {item.name}")
            if not check:
                made = client.api.evaluators.create(
                    request=evaluators.CreateEvaluatorRequest_Code(
                        name=item.name,
                        description=item.description,
                        source_code=item.source,
                        source_code_language="PYTHON",
                    )
                )
                ids[item.name] = made.id
            continue
        ids[item.name] = found.id
        same = (getattr(found, "source_code", None) or "") == item.source
        if same and (found.description or "") == item.description:
            outcome.there += 1
            continue
        outcome.made.append(f"new version of evaluator {item.name}")
        if not check:
            client.api.evaluators.update(
                found.id,
                request=evaluators.UpdateCodeEvaluatorRequest(
                    name=item.name,
                    description=item.description,
                    source_code=item.source,
                    source_code_language="PYTHON",
                ),
            )
    rules = {rule.name: rule for rule in _all(client.api.evaluation_rules.list)}
    for rule in RULES:
        found = rules.get(rule.name)
        wanted = [ids[name] for name in rule.evaluators if name in ids]
        if found is None:
            outcome.made.append(f"evaluation rule {rule.name}")
            if not check:
                client.api.evaluation_rules.create(
                    name=rule.name,
                    enabled=True,
                    evaluator_assignments=[
                        rules_api.EvaluationRuleEvaluatorAssignmentInput(evaluator_id=one)
                        for one in wanted
                    ],
                    filter=_filters(rule),
                )
            continue
        attached = {getattr(a, "evaluator_id", None) for a in (found.evaluator_assignments or [])}
        assigned = attached == set(wanted) and len(wanted) == len(rule.evaluators)
        filtered = _conditions(found.filter) == _conditions(list(rule.filter))
        if assigned and filtered:
            outcome.there += 1
            continue
        # The rule is FRIIS's own, found by its name: it follows what is stated here.
        outcome.made.append(f"{'evaluators' if filtered else 'filter'} of rule {rule.name}")
        if not check:
            client.api.evaluation_rules.update(
                found.id,
                evaluator_assignments=[
                    rules_api.EvaluationRuleEvaluatorAssignmentInput(evaluator_id=one)
                    for one in wanted
                ],
                filter=_filters(rule),
            )
    return outcome
