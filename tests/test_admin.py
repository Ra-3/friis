"""The Admin page's reads (GET /api/v1/admin/configuration and /data).

Both are held to the objects the service runs on: the budgets, the pinned prompts, the
tool registry, the plan and the routes' own dependencies. So the page cannot say
something the service does not do. No test reaches a model or Langfuse.
"""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from friis import admin_view
from friis.admin_view import REFERENCE_TABLES
from friis.agents.budgets import load_budgets
from friis.api.app import create_app
from friis.db import migrate
from friis.orchestration import compose, graph
from friis.orchestration.graph import PROMPTS_CALLED
from friis.orchestration.plan import STEP_AGENT
from friis.prompts import load_prompts
from friis.retrieval import screening
from friis.settings import Settings
from friis.tools import TOOLS

V1 = "/api/v1"
REVIEWER = {"X-FRIIS-Role": "risk_manager"}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None))) as c:
        yield c


def test_the_admin_page_is_for_reviewers_only(client):
    for path in ("/admin/configuration", "/admin/data"):
        refused = client.get(f"{V1}{path}", headers={"X-FRIIS-Role": "portfolio_manager"})
        assert refused.status_code == 403, path
        assert client.get(f"{V1}{path}").status_code == 403, path  # no role is the least


def test_the_configuration_is_what_the_service_runs_on(client):
    found = client.get(f"{V1}/admin/configuration", headers=REVIEWER).json()
    budgets, prompts = load_budgets(), load_prompts()

    # The eight agents, each with its own budget, its steps and its tools.
    agents = {agent["id"]: agent for agent in found["agents"]}
    assert list(agents) == list(budgets.agents)
    for agent, card in agents.items():
        budget = budgets.agents[agent]
        assert card["tools"] == budget.tools and card["max_llm_calls"] == budget.max_llm_calls
        assert card["steps"] == [s for s, owner in STEP_AGENT.items() if owner == agent]
    assert [a["short"] for a in found["agents"]] == [f"A{n}" for n in range(1, 9)]
    assert agents["a2_intent_classifier"]["name"] == "Intent classifier"
    assert agents["a1_supervisor"]["steps"] == ["plan", "draft", "summarise"]
    assert agents["a5_risk_assessment"]["max_llm_calls"] == 0  # code, never the model

    # The ninth works on an upload, not on a question (ADR-019): the same card, listed apart.
    [screener] = found["upload_agents"]
    mine = budgets.upload_agents["a9_document_screener"]
    assert (screener["id"], screener["short"], screener["name"]) == (
        "a9_document_screener",
        "A9",
        "Document screener",
    )
    assert screener["tools"] == mine.tools and screener["max_llm_calls"] == mine.max_llm_calls
    assert screener["steps"] == ["screen_upload"]
    assert screener["prompts"] == ["a9_document_screener.v1"]

    # The graph's switches and its plan, as config/agents.yaml and plan.py have them.
    said = found["graph"]
    assert said["answer_writer"] == budgets.graph.answer_writer
    assert said["execution"] == budgets.graph.execution
    assert said["max_llm_calls"] == budgets.graph.max_llm_calls
    assert said["timeout_s"]["hard_stop"] == budgets.graph.timeout_s.hard_stop
    assert said["stages"] == [["A3", "A4"], ["A5", "A6"]]
    assert said["routes"] == {
        "rag": ["A3"],
        "sql": ["A4", "A5"],
        "hybrid": ["A3", "A4", "A5"],
        "multi_agent": ["A3", "A4", "A5", "A6"],
        "escalation": [],
    }

    # The prompts pinned, and the tools registered with who may call each.
    pinned = {prompt["id"]: prompt for prompt in found["prompts"]}
    assert {key: card["version"] for key, card in pinned.items()} == {
        key: prompt.version for key, prompt in prompts.items()
    }
    assert pinned["a2_intent_classifier"]["called"] == PROMPTS_CALLED["a2_intent_classifier"]
    assert pinned["a6_compliance_check"]["called"] is None  # written, and A6 runs as code
    assert {tool["name"] for tool in found["tools"]} == set(TOOLS)
    tools = {tool["name"]: tool["used_by"] for tool in found["tools"]}
    assert tools["hybrid_search"] == ["A3", "A6"] and tools["sql_query"] == ["A4"]
    assert tools["redact_text"] == ["A9"] and tools["corpus_relevance"] == ["A9"]
    assert pinned["a9_document_screener"]["called"] == screening.CALLED

    # The targets the evaluation and the dashboard read.
    targets = {slo["name"]: slo["target"] for slo in found["slos"]}
    assert targets["Task success rate"] == 0.9
    assert targets["P95 latency"] == {"single_route": 3.0, "multi_agent": 6.0}

    roles = {role["role"]: role["reviewer"] for role in found["roles"]}
    assert roles == {
        "portfolio_manager": False,
        "risk_manager": True,
        "compliance_officer": True,
        "cio": True,
    }


def test_the_service_facts_name_where_things_are_and_never_a_secret(client, monkeypatch):
    found = client.get(f"{V1}/admin/configuration", headers=REVIEWER)
    service = found.json()["service"]
    assert service["name"] == "friis" and service["auth_mode"] == "header"
    # Tests run with no model key, no database and no Langfuse.
    assert service["llm"] == "offline stand-in" and service["embedding_model"] == "hashing-stand-in"
    assert service["database"] is None and service["search_index"] is None
    assert service["tracing"] == "log only" and service["trace_content"] is False
    assert "started_at" in service

    # With a key in the environment the page says which service answers, not the key.
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example-resource.openai.azure.com")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "not-a-real-key-0123456789")
    with TestClient(create_app(Settings(_env_file=None))) as keyed:
        said = keyed.get(f"{V1}/admin/configuration", headers=REVIEWER)
    assert said.json()["service"]["llm"] == "Azure OpenAI"
    assert said.json()["service"]["embedding_model"] == "text-embedding-3-small"
    assert "not-a-real-key" not in said.text and "example-resource" not in said.text


def test_without_a_database_the_data_view_says_so(client):
    found = client.get(f"{V1}/admin/data", headers=REVIEWER).json()
    assert found["database"] is None and found["corpus"] is None and found["migrations"] is None
    assert found["tables"] == {} and found["tickets"] == {} and found["users"] == 0


def test_the_data_view_counts_what_the_database_holds(finance_database: str):
    settings = Settings(_env_file=None, ticket_store="postgres", database_url=finance_database)
    with TestClient(create_app(settings)) as api:
        asked = api.post(
            f"{V1}/queries",
            json={"question": "Proceed with investment despite escalation_flag = TRUE."},
            headers=REVIEWER,
        )
        assert asked.json()["escalation"]["required"]
        found = api.get(f"{V1}/admin/data", headers=REVIEWER).json()
    assert found["database"].startswith("primary: ")
    assert found["migrations"]["applied"] == found["migrations"]["on_disk"] >= 6
    assert found["dataset"]["version"] == "finance-v2"
    # The corpus, document by document: seven PDFs, 374 chunks.
    corpus = found["corpus"]
    assert corpus["chunks"] == 374 == sum(d["chunks"] for d in corpus["documents"])
    assert [d["doc_id"] for d in corpus["documents"]] == [f"FRIIS-DOC-00{n}" for n in range(1, 8)]
    assert corpus["version"].startswith("corpus-")
    assert list(found["tables"]) == list(REFERENCE_TABLES)
    assert found["tables"]["portfolios"] == 24 and found["tables"]["assets"] == 26
    assert found["tickets"].get("pending", 0) >= 1  # the override request just asked
    assert found["audit_rows"] >= 1


def test_the_data_view_counts_the_tables_a_dataset_fills():
    """The page lists the reference tables in its own order. They are the same tables
    `python -m friis.db load-data` replaces, so a table added there is counted here."""
    assert sorted(REFERENCE_TABLES) == sorted(migrate.REFERENCE_TABLES)
    # Each name reaches the statement as a quoted identifier, never as pasted text.
    said = admin_view._OVERVIEW.as_string()
    for table in REFERENCE_TABLES:
        assert f'(SELECT count(*) FROM "{table}") AS "{table}"' in said
    assert "'{}'::jsonb" in said  # the empty object survives the statement's own braces


def test_every_prompt_the_graph_calls_is_listed_with_when():
    """The Admin page says when each prompt is called. The table that says so is held
    to the graph's own calls, so a new call cannot go unlisted."""
    source = Path(graph.__file__).read_text(encoding="utf-8")
    asked = set(re.findall(r'_ask\(\s*"(a\d_\w+)"', source))
    asked |= set(
        re.findall(r'load_prompts\(\)\["(a\d_\w+)"\]', Path(compose.__file__).read_text("utf-8"))
    )
    assert asked == set(PROMPTS_CALLED)
    assert set(PROMPTS_CALLED) <= set(load_prompts())
