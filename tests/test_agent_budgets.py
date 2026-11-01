"""Design rule: every agent runs under hard caps, and the caps add up."""

from friis.agents.budgets import load_budgets

AGENTS = [
    "a1_supervisor",
    "a2_intent_classifier",
    "a3_document_retrieval",
    "a4_portfolio_analytics",
    "a5_risk_assessment",
    "a6_compliance_validator",
    "a7_escalation_manager",
    "a8_answer_verifier",
]


def test_all_eight_agents_have_a_budget():
    assert list(load_budgets().agents) == AGENTS


def test_agent_llm_calls_fit_inside_the_per_query_cap():
    budgets = load_budgets()
    assert sum(a.max_llm_calls for a in budgets.agents.values()) <= budgets.graph.max_llm_calls


def test_deterministic_agents_never_call_an_llm():
    for agent in load_budgets().agents.values():
        if agent.model_tier == "none":
            assert agent.max_llm_calls == 0
            assert agent.max_input_tokens == agent.max_output_tokens == 0


def test_maker_and_checker_each_get_exactly_one_retry():
    budgets = load_budgets()
    retries = budgets.graph.reflection_retries
    assert retries == 1
    assert budgets.agents["a1_supervisor"].max_llm_calls == 1 + retries  # draft + redraft
    assert budgets.agents["a8_answer_verifier"].max_llm_calls == 1 + retries  # verify each


def test_each_graph_node_belongs_to_exactly_one_agent():
    nodes = [n for a in load_budgets().agents.values() for n in a.nodes]
    assert len(nodes) == len(set(nodes))


def test_step_timeouts_fit_the_multi_agent_latency_target():
    budgets = load_budgets()
    assert budgets.agents["a1_supervisor"].timeout_s < budgets.graph.timeout_s.multi_agent
    assert budgets.graph.timeout_s.single_route < budgets.graph.timeout_s.multi_agent
