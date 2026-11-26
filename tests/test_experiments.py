"""Dataset/trace/score wiring with a fake SDK; never a remote request."""

import asyncio
import sys
from types import SimpleNamespace
from typing import Any

import pytest

from friis.evaluation.experiments import experiment
from friis.evaluation.harness import ItemResult, Observation, RulesSystem, score
from friis.evaluation.items import load_items
from friis.evaluation.repeatability import compare
from friis.settings import REPO_ROOT

ITEMS = load_items(REPO_ROOT / "eval/golden_v1.jsonl")[:2]


class Client:
    def __init__(self):
        self.items = [
            SimpleNamespace(
                id=f"test:{i.metadata.id}",
                input=i.input.model_dump(mode="json"),
                expected_output=i.expected_output.model_dump(mode="json"),
                metadata=i.metadata.model_dump(mode="json"),
            )
            for i in ITEMS
        ]
        self.outputs, self.scores, self.run_scores = [], [], []
        self.flushed = False

    def get_dataset(self, name):
        assert name == "test"
        return SimpleNamespace(items=self.items)

    def run_experiment(self, **kwargs):
        async def run_items():
            semaphore = asyncio.Semaphore(kwargs["max_concurrency"])

            async def one(item):
                async with semaphore:
                    output = await kwargs["task"](item=item)
                    self.outputs.append(output)
                    self.scores.extend(kwargs["evaluators"][0](output=output))

            await asyncio.gather(*(one(item) for item in kwargs["data"]))

        asyncio.run(run_items())
        return SimpleNamespace(
            experiment_url="https://langfuse.test/experiment", experiment_id=kwargs["run_name"]
        )

    def create_score(self, **kwargs):
        self.run_scores.append(kwargs)

    def flush(self):
        self.flushed = True

    def shutdown(self):
        self.flush()


@pytest.mark.anyio
async def test_experiment_runs_on_original_loop_and_only_publishes_measured_scores(monkeypatch):
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(Evaluation=lambda **kw: kw))
    loop = asyncio.get_running_loop()

    class System(RulesSystem):
        async def observe(self, item):
            assert asyncio.get_running_loop() is loop
            return Observation(
                route=item.expected_output.route,
                cost_usd=0.001,
                latency_ms=2,
                answer="private answer",
            )

    client = Client()
    results, url, run_id = await experiment(
        ITEMS, System(), client, "test", "run", budget_usd=0.001
    )
    assert run_id == "run"
    assert len(results) == 2 and results[1].observation.error
    assert client.flushed and url.endswith("experiment")
    assert "private answer" not in str(client.outputs)
    assert all(s["value"] is not None and s["comment"] for s in client.scores)
    by_name = {s["name"]: s["comment"] for s in client.scores}
    # A score says what it checks, which SLO that is, and that code judged it.
    assert by_name["code.route_match"] == (
        "Route as labelled (SLO 15); FRIIS code check; no judge model"
    )
    assert "code.rows_match" not in by_name and not [n for n in by_name if n.startswith("judge.")]


@pytest.mark.anyio
async def test_an_experiment_with_the_judge_publishes_its_scores_under_their_own_name(
    monkeypatch,
):
    """Every evaluator's result is to be read in Langfuse (Nov 26): the judge model's
    scores were in the report only, and an experiment showed the code checks alone."""
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(Evaluation=lambda **kw: kw))

    class System(RulesSystem):
        async def observe(self, item):
            return Observation(route=item.expected_output.route, cost_usd=0.001, answer="an answer")

    class Judge:
        spent = 0.0

        async def __call__(self, item, obs):
            self.spent += 0.0005
            return {
                "faithfulness": 0.75,
                "answer_relevance": 1.0,
                "accuracy": None,  # nothing to be accurate about: never a zero
                "judge_score": 0.75,
            }

    client = Client()
    results, _, _ = await experiment(ITEMS, System(), client, "test", "run", judge=Judge())
    by_name = {s["name"]: s for s in client.scores}
    assert by_name["judge.faithfulness"]["value"] == 0.75
    assert "SLO 1: Faithfulness" in by_name["judge.faithfulness"]["comment"]
    assert "the writer's own model" in by_name["judge.judge_score"]["comment"]
    assert "judge.accuracy" not in by_name and "code.faithfulness" not in by_name
    assert "code.route_match" in by_name and results[0].scores["faithfulness"] == 0.75


@pytest.mark.anyio
async def test_an_experiments_scores_are_held_to_their_definitions_in_langfuse(monkeypatch):
    """Each evaluator's score is written against its score config where there is one
    (the observer's `against`), so Langfuse knows its type and its range."""
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(Evaluation=lambda **kw: kw))

    class System(RulesSystem):
        async def observe(self, item):
            return Observation(route=item.expected_output.route, cost_usd=0.001, latency_ms=2)

    defined = {"code.route_match": "cfg-route", "latency_ms": "cfg-latency"}

    def against(name: str, value: float) -> dict[str, Any]:
        return {"config_id": defined[name], "data_type": "NUMERIC"} if name in defined else {}

    client = Client()
    await experiment(ITEMS, System(), client, "test", "run", against=against)
    held = {s["name"]: s.get("config_id") for s in client.scores}
    assert held["code.route_match"] == "cfg-route" and held["latency_ms"] == "cfg-latency"
    # A score nobody defined is written as it always was.
    others = {name: config for name, config in held.items() if name not in defined}
    assert "llm_cost_usd" in others and set(others.values()) == {None}


@pytest.mark.anyio
async def test_experiment_bridge_allows_the_configured_concurrency(monkeypatch):
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(Evaluation=lambda **kw: kw))
    entered, ready = [], asyncio.Event()

    class System(RulesSystem):
        async def observe(self, item):
            entered.append(item.metadata.id)
            if len(entered) == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), 1)
            return Observation(route=item.expected_output.route)

    results, _, _ = await experiment(ITEMS, System(), Client(), "test", "parallel", concurrency=2)
    assert len(results) == len(entered) == 2


@pytest.mark.anyio
@pytest.mark.parametrize("drift", ["missing", "input", "expected_output", "metadata"])
async def test_dataset_drift_stops_before_any_execution(monkeypatch, drift):
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(Evaluation=lambda **kw: kw))
    client = Client()
    if drift == "missing":
        client.items = []
    else:
        setattr(client.items[0], drift, {})
    with pytest.raises(ValueError, match="push the dataset first"):
        await experiment(ITEMS, RulesSystem(), client, "test", "run")
    assert not client.outputs


def test_repeatability_rejects_missing_errors_and_changed_facts():
    def result(obs: Observation) -> ItemResult:
        return ItemResult(ITEMS[0], obs, score(ITEMS[0], obs))

    first = result(Observation(route="rag", answer="5%", citations=["a", "b"]))
    reordered = result(Observation(route="rag", answer="5%", citations=["b", "a"]))
    assert compare([[first], [first], [reordered]], "offline-stand-in")["rate"] == 1
    variants: list[Any] = [
        [],
        [result(Observation(error="unavailable"))],
    ]
    for variant in variants:
        report = compare([[first], [first], variant], "test")
        assert report["rate"] == 0 and report["incomplete_items"] == [ITEMS[0].metadata.id]
    changed = result(Observation(route="rag", answer="6%", citations=["a", "b"]))
    assert compare([[first], [first], [changed]], "test")["unstable_items"] == [
        ITEMS[0].metadata.id
    ]
    with pytest.raises(ValueError):
        compare([[first]], "test")


def test_command_runs_three_fresh_graph_experiments_and_writes_fact_comparison(
    finance_database, tmp_path, monkeypatch, capsys
):
    import json

    from friis.evaluation import __main__ as cli

    client = Client()
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(Evaluation=lambda **kw: kw))
    # The observer knows Langfuse's definition of one score: that score is held to it.
    defined = {"code.factual_repeatability": {"config_id": "cfg-facts", "data_type": "NUMERIC"}}
    observer = SimpleNamespace(
        client=client,
        start=lambda span: None,
        end=lambda span: None,
        shutdown=client.shutdown,
        against=lambda name, value: defined.get(name, {}),
    )
    monkeypatch.setattr(cli, "observer_from_environment", lambda **_: observer)
    code = cli.main(
        [
            "run",
            "--items",
            "eval/golden_v1.jsonl",
            "--system",
            "graph",
            "--database-url",
            finance_database,
            "--ids",
            "GQ-001,GQ-002",
            "--langfuse-dataset",
            "test",
            "--repeat",
            "3",
            "--out",
            str(tmp_path),
            "--report-name",
            "repeat-test",
            "--concurrency",
            "1",
        ]
    )
    assert code == 0
    assert len(client.outputs) == 6
    report = json.loads((tmp_path / "repeat-test.repeatability.json").read_text())
    assert report["stable_items"] == 2 and report["repetitions"] == 3
    assert len(client.run_scores) == 6 and all(s["value"] == 1.0 for s in client.run_scores)
    held = {s["name"]: s.get("config_id") for s in client.run_scores}
    assert held == {
        "code.factual_repeatability": "cfg-facts",
        "code.exact_answer_repeatability": None,
    }
    assert {s["dataset_run_id"] for s in client.run_scores} == {
        "repeat-test-1",
        "repeat-test-2",
        "repeat-test-3",
    }
    assert "2/2 stable" in capsys.readouterr().out


def test_a_traced_run_without_a_dataset_repeats_and_scores_each_trace(
    finance_database, tmp_path, monkeypatch, capsys
):
    """A run asked to be traced (--trace) is, without being an experiment. On Nov 24
    the final live run asked 360 questions and then crashed before its report: the
    repeat path published to an experiment a plain run does not have."""
    import json

    from friis.evaluation import __main__ as cli

    scored: list[tuple[str, dict[str, Any]]] = []
    client = Client()
    observer = SimpleNamespace(
        client=client,
        start=lambda span: None,
        end=lambda span: None,
        shutdown=client.shutdown,
        score=lambda request_id, scores: scored.append((request_id, scores)),
    )
    monkeypatch.setattr(cli, "observer_from_environment", lambda **_: observer)
    code = cli.main(
        [
            "run",
            "--items",
            "eval/golden_v1.jsonl",
            "--system",
            "graph",
            "--database-url",
            finance_database,
            "--ids",
            "GQ-001,GQ-002",
            "--repeat",
            "3",
            "--out",
            str(tmp_path),
            "--report-name",
            "plain-repeat",
            "--concurrency",
            "1",
            "--trace",
        ]
    )
    assert code == 0
    assert (tmp_path / "plain-repeat.md").exists()  # the report is written
    report = json.loads((tmp_path / "plain-repeat.repeatability.json").read_text())
    assert report["stable_items"] == 2 and report["repetitions"] == 3
    assert not client.outputs and not client.run_scores  # no experiment was touched
    # Each of the 6 traces carries what its run scored it.
    assert len(scored) == 6 and len({request_id for request_id, _ in scored}) == 6
    # Under the names an experiment gives them: who judged, then the check.
    assert all("code.task_success" in scores for _, scores in scored)
    assert not any(name.startswith("eval.") for _, scores in scored for name in scores)
    assert "2/2 stable" in capsys.readouterr().out


def test_a_plain_run_sends_no_trace_unless_asked(finance_database, tmp_path, monkeypatch):
    """One day's measuring left 867 evaluation traces in the trace list, and the
    questions people had asked were lost among them (Nov 26, F84). A run is traced when
    it is asked to be; its report holds every score either way."""
    from friis.evaluation import __main__ as cli

    def refuse(**_: Any) -> None:
        raise AssertionError("an untraced run must not connect to the trace store")

    monkeypatch.setattr(cli, "observer_from_environment", refuse)
    command = ["run", "--items", "eval/golden_v1.jsonl", "--system", "graph"]
    command += ["--database-url", finance_database, "--ids", "GQ-002"]
    command += ["--out", str(tmp_path), "--report-name", "untraced", "--concurrency", "1"]
    assert cli.main(command) == 0
    assert "Task success" in (tmp_path / "untraced.md").read_text()


@pytest.mark.parametrize(
    "extra",
    [
        ["--repeat", "2"],
        ["--repeat", "3"],
        ["--langfuse-dataset", "test"],
    ],
)
def test_command_rejects_an_experiment_or_repetitions_without_fresh_graph_runs(extra):
    from friis.evaluation.__main__ import main

    assert main(["run", "--items", "eval/golden_v1.jsonl", *extra]) == 2
