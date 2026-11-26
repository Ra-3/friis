"""The specialists as skills, and their copy in Langfuse's skill management.

No test reaches Langfuse: a stand-in holds what FRIIS would publish, numbers versions as
Langfuse does and keeps a hash of each file as Langfuse does.
"""

from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from friis.agents.budgets import load_budgets
from friis.orchestration.plan import SPECIALISTS, STEP_AGENT
from friis.prompts import load_prompts
from friis.skills import MAX_DESCRIPTION, MAX_NAME, NAME, all_skills, described, skill_name
from friis.skills.publish import LIVE, NEWEST, digest, in_use, publish


def front(skill_md: str) -> dict[str, Any]:
    _, header, _ = skill_md.split("---\n", 2)
    loaded: dict[str, Any] = yaml.safe_load(header)
    return loaded


def test_every_specialist_the_planner_can_choose_is_one_skill():
    skills = all_skills()
    assert sorted(skills) == sorted(skill_name(s) for s in SPECIALISTS)
    assert sorted(skills) == [
        "friis-compliance-validation",
        "friis-document-retrieval",
        "friis-portfolio-analytics",
        "friis-risk-assessment",
    ]


def test_a_skill_keeps_to_langfuses_rules_for_a_skill():
    """Its name, its description and its files as Langfuse's documentation limits them."""
    for name, files in all_skills().items():
        header = front(files["SKILL.md"])
        assert header["name"] == name and NAME.match(name) and len(name) <= MAX_NAME
        assert 1 <= len(header["description"]) <= MAX_DESCRIPTION
        assert len(files) <= 200 and sum(len(c.encode()) for c in files.values()) < 1_000_000
        for path in files:
            assert not path.startswith("/") and ".." not in path and "\\" not in path
            assert path.rsplit(".", 1)[-1] in ("md", "yaml")  # text files only


def test_a_skill_says_what_the_planner_is_told_and_what_the_agent_may_use():
    """Nothing is written twice: the description is the planner prompt's own sentence,
    and the tools, prompts and limits are the agent's in config/agents.yaml."""
    budgets, prompts = load_budgets(), load_prompts()
    told = described(prompts["a2_intent_classifier"])
    assert told["document_retrieval"].startswith("Finds what the policy documents say")
    for specialist, (node, short) in SPECIALISTS.items():
        files = all_skills()[skill_name(specialist)]
        header, text = front(files["SKILL.md"]), files["SKILL.md"]
        budget = budgets.agents[STEP_AGENT[node]]
        assert header["description"].startswith(told[specialist])
        assert (header["agent"], header["specialist"]) == (short, specialist)
        assert header["allowed-tools"] == budget.tools
        assert {f"tools/{tool}.md" for tool in budget.tools} <= set(files)
        assert f"Model calls: at most {budget.max_llm_calls}." in text
        own = [p for p in prompts.values() if p.agent == STEP_AGENT[node]]
        for prompt in own:
            assert f"`{prompt.key}`" in text and f"prompts/{prompt.key}.yaml" in files


def test_a_planner_prompt_that_stops_describing_a_specialist_is_an_error():
    planner = load_prompts()["a2_intent_classifier"]
    silent = planner.model_copy(
        update={"system": planner.system.replace("- risk_assessment:", "- risk:")}
    )
    with pytest.raises(ValueError, match="does not describe the specialist risk_assessment"):
        described(silent)


# ---- The copy in Langfuse -----------------------------------------------------------------


class NotFound(Exception):
    status_code = 404


class Langfuse:
    """What the publisher uses of the client's skills API."""

    def __init__(self) -> None:
        self.held: dict[str, list[dict[str, Any]]] = {}
        self.writes = 0
        skills = SimpleNamespace(
            get=self._get,
            create_version=self._create,
            set_labels=self._label,
            update=self._tag,
        )
        self.api = SimpleNamespace(unstable=SimpleNamespace(skills=skills))

    def _shown(self, version: dict[str, Any]) -> Any:
        files = [SimpleNamespace(path=p, sha256hash=digest(c)) for p, c in version["files"].items()]
        return SimpleNamespace(version=version["version"], labels=version["labels"], files=files)

    def _get(self, name: str, *, label: str | None = None, version: int | None = None) -> Any:
        for held in self.held.get(name, []):
            if (label and label in held["labels"]) or held["version"] == version:
                return self._shown(held)
        raise NotFound(name)

    def _create(self, *, files: list[Any], commit_message: str) -> Any:
        content = {f.path: f.content for f in files}
        name = yaml.safe_load(content["SKILL.md"].split("---\n", 2)[1])["name"]
        versions = self.held.setdefault(name, [])
        for held in versions:
            held["labels"] = [label for label in held["labels"] if label != NEWEST]
        versions.append({"version": len(versions) + 1, "labels": [NEWEST], "files": content})
        self.writes += 1
        return self._shown(versions[-1])

    def _label(self, name: str, version: int, *, labels: list[str]) -> None:
        self.writes += 1
        for held in self.held[name]:
            kept = [label for label in held["labels"] if label not in labels]
            # The newest keeps `latest`, which Langfuse manages itself.
            held["labels"] = kept + (list(labels) if held["version"] == version else [])

    def _tag(self, name: str, *, tags: list[str]) -> None:
        self.writes += 1


def test_each_skill_is_published_once_and_marked_as_the_one_in_use():
    client, skills = Langfuse(), all_skills()
    outcome = publish(client, skills)
    assert outcome.published == [f"{name} v1" for name in sorted(skills)] and outcome.current == 0
    for name, files in skills.items():
        [version] = client.held[name]
        assert version["files"] == files and set(version["labels"]) == {NEWEST, LIVE}
    writes = client.writes
    again = publish(client, skills)
    assert again.to_do == 0 and again.current == 4 and client.writes == writes


def test_a_changed_skill_becomes_a_new_version_and_the_label_moves_to_it():
    client, skills = Langfuse(), all_skills()
    publish(client, skills)
    name = "friis-risk-assessment"
    changed = skills | {name: skills[name] | {"SKILL.md": skills[name]["SKILL.md"] + "\nMore.\n"}}
    outcome = publish(client, changed)
    assert outcome.published == [f"{name} v2"] and outcome.current == 3
    first, second = client.held[name]
    assert LIVE not in first["labels"] and set(second["labels"]) == {NEWEST, LIVE}


def test_a_check_says_what_is_missing_and_writes_nothing():
    client = Langfuse()
    outcome = publish(client, all_skills(), check=True)
    assert len(outcome.published) == 4 and client.writes == 0 and client.held == {}


def test_a_trace_links_only_to_a_published_version_that_is_the_running_code():
    client, skills = Langfuse(), all_skills()
    assert in_use(client, skills) == {}  # nothing published: nothing to link to
    publish(client, skills)
    assert in_use(client, skills) == dict.fromkeys(skills, 1)
    # The code moved on and nobody published: that skill links to nothing, never to an
    # older text.
    name = "friis-document-retrieval"
    newer = skills | {name: skills[name] | {"SKILL.md": skills[name]["SKILL.md"] + "\nNew.\n"}}
    assert name not in in_use(client, newer) and len(in_use(client, newer)) == 3


def test_the_command_checks_then_publishes(monkeypatch, capsys):
    from friis.skills import __main__ as cli

    client = Langfuse()
    client.flush = lambda: None  # type: ignore[attr-defined]
    monkeypatch.setattr(cli, "client_from_environment", lambda: client)
    assert cli.main(["publish", "--check"]) == 1 and client.writes == 0
    assert "to publish: friis-document-retrieval v1" in capsys.readouterr().out
    assert cli.main(["publish"]) == 0
    assert "published: friis-risk-assessment v1" in capsys.readouterr().out
    assert cli.main(["publish", "--check"]) == 0


def test_without_keys_the_command_says_so_and_sends_nothing(monkeypatch, capsys):
    from friis.skills import __main__ as cli

    def no_keys() -> None:
        raise RuntimeError("Langfuse keys are not set (LANGFUSE_SECRET_KEY); nothing sent")

    monkeypatch.setattr(cli, "client_from_environment", no_keys)
    assert cli.main(["publish"]) == 2 and "nothing sent" in capsys.readouterr().err
