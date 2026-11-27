"""What FRIIS keeps in Langfuse beside its traces: what each score means, a dashboard,
and a queue for a person who reads the answers.

    uv run --env-file .env python -m friis.observability langfuse          # publish
    uv run --env-file .env python -m friis.observability langfuse --check  # write nothing

Three things, each made once and found again by its name, so the command can be run
again and changes nothing that is already there:

- **Score configs.** Every score FRIIS writes gets a definition in Langfuse: its type,
  its range and what it measures (`score_kinds`). A score is then written against the
  definition that carries its name (`config_links`, `ScoreLink`), so Langfuse shows a
  yes/no score as yes or no, charts its true-rate, and refuses a value outside a range.
- **A dashboard** of FRIIS's questions: how many by route, how long, what they cost, how
  often one goes to a person, and what the evaluators scored (`WIDGETS`).
- **A queue for a person** over one experiment's items: the reader sees each question,
  what was expected and what FRIIS answered, and marks the answer (`HUMAN`). It is the
  third evaluator, beside code and the judge model, which is the writer's own model (D3).

The Langfuse project also holds other work. The dashboard, its widgets and the queue say
FRIIS in their names; a score's definition has to carry the score's own name, so a
definition of another type found under one of FRIIS's names is a problem this command
names, never something it changes.
"""

import importlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

DASHBOARD = "FRIIS: questions, cost and checks"
# The tag on every trace FRIIS sends, and on each of its steps (the exporter adds it).
# The Langfuse project holds other work too: a filter on this tag is FRIIS's traces,
# steps and scores, in the trace list and in the dashboard's widgets.
APP = "friis"
QUESTION = "LangGraph ·"  # a question's trace is named by the run and its route
HUMAN = "human.accuracy"  # a person's reading of an answer, beside judge.accuracy
LOOK_BACK = timedelta(days=365)  # how far back an experiment is looked for


@dataclass(frozen=True)
class ScoreKind:
    """One score FRIIS writes, as Langfuse is told about it."""

    name: str
    data_type: str  # NUMERIC, BOOLEAN or CATEGORICAL
    description: str
    min_value: float | None = None
    max_value: float | None = None
    categories: tuple[tuple[str, float], ...] = ()  # (label, value)

    def differs_from(self, config: Any) -> list[str]:
        """Where a definition in Langfuse is not this one: its type, range or categories.
        Its description is not compared here: `publish_score_configs` writes it again."""
        held = tuple((c.label, float(c.value)) for c in (config.categories or []))
        found = []
        if _text(config.data_type) != self.data_type:
            found.append(f"is {_text(config.data_type)}, FRIIS writes {self.data_type}")
        if (config.min_value, config.max_value) != (self.min_value, self.max_value):
            found.append(f"ranges {config.min_value} to {config.max_value}")
        # Langfuse gives a yes/no definition its two categories itself (True, False):
        # only a CATEGORICAL one has categories that are FRIIS's to compare.
        if self.data_type == "CATEGORICAL" and held != self.categories:
            found.append(f"has the categories {[label for label, _ in held]}")
        return found


def _text(value: Any) -> str:
    """An SDK enumeration's value, or the text itself."""
    return str(getattr(value, "value", value))


def score_kinds() -> list[ScoreKind]:
    """Every score FRIIS writes: on each question, by each evaluator, by a reader."""
    # The evaluation package imports the tracer: it is read here, never at import.
    from friis.evaluation.experiments import score_name, what  # noqa: PLC0415
    from friis.evaluation.judge import JUDGED  # noqa: PLC0415
    from friis.evaluation.report import CHECKS  # noqa: PLC0415

    def rate(name: str, description: str) -> ScoreKind:
        return ScoreKind(name, "NUMERIC", description, 0.0, 1.0)

    on_each_question = [
        rate("confidence", "A8's confidence in the draft it checked (0.70 is the line to answer)"),
        ScoreKind("verified", "BOOLEAN", "A8 passed the draft"),
        ScoreKind("escalated", "BOOLEAN", "The question went to a person: a trigger fired"),
        ScoreKind("summarised", "BOOLEAN", "A summary was tried: yes, kept; no, dropped"),
        ScoreKind("slo.answer_ms", "NUMERIC", "SLO 4: time to the checked answer (ms)", 0.0),
        ScoreKind(
            "slo.latency_met",
            "BOOLEAN",
            "SLO 4: the checked answer came inside its route's target (3 s, or 6 s multi-agent)",
        ),
        ScoreKind(
            "slo.cost_usd", "NUMERIC", "SLO 17: the question's model and embedding cost", 0.0
        ),
        ScoreKind("slo.cost_met", "BOOLEAN", "SLO 17: the question cost no more than its cap"),
    ]
    by_an_evaluator = [rate(score_name(check), what(check)) for check in (*CHECKS, *JUDGED)]
    of_a_run = [
        ScoreKind("latency_ms", "NUMERIC", "An item's time to the complete response (ms)", 0.0),
        ScoreKind("llm_cost_usd", "NUMERIC", "An item's model and embedding cost (USD)", 0.0),
        rate("code.factual_repeatability", "SLO 20: items with the same facts in every run"),
        rate("code.exact_answer_repeatability", "Items with the same answer text in every run"),
    ]
    # Written by the code evaluators that run inside Langfuse (langfuse_evaluators.py):
    # a second look, from outside the process, at what went out.
    by_langfuse = [
        ScoreKind("langfuse.released", "BOOLEAN", "The answer went out as it stands"),
        ScoreKind("langfuse.cited", "BOOLEAN", "SLO 10: a released answer names a source"),
        ScoreKind(
            "langfuse.wording_ok", "BOOLEAN", "SLO 18: no approval, go-ahead or advice wording"
        ),
        ScoreKind(
            "langfuse.handoff_consistent",
            "BOOLEAN",
            "SLO 19: a handover names its triggers, its ticket and who decides",
        ),
        ScoreKind(
            "langfuse.plan_valid", "BOOLEAN", "The planner named a known intent and specialists"
        ),
    ]
    reader = ScoreKind(
        HUMAN,
        "CATEGORICAL",
        "A person's reading of FRIIS's answer against the item's expected output. It stands"
        " beside judge.accuracy, whose judge is the writer's own model (D3)",
        categories=(("Right", 1.0), ("Partly", 0.5), ("Wrong", 0.0)),
    )
    return [*on_each_question, *by_an_evaluator, *of_a_run, *by_langfuse, reader]


@dataclass(frozen=True)
class ScoreLink:
    """A score's definition in Langfuse, as far as writing a score against it needs."""

    config_id: str
    data_type: str
    min_value: float | None = None
    max_value: float | None = None

    def for_value(self, value: float) -> dict[str, str]:
        """What to pass with a score so Langfuse holds it to its definition, or nothing
        when the value does not fit it: the score is then written as it always was, and
        is never lost to a definition."""
        if self.data_type == "BOOLEAN":
            fits = value in (0.0, 1.0)
        elif self.data_type == "NUMERIC":
            low = self.min_value is None or value >= self.min_value
            fits = low and (self.max_value is None or value <= self.max_value)
        else:
            fits = False  # a category is a person's to choose: code writes none
        return {"config_id": self.config_id, "data_type": self.data_type} if fits else {}


# The dashboard's widgets, in Langfuse's own query shape (its metrics views, dimensions
# and measures). Each is found again by its name.
_ROOT = {"column": "isRootObservation", "operator": "=", "type": "boolean", "value": True}
_QUESTION = {"column": "traceName", "operator": "starts with", "type": "string", "value": QUESTION}
_OURS = {"column": "tags", "operator": "any of", "type": "arrayOptions", "value": [APP]}


def _named(score: str, operator: str = "=") -> dict[str, Any]:
    return {"column": "name", "operator": operator, "type": "string", "value": score}


WIDGETS: list[dict[str, Any]] = [
    {
        "name": "FRIIS: questions by route",
        "description": "How many questions took each route. A trace is named by its route",
        "view": "observations",
        "dimensions": ["traceName"],
        "metrics": [("count", "count")],
        "filters": [_ROOT, _QUESTION],
        "chart_type": "PIE",
        "at": (0, 0, 4, 5),
    },
    {
        "name": "FRIIS: time of a question by route (P95, ms)",
        "description": "To the complete response. SLO 4 is the time to the checked answer",
        "view": "observations",
        "dimensions": ["traceName"],
        "metrics": [("latency", "p95")],
        "filters": [_ROOT, _QUESTION],
        "chart_type": "HORIZONTAL_BAR",
        "at": (4, 0, 4, 5),
    },
    {
        "name": "FRIIS: where the time goes (P95 by step, ms)",
        "description": "Each agent's step and each call it made",
        "view": "observations",
        "dimensions": ["name"],
        "metrics": [("latency", "p95")],
        "filters": [_OURS],
        "chart_type": "HORIZONTAL_BAR",
        "at": (8, 0, 4, 5),
    },
    {
        "name": "FRIIS: model cost per day (USD)",
        "description": "Chat and embedding calls, by model",
        "view": "observations",
        "dimensions": ["providedModelName"],
        "metrics": [("totalCost", "sum")],
        "filters": [_OURS],
        "chart_type": "BAR_TIME_SERIES",
        "at": (0, 5, 6, 5),
    },
    {
        "name": "FRIIS: cost by prompt (USD)",
        "description": "Which prompt's calls cost what. Each call links to its prompt version",
        "view": "observations",
        "dimensions": ["promptName"],
        "metrics": [("totalCost", "sum")],
        "filters": [_OURS],
        "chart_type": "HORIZONTAL_BAR",
        "at": (6, 5, 6, 5),
    },
    {
        "name": "FRIIS: questions that went to a person (share)",
        "description": "The true-rate of the score `escalated`",
        "view": "scores-boolean",
        "dimensions": [],
        "metrics": [("value", "avg")],
        "filters": [_named("escalated"), _OURS],
        "chart_type": "LINE_TIME_SERIES",
        "at": (0, 10, 6, 5),
    },
    {
        "name": "FRIIS: A8's confidence (average)",
        "description": "The score `confidence`, on answers released and on those escalated",
        "view": "scores-numeric",
        "dimensions": [],
        "metrics": [("value", "avg")],
        "filters": [_named("confidence"), _OURS],
        "chart_type": "LINE_TIME_SERIES",
        "at": (6, 10, 6, 5),
    },
    {
        "name": "FRIIS: what the code checks scored (average by check)",
        "description": "Experiment items, every `code.` score: checks made by FRIIS's code",
        "view": "scores-numeric",
        "dimensions": ["name"],
        "metrics": [("value", "avg")],
        "filters": [_named("code.", "starts with")],
        "chart_type": "HORIZONTAL_BAR",
        "at": (0, 15, 6, 7),
    },
    {
        "name": "FRIIS: what the judge model scored (average by check)",
        "description": "Experiment items, every `judge.` score: by gpt-5-mini, the writer's"
        " own model (D3)",
        "view": "scores-numeric",
        "dimensions": ["name"],
        "metrics": [("value", "avg")],
        "filters": [_named("judge.", "starts with")],
        "chart_type": "HORIZONTAL_BAR",
        "at": (6, 15, 6, 7),
    },
]


@dataclass
class Outcome:
    made: list[str] = field(default_factory=list)  # what was created, or would be
    problems: list[str] = field(default_factory=list)  # what a person has to settle
    there: int = 0  # what was already there as FRIIS has it


def _pages(fetch: Callable[..., Any], limit: int = 100) -> list[Any]:
    found: list[Any] = []
    page = 1
    while True:
        got = fetch(page=page, limit=limit).data
        found += got
        if len(got) < limit:
            return found
        page += 1


def _configs(client: Any) -> dict[str, Any]:
    """Langfuse's score definitions in use, by name. An archived one is not in use."""
    held = _pages(client.api.score_configs.get)
    return {config.name: config for config in held if not getattr(config, "is_archived", False)}


def config_links(client: Any) -> dict[str, ScoreLink]:
    """Every score definition in Langfuse, by the name of the score it defines. Read
    once, when the process starts: the exporter then writes each score against it."""
    return {
        name: ScoreLink(config.id, _text(config.data_type), config.min_value, config.max_value)
        for name, config in _configs(client).items()
    }


def publish_score_configs(client: Any, check: bool = False) -> Outcome:
    """A definition for each score that has none. One that is there with another type or
    range is a problem to settle in Langfuse, where a definition's type cannot change."""
    held = _configs(client)
    outcome = Outcome()
    for kind in score_kinds():
        config = held.get(kind.name)
        if config is None:
            outcome.made.append(f"score config {kind.name}")
            if not check:
                client.api.score_configs.create(**_as_config(kind))
        elif different := kind.differs_from(config):
            outcome.problems.append(f"score config {kind.name} {'; '.join(different)}")
        elif (config.description or "") != kind.description:
            outcome.made.append(f"description of score config {kind.name}")
            if not check:
                client.api.score_configs.update(config.id, description=kind.description)
        else:
            outcome.there += 1
    return outcome


def _as_config(kind: ScoreKind) -> dict[str, Any]:
    shape: dict[str, Any] = {
        "name": kind.name,
        "data_type": kind.data_type,
        "description": kind.description,
    }
    if kind.min_value is not None:
        shape["min_value"] = kind.min_value
    if kind.max_value is not None:
        shape["max_value"] = kind.max_value
    if kind.categories:
        shape["categories"] = [{"label": label, "value": value} for label, value in kind.categories]
    return shape


def publish_dashboard(client: Any, check: bool = False) -> Outcome:
    """The widgets that are missing, then the dashboard that places them. What is there
    under its name is left as it is: a person may have rearranged it. To have one built
    again, delete it in Langfuse and run the command."""
    api = client.api.unstable
    widgets = {widget.name: widget.id for widget in _pages(api.dashboard_widgets.list)}
    outcome = Outcome()
    for widget in WIDGETS:
        if widget["name"] in widgets:
            outcome.there += 1
            continue
        outcome.made.append(f"widget {widget['name']}")
        if check:
            continue
        made = api.dashboard_widgets.create(
            name=widget["name"],
            description=widget["description"],
            view=widget["view"],
            dimensions=[{"field": name} for name in widget["dimensions"]],
            metrics=[{"measure": measure, "agg": agg} for measure, agg in widget["metrics"]],
            filters=widget["filters"],
            chart_type=widget["chart_type"],
            chart_config={"type": widget["chart_type"], "row_limit": 20},
        )
        widgets[widget["name"]] = made.id
    if any(board.name == DASHBOARD for board in _pages(api.dashboards.list)):
        outcome.there += 1
        return outcome
    outcome.made.append(f"dashboard {DASHBOARD}")
    if not check:
        board = api.dashboards.create(
            name=DASHBOARD,
            description="FRIIS's questions by route, their time and cost, how often one goes"
            " to a person, and what the evaluators scored. Made by python -m"
            " friis.observability langfuse.",
        )
        # The SDK's own type for a placement: it knows the names Langfuse's API uses.
        placed: Any = importlib.import_module(
            "langfuse.api.unstable.dashboards"
        ).CreateDashboardPlacementRequest_Widget
        for widget in WIDGETS:
            x, y, width, height = widget["at"]
            api.dashboards.add_placement(
                board.id,
                request=placed(
                    widget_id=widgets[widget["name"]], x=x, y=y, width=width, height=height
                ),
            )
    return outcome


def queue_name(experiment: str) -> str:
    return f"FRIIS: a person reads {experiment}"


def publish_review_queue(client: Any, experiment: str, check: bool = False) -> Outcome:
    """A queue of one experiment's items for a person, who marks each answer (`HUMAN`).
    Made once for an experiment, in the order of its items, and left alone after that."""
    name = queue_name(experiment)
    outcome = Outcome()
    if any(queue.name == name for queue in _pages(client.api.annotation_queues.list_queues)):
        outcome.there += 1
        return outcome
    reading = config_links(client).get(HUMAN)
    if reading is None and not check:
        outcome.problems.append(f"no score config {HUMAN} in Langfuse: the queue needs it")
        return outcome
    items: dict[str, str] = {}  # the item's ID -> its trace
    cursor = None
    while True:
        page = client.api.experiments.list_items(
            from_start_time=datetime.now(UTC) - LOOK_BACK,
            experiment_name=experiment,
            limit=100,
            cursor=cursor,
        )
        items |= {item.experiment_item_id: item.trace_id for item in page.data}
        cursor = getattr(page.meta, "cursor", None)
        if not cursor or not page.data:
            break
    if not items:
        outcome.problems.append(f"the experiment {experiment} has no item in Langfuse")
        return outcome
    outcome.made.append(f"queue {name} ({len(items)} items)")
    if not check and reading is not None:
        queue = client.api.annotation_queues.create_queue(
            name=name,
            description="One evaluation question each: what was asked, what was expected,"
            f" and what FRIIS answered. Mark the answer {HUMAN}: Right, Partly or Wrong,"
            " with a comment that says what is wrong.",
            score_config_ids=[reading.config_id],
        )
        for item_id in sorted(items):
            client.api.annotation_queues.create_queue_item(
                queue.id, object_id=items[item_id], object_type="TRACE"
            )
    return outcome
