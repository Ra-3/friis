"""The prompt files' copy in Langfuse's prompt management (friis.prompts.publish).

No test reaches Langfuse: a stand-in holds what FRIIS would publish.
"""

from types import SimpleNamespace
from typing import Any

from friis.prompts import PromptTemplate, load_prompts, pinned_versions
from friis.prompts.publish import LIVE, as_published, every_version, publish


class Langfuse:
    """What the publisher uses of the client: versions by prompt, numbered as Langfuse
    numbers them, 1, 2, 3."""

    def __init__(self) -> None:
        self.held: dict[str, list[dict[str, Any]]] = {}
        self.writes = 0
        self.api = SimpleNamespace(prompts=SimpleNamespace(list=self._list, get=self._get))

    def _list(self, *, name: str) -> Any:
        versions = list(range(1, len(self.held.get(name, [])) + 1))
        entries = [SimpleNamespace(name=name, versions=versions)] if versions else []
        return SimpleNamespace(data=entries)

    def _get(self, *, prompt_name: str, version: int) -> Any:
        return SimpleNamespace(**self.held[prompt_name][version - 1])

    def create_prompt(self, *, name: str, labels: list[str], **copy: Any) -> None:
        self.writes += 1
        self.held.setdefault(name, []).append({"labels": list(labels), **copy})

    def update_prompt(self, *, name: str, version: int, new_labels: list[str]) -> None:
        self.writes += 1
        for number, held in enumerate(self.held[name], start=1):
            held["labels"] = [label for label in held["labels"] if label not in new_labels]
            if number == version:
                held["labels"] += new_labels


def test_every_version_of_every_prompt_is_published_under_its_own_number():
    client, prompts, pins = Langfuse(), every_version(), pinned_versions()
    outcome = publish(client, prompts, pins)
    assert outcome.problems == [] and outcome.current == 0
    assert len(outcome.published) == sum(len(v) for v in prompts.values()) == client.writes
    # Old versions too: a trace made by version 3 still links to version 3.
    assert len(client.held["a2_intent_classifier"]) == pins["a2_intent_classifier"] == 5
    for name, versions in prompts.items():
        for number, (prompt, held) in enumerate(zip(versions, client.held[name], strict=True), 1):
            assert prompt.version == number and held["config"]["file"] == f"{prompt.key}.yaml"
            live = pins.get(name, versions[-1].version)
            assert held["labels"] == ([LIVE] if number == live else [])
    assert "eval_judge" in client.held  # the judge's prompt, which runs in evaluations


def test_publishing_again_changes_nothing():
    client, prompts, pins = Langfuse(), every_version(), pinned_versions()
    publish(client, prompts, pins)
    writes = client.writes
    again = publish(client, prompts, pins)
    assert again.to_do == 0 and again.problems == [] and client.writes == writes
    assert again.current == sum(len(v) for v in prompts.values())


def test_a_check_says_what_is_missing_and_writes_nothing():
    client = Langfuse()
    outcome = publish(client, every_version(), pinned_versions(), check=True)
    assert outcome.to_do > 0 and client.writes == 0 and client.held == {}


def test_a_copy_that_is_no_longer_its_file_is_a_problem_and_nothing_is_overwritten():
    client, prompts, pins = Langfuse(), every_version(), pinned_versions()
    publish(client, prompts, pins)
    edited = prompts["a3_query_rewriter"][0].model_copy(update={"system": "Another instruction."})
    writes = client.writes
    outcome = publish(client, prompts | {"a3_query_rewriter": [edited]}, pins)
    assert outcome.problems == ["a3_query_rewriter.v1: Langfuse's version 1 is not this file"]
    assert client.writes == writes


def test_a_version_that_cannot_get_its_own_number_is_a_problem():
    """Langfuse numbers versions itself: file v2 published into an empty prompt would
    become version 1, and every trace would link to the wrong text."""
    client, prompts = Langfuse(), every_version()
    second_only = {"a8_answer_verifier": prompts["a8_answer_verifier"][1:]}
    outcome = publish(client, second_only, {"a8_answer_verifier": 2})
    assert outcome.problems == ["a8_answer_verifier.v2: Langfuse would number it 1, not 2"]
    assert client.writes == 0


def test_the_live_label_follows_the_pin():
    client, prompts = Langfuse(), every_version()
    writer = {"a1_answer_writer": prompts["a1_answer_writer"]}
    publish(client, writer, {"a1_answer_writer": 2})
    assert [v["labels"] for v in client.held["a1_answer_writer"]] == [[], [LIVE], []]
    moved = publish(client, writer, {"a1_answer_writer": 3})
    assert moved.labelled == ["a1_answer_writer.v3"] and moved.published == []
    assert [v["labels"] for v in client.held["a1_answer_writer"]] == [[], [], [LIVE]]


def test_the_copy_is_what_the_model_is_given_with_langfuses_placeholders():
    from friis.llm.client import instructions

    prompt = load_prompts()["a3_query_rewriter"]
    copy = as_published(prompt)
    system, user = copy["prompt"]
    assert system == {"role": "system", "content": instructions(prompt)}
    assert "{{question}}" in user["content"] and "{{first_query}}" in user["content"]
    assert "{question}" not in user["content"].replace("{{question}}", "")
    assert copy["type"] == "chat" and copy["name"] == "a3_query_rewriter"
    assert copy["config"]["agent"] == "a3_document_retrieval"


def test_a_literal_brace_in_a_template_stays_one_brace():
    prompt = PromptTemplate(
        id="demo",
        version=1,
        agent="a1_supervisor",
        technique="none",
        model_tier="router",
        max_output_tokens=10,
        variables=["question"],
        system="Reply.",
        user_template='Return {{"route": "..."}} for {question}',
        output_schema={"route": "a route"},
    )
    assert as_published(prompt)["prompt"][1]["content"] == (
        'Return {"route": "..."} for {{question}}'
    )


def test_the_command_checks_then_publishes_and_says_what_it_did(monkeypatch, capsys):
    from friis.prompts import __main__ as cli

    client = Langfuse()
    client.flush = lambda: None  # type: ignore[attr-defined]
    monkeypatch.setattr(cli, "client_from_environment", lambda: client)
    # A check with something missing writes nothing and fails, so CI can gate on it.
    assert cli.main(["publish", "--check"]) == 1 and client.writes == 0
    assert "to publish: a2_intent_classifier.v5" in capsys.readouterr().out
    assert cli.main(["publish"]) == 0 and client.writes > 0
    said = capsys.readouterr().out
    assert "published: eval_judge.v1" in said and "0 versions already in Langfuse" in said
    assert cli.main(["publish", "--check"]) == 0  # nothing left to do


def test_without_keys_the_command_says_so_and_sends_nothing(monkeypatch, capsys):
    from friis.prompts import __main__ as cli

    def no_keys() -> None:
        raise RuntimeError("Langfuse keys are not set (LANGFUSE_SECRET_KEY); nothing sent")

    monkeypatch.setattr(cli, "client_from_environment", no_keys)
    assert cli.main(["publish"]) == 2
    assert "nothing sent" in capsys.readouterr().err
