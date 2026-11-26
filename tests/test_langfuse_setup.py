"""What FRIIS keeps in Langfuse beside its traces: score configs, a dashboard, a queue.

No test reaches Langfuse: a stand-in holds what the command would make, and gives each
thing an ID as Langfuse does.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from friis.evaluation.experiments import score_name, what
from friis.evaluation.judge import JUDGED
from friis.evaluation.report import CHECKS
from friis.observability import langfuse_setup as setup
from friis.observability.langfuse_setup import (
    DASHBOARD,
    HUMAN,
    WIDGETS,
    ScoreLink,
    config_links,
    publish_dashboard,
    publish_review_queue,
    publish_score_configs,
    queue_name,
    score_kinds,
)

# Langfuse's metrics views with what each can group by and measure, as its API
# documents them (SDK 5.0.4): a widget that names another is refused there.
VIEWS: dict[str, tuple[set[str], set[str]]] = {
    "observations": (
        {"environment", "type", "name", "level", "version", "tags", "release", "traceName"}
        | {"providedModelName", "promptName", "promptVersion", "isRootObservation"},
        {"count", "latency", "totalTokens", "inputCost", "outputCost", "totalCost"},
    ),
    "scores-numeric": (
        {"environment", "name", "source", "dataType", "configId", "traceName", "tags"},
        {"count", "value"},
    ),
    "scores-boolean": (
        {"environment", "name", "source", "configId", "traceName", "tags", "booleanValue"},
        {"count", "value"},
    ),
}
AGGREGATIONS = {"sum", "avg", "count", "max", "min", "p50", "p75", "p90", "p95", "p99"}
CHARTS = {"LINE_TIME_SERIES", "BAR_TIME_SERIES", "HORIZONTAL_BAR", "VERTICAL_BAR", "PIE", "NUMBER"}


class Langfuse:
    """What the command uses of the client: score configs, widgets, dashboards, queues,
    and the list of an experiment's items."""

    def __init__(self, items: dict[str, list[str]] | None = None) -> None:
        self.configs: list[Any] = []
        self.widgets: list[Any] = []
        self.boards: list[Any] = []
        self.queues: list[Any] = []
        self.items = items or {}  # experiment -> its items' IDs, as Langfuse lists them
        self.writes = 0
        self.api = SimpleNamespace(
            score_configs=SimpleNamespace(
                get=self._page(lambda: self.configs),
                create=self._config,
                update=self._describe,
            ),
            unstable=SimpleNamespace(
                dashboard_widgets=SimpleNamespace(
                    list=self._page(lambda: self.widgets), create=self._widget
                ),
                dashboards=SimpleNamespace(
                    list=self._page(lambda: self.boards),
                    create=self._board,
                    add_placement=self._place,
                ),
            ),
            annotation_queues=SimpleNamespace(
                list_queues=self._page(lambda: self.queues),
                create_queue=self._queue,
                create_queue_item=self._queue_item,
            ),
            experiments=SimpleNamespace(list_items=self._items),
        )

    @staticmethod
    def _page(held: Any) -> Any:
        def fetch(*, page: int, limit: int) -> Any:
            return SimpleNamespace(data=held()[(page - 1) * limit : page * limit])

        return fetch

    def _made(self, kept: list[Any], prefix: str, **values: Any) -> Any:
        self.writes += 1
        made = SimpleNamespace(id=f"{prefix}-{len(kept) + 1}", **values)
        kept.append(made)
        return made

    def _config(self, *, name: str, data_type: str, **shape: Any) -> Any:
        categories = [SimpleNamespace(**c) for c in shape.get("categories", [])]
        if data_type == "BOOLEAN":  # Langfuse gives a yes/no definition these itself
            categories = [
                SimpleNamespace(label="True", value=1.0),
                SimpleNamespace(label="False", value=0.0),
            ]
        return self._made(
            self.configs,
            "cfg",
            name=name,
            data_type=data_type,
            description=shape.get("description"),
            min_value=shape.get("min_value"),
            max_value=shape.get("max_value"),
            categories=categories or None,
            is_archived=False,
        )

    def _describe(self, config_id: str, *, description: str) -> None:
        self.writes += 1
        next(c for c in self.configs if c.id == config_id).description = description

    def _widget(self, **shape: Any) -> Any:
        return self._made(self.widgets, "widget", **shape)

    def _board(self, *, name: str, description: str) -> Any:
        return self._made(self.boards, "board", name=name, description=description, placed=[])

    def _place(self, board_id: str, *, request: Any) -> None:
        self.writes += 1
        next(b for b in self.boards if b.id == board_id).placed.append(request)

    def _queue(self, *, name: str, description: str, score_config_ids: list[str]) -> Any:
        return self._made(
            self.queues,
            "queue",
            name=name,
            description=description,
            items=[],
            **{"score_config_ids": score_config_ids},
        )

    def _queue_item(self, queue_id: str, *, object_id: str, object_type: str) -> None:
        self.writes += 1
        next(q for q in self.queues if q.id == queue_id).items.append((object_type, object_id))

    def _items(
        self, *, from_start_time: Any, experiment_name: str, limit: int, cursor: str | None
    ) -> Any:
        """Two items a page, with a cursor while more follow."""
        held = self.items.get(experiment_name, [])
        start = int(cursor or 0)
        data = [
            SimpleNamespace(experiment_item_id=item, trace_id=f"trace-of-{item}")
            for item in held[start : start + 2]
        ]
        following = str(start + 2) if start + 2 < len(held) else None
        return SimpleNamespace(data=data, meta=SimpleNamespace(cursor=following))


# ---- What each score means --------------------------------------------------------------


def test_every_score_friis_writes_has_one_definition():
    kinds = score_kinds()
    names = [kind.name for kind in kinds]
    assert len(names) == len(set(names))
    evaluators = {score_name(check) for check in (*CHECKS, *JUDGED)}
    assert set(names) == (
        {"confidence", "verified", "escalated", "summarised"}  # on each question
        | evaluators  # by code and by the judge model, on each evaluation item
        | {"latency_ms", "llm_cost_usd"}
        | {"code.factual_repeatability", "code.exact_answer_repeatability"}  # of a run
        | {HUMAN}  # by a person
    )
    by_name = {kind.name: kind for kind in kinds}
    # A yes/no score is a BOOLEAN, a rate runs from 0 to 1, a time and a cost from 0.
    assert {by_name[n].data_type for n in ("verified", "escalated", "summarised")} == {"BOOLEAN"}
    for name in ("confidence", *evaluators):
        assert (by_name[name].data_type, by_name[name].min_value, by_name[name].max_value) == (
            "NUMERIC",
            0.0,
            1.0,
        )
    assert (by_name["latency_ms"].min_value, by_name["latency_ms"].max_value) == (0.0, None)
    # A definition says what the score's own comment says: one text, written once.
    assert by_name["code.route_match"].description == what("route_match")
    assert "the writer's own model" in by_name["judge.faithfulness"].description
    assert [label for label, _ in by_name[HUMAN].categories] == ["Right", "Partly", "Wrong"]


def test_every_score_an_evaluation_writes_fits_its_definition():
    """A check added to the evaluation gets its definition by being in CHECKS or JUDGED.
    This holds the other half: whatever value a check can give fits what is published."""
    from friis.evaluation.harness import Observation, score
    from friis.evaluation.items import load_items
    from friis.settings import REPO_ROOT

    published = {
        kind.name: ScoreLink("cfg", kind.data_type, kind.min_value, kind.max_value)
        for kind in score_kinds()
    }
    items = load_items(REPO_ROOT / "eval/golden_v1.jsonl")[:12]
    answered = [score(item, Observation(route=item.expected_output.route)) for item in items]
    failed = [score(item, Observation(route="refused", answer="No.")) for item in items]
    written = [(score_name(k), v) for scores in answered + failed for k, v in scores.items()]
    written += [(score_name(check), value) for check in JUDGED for value in (0.0, 0.75, 1.0)]
    written += [("latency_ms", 3_423.0), ("llm_cost_usd", 0.00035)]
    assert len({name for name, _ in written}) > 20
    for name, value in written:
        if value is not None:
            assert published[name].for_value(float(value)), (name, value)


def test_a_score_fits_its_definition_or_is_written_without_one():
    rate = ScoreLink("cfg-1", "NUMERIC", 0.0, 1.0)
    assert (
        rate.for_value(0.0) == rate.for_value(1.0) == {"config_id": "cfg-1", "data_type": "NUMERIC"}
    )
    assert rate.for_value(1.01) == {} and rate.for_value(-0.1) == {}
    assert ScoreLink("cfg-2", "NUMERIC", 0.0).for_value(4_200.0)  # a time has no upper end
    yes_no = ScoreLink("cfg-3", "BOOLEAN")
    assert yes_no.for_value(1.0) == {"config_id": "cfg-3", "data_type": "BOOLEAN"}
    assert yes_no.for_value(0.5) == {}
    assert ScoreLink("cfg-4", "CATEGORICAL").for_value(1.0) == {}  # a person's to choose


def test_each_score_is_defined_once_and_a_second_run_changes_nothing():
    client = Langfuse()
    assert len(publish_score_configs(client, check=True).made) == len(score_kinds())
    assert client.writes == 0 and client.configs == []  # a check writes nothing
    outcome = publish_score_configs(client)
    assert len(outcome.made) == len(score_kinds()) and not outcome.problems
    held = {config.name: config for config in client.configs}
    assert (held["escalated"].data_type, held["escalated"].min_value) == ("BOOLEAN", None)
    # Langfuse adds True and False to a yes/no definition (read back on Nov 26): they
    # are its own, and no difference from what FRIIS asked for.
    assert [c.label for c in held["escalated"].categories] == ["True", "False"]
    assert (held["confidence"].min_value, held["confidence"].max_value) == (0.0, 1.0)
    assert [(c.label, c.value) for c in held[HUMAN].categories] == [
        ("Right", 1.0),
        ("Partly", 0.5),
        ("Wrong", 0.0),
    ]
    writes = client.writes
    again = publish_score_configs(client)
    assert (again.made, again.problems, again.there) == ([], [], len(score_kinds()))
    assert client.writes == writes
    # What the exporter reads at startup: each score's definition, by the score's name.
    links = config_links(client)
    assert links["confidence"] == ScoreLink(held["confidence"].id, "NUMERIC", 0.0, 1.0)
    assert links["verified"].for_value(1.0)["data_type"] == "BOOLEAN"


def test_a_definition_of_another_type_under_a_score_name_is_a_problem_never_changed():
    """The project holds other work: a score config that is not FRIIS's may carry one of
    its names. A definition's type cannot change in Langfuse, so a person settles it."""
    client = Langfuse()
    client._config(name="confidence", data_type="CATEGORICAL", description="Someone else's")
    client._config(name="latency_ms", data_type="NUMERIC", min_value=0.0, max_value=10.0)
    writes = client.writes
    outcome = publish_score_configs(client, check=True)
    assert outcome.problems == [
        "score config confidence is CATEGORICAL, FRIIS writes NUMERIC; ranges None to None",
        "score config latency_ms ranges 0.0 to 10.0",
    ]
    assert client.writes == writes
    assert len(outcome.made) == len(score_kinds()) - 2


def test_a_definition_that_says_something_older_is_described_again():
    client = Langfuse()
    publish_score_configs(client)
    stale = next(c for c in client.configs if c.name == "escalated")
    stale.description = "An older sentence"
    assert publish_score_configs(client, check=True).made == [
        "description of score config escalated"
    ]
    assert stale.description == "An older sentence"  # a check writes nothing
    publish_score_configs(client)
    assert stale.description == "The question went to a person: a trigger fired"


def test_an_archived_definition_is_not_in_use():
    client = Langfuse()
    publish_score_configs(client)
    next(c for c in client.configs if c.name == "verified").is_archived = True
    assert "verified" not in config_links(client)
    assert publish_score_configs(client, check=True).made == ["score config verified"]


# ---- The dashboard ----------------------------------------------------------------------


def test_every_widget_asks_langfuse_for_something_it_can_answer():
    """A widget is a query over one of Langfuse's metrics views: what it groups by and
    what it measures have to be that view's, or Langfuse refuses the widget."""
    assert len({widget["name"] for widget in WIDGETS}) == len(WIDGETS)
    for widget in WIDGETS:
        dimensions, measures = VIEWS[widget["view"]]
        assert widget["name"].startswith("FRIIS: ") and widget["description"]
        assert set(widget["dimensions"]) <= dimensions, widget["name"]
        assert widget["chart_type"] in CHARTS
        for measure, aggregation in widget["metrics"]:
            assert measure in measures and aggregation in AGGREGATIONS, widget["name"]
        for held in widget["filters"]:
            assert held["column"] in dimensions, widget["name"]
            assert set(held) == {"column", "operator", "type", "value"}


def test_a_widget_shows_friis_and_nothing_else_of_the_project():
    """The project holds other work. A widget keeps to FRIIS by the tag every FRIIS
    trace carries, by the name a question's trace has, or by a score's `code.` or
    `judge.` name, which nothing else writes."""
    from friis.observability.langfuse_trace import APP, GRAPH, trace_name
    from friis.observability.tracing import Span

    # What the widgets filter on is what the exporter writes: its tag, and the name it
    # gives a question's trace.
    asked = Span("http", "t-1", "s-1", None, datetime.now(UTC), attributes={"kind": "question"})
    asked.labels["tags"] = ["route:rag"]
    assert trace_name(asked) == f"{setup.QUESTION} rag" and setup.QUESTION == f"{GRAPH} ·"
    assert setup.APP == APP == "friis"
    for widget in WIDGETS:
        filters = {(f["column"], f["operator"], str(f["value"])) for f in widget["filters"]}
        by_tag = ("tags", "any of", str([APP])) in filters
        by_trace = ("traceName", "starts with", setup.QUESTION) in filters
        by_score = any(
            column == "name" and value in ("code.", "judge.") for column, _, value in filters
        )
        assert by_tag or by_trace or by_score, widget["name"]


def test_the_dashboard_places_each_widget_once_on_a_twelve_column_grid():
    cells: set[tuple[int, int]] = set()
    for widget in WIDGETS:
        x, y, width, height = widget["at"]
        assert 0 <= x and x + width <= 12 and height > 0
        taken = {(column, row) for column in range(x, x + width) for row in range(y, y + height)}
        assert not taken & cells, f"{widget['name']} lies on another widget"
        cells |= taken


def test_the_dashboard_is_made_once_and_left_as_a_person_arranged_it():
    client = Langfuse()
    assert len(publish_dashboard(client, check=True).made) == len(WIDGETS) + 1
    assert client.writes == 0
    outcome = publish_dashboard(client)
    assert outcome.made[-1] == f"dashboard {DASHBOARD}" and len(client.widgets) == len(WIDGETS)
    [board] = client.boards
    by_id = {widget.id: widget for widget in client.widgets}
    placed = {by_id[p.widget_id].name: (p.x, p.y, p.width, p.height) for p in board.placed}
    assert placed == {widget["name"]: widget["at"] for widget in WIDGETS}
    first = client.widgets[0]
    assert first.dimensions == [{"field": "traceName"}]
    assert first.metrics == [{"measure": "count", "agg": "count"}]
    # A second run finds each by its name and makes nothing, whatever a person changed.
    board.placed.pop()
    writes = client.writes
    again = publish_dashboard(client)
    assert again.made == [] and again.there == len(WIDGETS) + 1 and client.writes == writes
    # A widget that was deleted is made again; the dashboard is still a person's.
    client.widgets.pop(0)
    assert publish_dashboard(client).made == [f"widget {WIDGETS[0]['name']}"]


# ---- The queue for a person ---------------------------------------------------------------


def test_an_experiments_items_are_queued_for_a_person_in_their_own_order():
    client = Langfuse(items={"run-7": ["set:GQ-003", "set:GQ-001", "set:GQ-002"]})
    publish_score_configs(client)
    writes = client.writes
    assert publish_review_queue(client, "run-7", check=True).made == [
        f"queue {queue_name('run-7')} (3 items)"
    ]
    assert client.writes == writes and client.queues == []
    outcome = publish_review_queue(client, "run-7")
    assert outcome.made == [f"queue {queue_name('run-7')} (3 items)"] and not outcome.problems
    [queue] = client.queues
    reading = next(c for c in client.configs if c.name == HUMAN)
    assert queue.score_config_ids == [reading.id]  # what the reader marks on each item
    assert queue.items == [
        ("TRACE", "trace-of-set:GQ-001"),
        ("TRACE", "trace-of-set:GQ-002"),
        ("TRACE", "trace-of-set:GQ-003"),
    ]
    # Made once: a reader's work in the queue is never doubled.
    writes = client.writes
    again = publish_review_queue(client, "run-7")
    assert (again.made, again.there) == ([], 1) and client.writes == writes


def test_a_queue_is_not_made_without_its_items_or_without_what_the_reader_marks():
    client = Langfuse(items={"run-7": ["set:GQ-001"]})
    missing = publish_review_queue(client, "run-7")
    assert missing.problems == [f"no score config {HUMAN} in Langfuse: the queue needs it"]
    publish_score_configs(client)
    unknown = publish_review_queue(client, "run-8")
    assert unknown.problems == ["the experiment run-8 has no item in Langfuse"]
    assert client.queues == []


# ---- The command --------------------------------------------------------------------------


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The command with the prompts' and the skills' publishers standing still: each has
    its own tests (test_prompt_publish, test_skills)."""
    from friis.observability import __main__ as command

    client = Langfuse(items={"run-7": ["set:GQ-001", "set:GQ-002"]})
    client.flush = lambda: None  # type: ignore[attr-defined]
    monkeypatch.setattr(command.prompts, "client_from_environment", lambda: client)
    quiet = SimpleNamespace(published=[], labelled=[], problems=[], current=2)
    monkeypatch.setattr(command.prompts, "publish", lambda client, check: quiet)
    monkeypatch.setattr(command.skills, "publish", lambda client, check: quiet)
    return SimpleNamespace(main=command.main, client=client)


def test_the_command_says_what_is_missing_then_makes_it(cli, capsys):
    assert cli.main(["langfuse", "--check", "--review", "run-7"]) == 1 and cli.client.writes == 0
    said = capsys.readouterr().out
    assert "to make: score config confidence" in said
    assert f"to make: dashboard {DASHBOARD}" in said
    assert f"to make: queue {queue_name('run-7')} (2 items)" in said
    assert "4 things already in Langfuse as FRIIS has them" in said
    assert cli.main(["langfuse", "--review", "run-7"]) == 0
    assert f"made: queue {queue_name('run-7')} (2 items)" in capsys.readouterr().out
    assert cli.main(["langfuse", "--check", "--review", "run-7"]) == 0
    everything = 4 + len(score_kinds()) + len(WIDGETS) + 1 + 1
    assert f"{everything} things already in Langfuse" in capsys.readouterr().out


def test_the_command_names_a_problem_and_fails(cli, capsys):
    cli.client._config(name="escalated", data_type="NUMERIC")
    assert cli.main(["langfuse"]) == 1
    assert "PROBLEM  score config escalated is NUMERIC, FRIIS writes BOOLEAN" in (
        capsys.readouterr().err
    )


def test_without_keys_the_command_says_so_and_sends_nothing(monkeypatch, capsys):
    from friis.observability import __main__ as command

    def no_keys() -> None:
        raise RuntimeError("Langfuse keys are not set (LANGFUSE_SECRET_KEY); nothing sent")

    monkeypatch.setattr(command.prompts, "client_from_environment", no_keys)
    assert command.main(["langfuse"]) == 2 and "nothing sent" in capsys.readouterr().err
