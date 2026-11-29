"""Design rule: every LLM call has a versioned prompt that fits its agent's budget."""

import json
import re

import pytest

from friis.agents.budgets import AgentBudget, load_budgets
from friis.orchestration.graph import INTENT_ROUTE
from friis.orchestration.plan import SPECIALISTS, complete, route_of
from friis.prompts import load_prompts
from friis.schemas import Route

DATA_VARIABLES = {
    "question",
    "evidence",
    "tool_results",
    "draft",
    "clauses",
    "templates",
    "code_checks",
    "summary",
    "critique",
}


def every_agent() -> dict[str, AgentBudget]:
    """The eight of a question, and the one that screens an upload (ADR-019)."""
    budgets = load_budgets()
    return budgets.agents | budgets.upload_agents


def test_every_llm_agent_has_a_prompt():
    llm_agents = {name for name, a in every_agent().items() if a.max_llm_calls}
    assert llm_agents == {p.agent for p in load_prompts().values()}


def test_prompts_fit_their_agents_budget_and_tier():
    agents = every_agent()
    for p in load_prompts().values():
        assert p.model_tier == agents[p.agent].model_tier, p.key
        assert p.max_output_tokens <= agents[p.agent].max_output_tokens, p.key


def test_decoding_is_set_by_the_client_not_the_prompt_files():
    """gpt-5-mini accepts only its default temperature (CR-13): no prompt sets one."""
    assert all("temperature" not in p.model_dump() for p in load_prompts().values())


def test_untrusted_text_is_fenced_in_tags():
    # Prompt-injection defence (risk R8): user and retrieved text sit inside tags.
    for p in load_prompts().values():
        for var in DATA_VARIABLES & set(p.variables):
            assert re.search(rf"<(\w+)>\s*\{{{var}\}}\s*</\1>", p.user_template), (p.key, var)


def test_the_planners_examples_cover_every_plan_and_every_intent():
    """One worked example for each intent, and between them every set of specialists
    the supervisor can run: each route, and an action request, which has none."""
    replies = [json.loads(e.output) for e in load_prompts()["a2_intent_classifier"].examples]
    routes = {
        Route.ESCALATION
        if r["intent"] == "action_request"
        else route_of(complete(r["specialists"]))
        for r in replies
    }
    assert routes == {Route.RAG, Route.SQL, Route.HYBRID, Route.MULTI_AGENT, Route.ESCALATION}
    assert {r["intent"] for r in replies} == set(INTENT_ROUTE)
    # An example names its whole plan: the model is shown nothing code would have to add.
    assert all(set(r["specialists"]) == complete(r["specialists"]) for r in replies)


def test_the_planners_schema_lists_exactly_the_specialists_and_intents_the_graph_knows():
    schema = load_prompts()["a2_intent_classifier"].json_schema
    assert schema is not None
    assert schema["properties"]["specialists"]["items"]["enum"] == list(SPECIALISTS)
    assert set(schema["properties"]["intent"]["enum"]) == set(INTENT_ROUTE)


def test_render_requires_exactly_the_declared_variables():
    prompt = load_prompts()["a3_query_rewriter"]
    assert "risk tier" in prompt.render(question="risk tier for 78?", first_query="risk tier")
    with pytest.raises(ValueError):
        prompt.render(question="only one")
