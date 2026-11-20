"""Design rule: every LLM call has a versioned prompt that fits its agent's budget."""

import re

import pytest

from friis.agents.budgets import load_budgets
from friis.prompts import load_prompts

DATA_VARIABLES = {
    "question",
    "evidence",
    "tool_results",
    "draft",
    "clauses",
    "templates",
    "code_checks",
}


def test_every_llm_agent_has_a_prompt():
    llm_agents = {name for name, a in load_budgets().agents.items() if a.max_llm_calls}
    assert llm_agents == {p.agent for p in load_prompts().values()}


def test_prompts_fit_their_agents_budget_and_tier():
    agents = load_budgets().agents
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


def test_classifier_examples_cover_every_route():
    examples = load_prompts()["a2_intent_classifier"].examples
    routes = {re.search(r'"route": "(\w+)"', e.output).group(1) for e in examples}
    assert routes == {"rag", "sql", "hybrid", "multi_agent", "escalation"}


def test_render_requires_exactly_the_declared_variables():
    prompt = load_prompts()["a3_query_rewriter"]
    assert "risk tier" in prompt.render(question="risk tier for 78?", first_query="risk tier")
    with pytest.raises(ValueError):
        prompt.render(question="only one")
