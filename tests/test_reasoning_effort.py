"""The reasoning effort an asker may raise for one question (QueryRequest.reasoning).

Two sides, each minimal, low or medium: the orchestrator (A1's summary, A8's check of
it) and the specialists (A3's rewrite, A4's query). The planner, A2, is on neither: it is
always asked at minimal (D23). The default is minimal, what every SLO was measured with,
and a run at the default sends exactly what it sent before. More effort gets more output
tokens and more time, and the answer says it was raised.
"""

import json
from collections.abc import Iterator
from typing import Any, get_args

import httpx
import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.escalation.repository import InMemoryEscalationRepository
from friis.llm.client import LLMReply, client_from_environment
from friis.llm.usage import DEFAULT_EFFORT, EFFORTS, MORE_OUTPUT_TOKENS, MORE_TIME, Usage
from friis.orchestration.graph import (
    PLANNER,
    SPECIALIST_AGENTS,
    GraphDeps,
    build_graph,
    effort_of,
    initial_state,
)
from friis.prompts import PromptTemplate, load_prompts
from friis.schemas import Effort, QueryRequest, Reasoning
from friis.services.query_service import _more_time

V1 = "/api/v1"
ANALYST = {"X-FRIIS-Role": "portfolio_manager"}
POLICY = "What is the maximum drawdown allowed for a Medium-risk portfolio?"


def test_the_levels_are_one_list_with_an_allowance_for_each():
    assert set(get_args(Effort)) == set(EFFORTS) == set(MORE_OUTPUT_TOKENS) == set(MORE_TIME)
    assert DEFAULT_EFFORT == "minimal" and Reasoning() == Reasoning(
        orchestrator="minimal", specialists="minimal"
    )
    # The default changes nothing; each step up allows more of both.
    assert (MORE_OUTPUT_TOKENS["minimal"], MORE_TIME["minimal"]) == (0, 1.0)
    assert MORE_OUTPUT_TOKENS["low"] < MORE_OUTPUT_TOKENS["medium"]
    assert MORE_TIME["low"] < MORE_TIME["medium"]
    assert "high" not in EFFORTS  # it does not fit a run's hard stop


def test_each_agent_is_on_one_side_of_a_run():
    raised = Usage(reasoning={"orchestrator": "medium", "specialists": "low"})
    assert SPECIALIST_AGENTS == {
        "a3_document_retrieval",
        "a4_portfolio_analytics",
        "a5_risk_assessment",
        "a6_compliance_validator",
    }
    assert {
        agent: effort_of(raised, agent) for agent in sorted(SPECIALIST_AGENTS)
    } == dict.fromkeys(sorted(SPECIALIST_AGENTS), "low")
    for agent in ("a1_supervisor", "a8_answer_verifier"):
        assert effort_of(raised, agent) == "medium"
    assert effort_of(Usage(), "a1_supervisor") == "minimal"  # nothing set: the default
    # The planner is on no side (the owner's decision D23): it is always asked at minimal,
    # so a slider cannot change how a question is read.
    assert PLANNER == "a2_intent_classifier" and PLANNER not in SPECIALIST_AGENTS
    assert effort_of(raised, PLANNER) == "minimal"


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    """The body of every request the model client makes, answered by a stand-in."""
    bodies: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        text = json.dumps({"intent": "explicit_lookup", "specialists": ["portfolio_analytics"]})
        return httpx.Response(
            200,
            json={
                "output": [{"content": [{"text": text}]}],
                "usage": {"input_tokens": 200, "output_tokens": 30},
            },
        )

    transport = httpx.MockTransport(answer)
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw))
    for name in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    yield bodies


@pytest.mark.anyio
async def test_the_model_is_sent_the_effort_and_room_for_its_reasoning(sent):
    prompt = load_prompts()["a2_intent_classifier"]
    values = {"question": "Show assets with risk_score above 70.", "user_role": "cio"}
    client = client_from_environment("gpt-5-mini-2025-08-07")
    await client.complete(prompt, values | {"rule_hints": "none"}, usage=Usage())
    await client.complete(prompt, values | {"rule_hints": "none"}, usage=Usage(), effort="low")
    default, raised = sent
    assert default["reasoning"] == {"effort": "minimal"}
    assert default["max_output_tokens"] == prompt.max_output_tokens
    assert raised["reasoning"] == {"effort": "low"}
    # Reasoning tokens are billed as output: without room for them the reply is cut off.
    assert raised["max_output_tokens"] == prompt.max_output_tokens + MORE_OUTPUT_TOKENS["low"]


class Heard:
    """A model stand-in that records the effort each prompt was asked with. A call at
    the default carries no `effort` at all, as every call did before the setting."""

    model = "gpt-5-mini-2025-08-07"
    can_write = True

    def __init__(self) -> None:
        self.efforts: dict[str, str | None] = {}

    async def complete(
        self,
        prompt: PromptTemplate,
        values: dict[str, str],
        usage: Usage | None = None,
        **more: Any,
    ) -> LLMReply:
        self.efforts[prompt.id] = more.get("effort")
        (usage or Usage()).record(self.model, 900, 60)
        return LLMReply(
            {"intent": "policy_interpretation", "specialists": ["document_retrieval"]},
            self.model,
            900,
            60,
            5.0,
        )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "reasoning",
    [{}, {"orchestrator": "low"}, {"orchestrator": "medium", "specialists": "medium"}],
)
async def test_the_planner_is_asked_at_minimal_whatever_the_asker_sets(reasoning):
    """The plan is made at the effort every SLO was measured with (D23): on Nov 27 a
    raised effort read one question of four as another use case. A call at the default
    carries no effort at all, so the planner's request is what it always was."""
    llm = Heard()
    planner = build_graph(
        GraphDeps(llm=llm, escalations=InMemoryEscalationRepository(), pool=None, retriever=None),
        plan_only=True,
    )
    usage = Usage(reasoning=reasoning)
    await planner.ainvoke(initial_state(POLICY, "cio", "r-1", None, usage))
    assert llm.efforts == {"a2_intent_classifier": None}


def test_a_raised_question_gets_more_time_by_its_higher_side():
    def asked(**reasoning: str) -> QueryRequest:
        return QueryRequest(question=POLICY, reasoning=Reasoning(**reasoning))  # type: ignore[arg-type]

    assert _more_time(asked()) == 1.0  # the default: the hard stop itself
    assert _more_time(asked(orchestrator="low")) == MORE_TIME["low"]
    assert _more_time(asked(orchestrator="low", specialists="medium")) == MORE_TIME["medium"]


def test_an_answer_says_when_its_effort_was_raised_and_only_then():
    with TestClient(create_app()) as api:
        plain = api.post(f"{V1}/queries", json={"question": POLICY}, headers=ANALYST).json()
        raised = api.post(
            f"{V1}/queries",
            json={"question": POLICY, "reasoning": {"orchestrator": "low"}},
            headers=ANALYST,
        ).json()
        too_much = api.post(
            f"{V1}/queries",
            json={"question": POLICY, "reasoning": {"orchestrator": "high"}},
            headers=ANALYST,
        )
    assert plain["reasoning"] is None  # what every SLO was measured with
    assert raised["reasoning"] == {"orchestrator": "low", "specialists": "minimal"}
    assert too_much.status_code == 422  # three levels, and no other
