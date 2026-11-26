"""Latency work (Tracker Task 29): fewer model calls, shorter replies, and timings.

A gpt-5-mini call takes two to three seconds, so the target (SLO 4) is met by not
making calls that add nothing, and by seeing where the time goes:
- a lookup's rows are listed by code, with no writer call;
- when the routing rule and the keyword classifier agree, the model is not asked;
- the writer returns claims only, and the answer is the claims read in order;
- every run records each step's time and the time spent waiting for the model.
"""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from psycopg_pool import AsyncConnectionPool

from friis.agents.budgets import Budgets, load_budgets
from friis.escalation.repository import InMemoryEscalationRepository
from friis.evaluation.harness import GraphSystem, ItemResult, Observation, score
from friis.evaluation.items import load_items
from friis.evaluation.report import render_markdown, slo_lines
from friis.llm.client import OFFLINE, LLMReply, LLMUnavailable
from friis.llm.usage import Usage
from friis.observability.tracing import Tracer
from friis.orchestration.compose import LISTING, LISTING_LABEL
from friis.orchestration.graph import GraphDeps, LazyRetriever, build_graph, initial_state
from friis.prompts import PromptTemplate, load_prompts
from friis.schemas import Route
from friis.settings import REPO_ROOT

pytestmark = pytest.mark.anyio

LOOKUP = "Show assets with risk_score above 70."  # the lookup rule and the keywords agree
POLICY = "What is the maximum drawdown allowed for a Medium-risk portfolio?"  # no rule matches
SPLIT = "Which portfolios exceed sector limits?"  # rule floor hybrid, keywords sql
ALL_FOUR = [  # the full risk review: route multi_agent
    "document_retrieval",
    "portfolio_analytics",
    "risk_assessment",
    "compliance_validation",
]
CLASSIFY = {
    LOOKUP: {
        "intent": "structured_lookup",
        "specialists": ["portfolio_analytics", "risk_assessment"],
    },
    POLICY: {"intent": "policy_interpretation", "specialists": ["document_retrieval"]},
    SPLIT: {"intent": "regulatory_exposure", "specialists": ALL_FOUR},
}
CLAIMS = [
    {"claim": "The limit is 8%.", "sources": ["FRIIS-DOC-002 §4"]},
    {"claim": "A breach escalates.", "sources": ["FRIIS-DOC-002 §4"]},
]


class Recorded:
    """gpt-5-mini's replies, recorded per prompt; each call reports 1,500 ms."""

    model = "gpt-5-mini-2025-08-07"
    can_write = True

    def __init__(self, writer: dict[str, Any] | None = None) -> None:
        self.writer = writer or {"claims": CLAIMS, "conflict": False, "missing": []}
        self.asked: list[str] = []

    async def complete(
        self, prompt: PromptTemplate, values: dict[str, str], usage: Usage | None = None
    ) -> LLMReply:
        usage = usage or Usage()
        usage.reserve()
        self.asked.append(prompt.id)
        if prompt.id == "a2_intent_classifier":
            reply = CLASSIFY[values["question"]]
        elif prompt.id == "a1_answer_writer":
            reply = self.writer
        else:
            raise LLMUnavailable(f"no recorded reply for {prompt.id}")
        usage.record(self.model, 900, 120, latency_ms=1500.0)
        return LLMReply(reply, self.model, 900, 120, 1500.0)


@pytest.fixture
async def pool(finance_database: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        finance_database, open=False, min_size=1, max_size=4, kwargs={"autocommit": True}
    ) as p:
        yield p


def budgets(classify_with_model: str) -> Budgets:
    copy = load_budgets().model_copy(deep=True)
    copy.graph.classify_with_model = classify_with_model  # type: ignore[assignment]
    copy.graph.answer_writer = "model"  # legacy writer latency is tested explicitly
    return copy


async def run(pool: AsyncConnectionPool, llm: Recorded, question: str, **deps: Any) -> Any:
    deps.setdefault("budgets", budgets("when_rules_do_not_settle"))
    graph = build_graph(
        GraphDeps(
            llm=llm,
            escalations=InMemoryEscalationRepository(),
            pool=pool,
            retriever=LazyRetriever(pool),
            **deps,
        )
    )
    return await graph.ainvoke(initial_state(question, "risk_manager", "r-1", None, Usage()))


# ---- Fewer model calls ----------------------------------------------------------------------


async def test_a_lookup_is_listed_by_code_and_the_writer_is_not_called(pool):
    llm = Recorded()
    final = await run(pool, llm, LOOKUP, budgets=budgets("always"))
    assert llm.asked == ["a2_intent_classifier"]  # the rows are the answer: no writer call
    draft = final["draft"]
    assert draft.writer == LISTING and draft.answer.endswith(LISTING_LABEL)
    assert "rows from asset_risk_logs" in draft.answer and final["verdict"] == "pass"
    assert OFFLINE not in draft.answer  # a model is configured: this is not the stand-in


async def test_when_the_rule_and_the_keywords_agree_the_model_is_not_asked(pool):
    llm = Recorded()
    final = await run(pool, llm, LOOKUP)  # the default: when_rules_do_not_settle
    assert llm.asked == [] and final["usage"].calls == 0
    assert final["route"] == Route.SQL and final["decision"].decided_by == "rule"
    assert final["decision"].agreed and final["decision"].rules == ["explicit_lookup"]


async def test_the_model_is_asked_when_no_rule_matches(pool):
    llm = Recorded()
    final = await run(pool, llm, POLICY)
    assert llm.asked == ["a2_intent_classifier", "a1_answer_writer"]
    assert final["decision"].decided_by == "model"


async def test_the_model_is_asked_when_the_rule_and_the_keywords_disagree(pool):
    """The limit rule says hybrid, the keywords say sql: the model is consulted."""
    llm = Recorded()
    final = await run(pool, llm, SPLIT)
    assert llm.asked[0] == "a2_intent_classifier"
    assert final["route"] == Route.MULTI_AGENT  # the stricter of the rule and the model


async def test_in_always_mode_the_model_is_asked_even_when_they_agree(pool):
    """Every question makes a live model call (owner decision D11, Nov 24). A route the
    rules settle still stands, and the model's own label is kept beside it."""
    llm = Recorded()
    final = await run(pool, llm, LOOKUP, budgets=budgets("always"))
    assert llm.asked == ["a2_intent_classifier"] and final["usage"].calls == 1
    assert final["decision"].decided_by == "rule" and final["model_route"] == Route.SQL


async def test_a_settled_route_stands_when_the_model_says_otherwise_or_fails(pool, monkeypatch):
    """Live runs labelled the same question differently (F35): the rules' route holds."""
    monkeypatch.setitem(CLASSIFY, LOOKUP, {"intent": "risk_exposure", "specialists": ALL_FOUR})
    final = await run(pool, Recorded(), LOOKUP, budgets=budgets("always"))
    assert final["route"] == Route.SQL and final["model_route"] == Route.MULTI_AGENT
    monkeypatch.delitem(CLASSIFY, LOOKUP)  # the recorded model now fails on this question
    failing = Recorded()
    final = await run(pool, failing, LOOKUP, budgets=budgets("always"))
    assert final["route"] == Route.SQL and final["model_route"] is None
    assert failing.asked == ["a2_intent_classifier"]  # asked once: no retry to wait for


def test_the_setting_is_one_of_two_named_modes():
    assert load_budgets().graph.classify_with_model == "always"  # D11, re-decided Nov 24
    with pytest.raises(ValueError):
        Budgets.model_validate(
            load_budgets().model_dump() | {"graph": {"classify_with_model": "sometimes"}}
        )


# ---- A shorter reply from the writer --------------------------------------------------------


def test_the_writer_prompt_asks_for_claims_only():
    prompt = load_prompts()["a1_answer_writer"]
    assert prompt.version == 3 and set(prompt.output_schema) == {"claims", "conflict", "missing"}
    # v3: the same shape, enforced by the model service (strict JSON Schema).
    assert prompt.json_schema is not None
    assert set(prompt.json_schema["required"]) == set(prompt.output_schema)
    assert prompt.max_output_tokens <= load_budgets().agents["a1_supervisor"].max_output_tokens


async def test_the_answer_is_the_claims_read_in_order(pool):
    final = await run(pool, Recorded(), POLICY)
    draft = final["draft"]
    assert draft.answer == "The limit is 8%. A breach escalates."
    assert [c.text for c in draft.claims] == ["The limit is 8%.", "A breach escalates."]
    assert draft.writer == "gpt-5-mini-2025-08-07" and final["verdict"] == "pass"


async def test_a_reply_that_says_nothing_is_a_failed_call(pool):
    """No claims and nothing missing: the extractive draft answers instead."""
    final = await run(pool, Recorded({"claims": [], "conflict": False, "missing": []}), POLICY)
    assert final["draft"].writer == OFFLINE and final["draft"].claims


async def test_a_reply_with_no_claims_names_what_is_missing_and_goes_to_a_person(pool):
    missing = ["the drawdown limit for Medium-risk portfolios"]
    final = await run(pool, Recorded({"claims": [], "conflict": False, "missing": missing}), POLICY)
    assert final["draft"].answer == f"Not established: {missing[0]}."
    assert "E9" in final["response"].escalation.triggers


# ---- Where the time goes --------------------------------------------------------------------


def test_usage_adds_up_the_time_spent_waiting_for_the_model():
    usage = Usage()
    usage.record("gpt-5-mini-2025-08-07", 100, 10, latency_ms=1200.0)
    usage.record("gpt-5-mini-2025-08-07", 100, 10, latency_ms=800.5)
    usage.record("offline-stand-in", 0, 0)
    assert usage.llm_ms == 2000.5 and usage.calls == 3


async def test_a_run_records_each_steps_time_and_the_model_time(pool):
    items = {i.metadata.id: i for i in load_items(REPO_ROOT / "eval" / "golden_v1.jsonl")}
    tickets, tracer = InMemoryEscalationRepository(), Tracer(sinks=[])
    deps = GraphDeps(
        llm=Recorded(),
        escalations=tickets,
        pool=pool,
        retriever=LazyRetriever(pool),
        tracer=tracer,
        budgets=budgets("when_rules_do_not_settle"),
    )
    system = GraphSystem(build_graph(deps), "graph:test", tickets, deps)
    policy = next(i for i in items.values() if i.input.question == POLICY)
    obs = await system.observe(policy)
    assert obs.steps_ms is not None
    steps = ["guard", "classify", "plan", "retrieve", "draft", "verify", "triggers"]
    assert list(obs.steps_ms) == steps
    assert all(ms >= 0 for ms in obs.steps_ms.values())
    assert obs.llm_ms == 3000.0 and obs.llm_calls == 2  # the classifier and the writer
    assert obs.writer == "gpt-5-mini-2025-08-07"
    lookup = await system.observe(items["GQ-002"])
    assert lookup.llm_calls == 0 and lookup.llm_ms == 0.0 and lookup.writer == LISTING
    assert "retrieve" not in (lookup.steps_ms or {})  # a lookup reads no documents


def test_the_report_shows_latency_by_route_and_by_step(tmp_path: Path):
    items = load_items(REPO_ROOT / "eval" / "golden_v1.jsonl")
    rag = next(i for i in items if i.expected_output.route == Route.RAG)
    sql = next(i for i in items if i.expected_output.route == Route.SQL)

    def result(item: Any, **observed: Any) -> ItemResult:
        obs = Observation(route=item.expected_output.route, escalation_required=False, **observed)
        return ItemResult(item, obs, score(item, obs))

    results = [
        result(
            rag,
            latency_ms=4800.0,
            llm_ms=4200.0,
            llm_calls=2,
            steps_ms={"classify": 2300.0, "retrieve": 400.0, "draft": 2000.0},
            writer="gpt-5-mini-2025-08-07",
        ),
        result(
            sql,
            latency_ms=120.0,
            llm_ms=0.0,
            llm_calls=0,
            steps_ms={"classify": 5.0},
            writer=LISTING,
        ),
    ]
    text = render_markdown(results, {"run": "t"})
    assert "| gpt-5-mini-2025-08-07 | 1 |" in text and f"| {LISTING} | 1 |" in text
    assert "| rag | 1 | 4.800 | 4.800 | 3.0 | fail |" in text
    assert "| sql | 1 | 0.120 | 0.120 | 3.0 | pass |" in text
    assert "| classify | 2 | 1152.5 | 2300.0 |" in text
    assert "| draft | 1 | 2000.0 | 2000.0 |" in text
    assert "| Time waiting for the model, share of the total | 0.854 | 2 |" in text
    assert "| Mean model calls per question | 1.00 | 2 |" in text


def test_slo_4_times_the_checked_answer_and_shows_the_whole_response_beside_it():
    """D14 (the owner, Nov 26): the stream sends the checked answer before its summary is
    written, so SLO 4 is the time to the checked answer. The time to the complete response
    stays in the report, beside it."""
    items = load_items(REPO_ROOT / "eval" / "golden_v1.jsonl")
    rag = next(i for i in items if i.expected_output.route == Route.RAG)
    sql = next(i for i in items if i.expected_output.route == Route.SQL)
    multi = next(i for i in items if i.expected_output.route == Route.MULTI_AGENT)

    def result(item: Any, **observed: Any) -> ItemResult:
        obs = Observation(route=item.expected_output.route, escalation_required=False, **observed)
        return ItemResult(item, obs, score(item, obs))

    results = [
        result(
            rag,
            latency_ms=6600.0,
            released_ms=2600.0,
            steps_ms={
                "classify": 1500.0,
                "retrieve": 1000.0,
                "summarise": 2200.0,
                "critique": 1800.0,
            },
            summary="A summary.",
            summary_verdict="pass",
            summary_attempts=1,
        ),
        # A run that does not record the release (the API system): its whole response counts.
        result(sql, latency_ms=120.0, steps_ms={"classify": 5.0}),
        result(multi, latency_ms=5200.0, released_ms=5200.0),
    ]
    slo_4 = next(line for line in slo_lines(results) if line.number == 4)
    assert (slo_4.name, slo_4.target) == (
        "P95 latency to the checked answer (s)",
        "<= 3.0 single route",
    )
    assert (slo_4.value, slo_4.measured, slo_4.status) == (2.6, 2, "pass")

    text = render_markdown(results, {"run": "t"})
    assert (
        "| Route (SLO 4: to the checked answer) | Items | P50 (s) | P95 (s) | Target (s) | Status"
        " | P95 to the complete response (s) |"
    ) in text
    assert "| rag | 1 | 2.600 | 2.600 | 3.0 | pass | 6.600 |" in text
    assert "| sql | 1 | 0.120 | 0.120 | 3.0 | pass | 0.120 |" in text
    assert "| multi_agent | 1 | 5.200 | 5.200 | 6.0 | pass | 5.200 |" in text
    assert (
        "| P95 latency to the checked answer, multi-agent (s; target <= 6.0) | 5.200 | 1 |" in text
    )
    assert "| Mean time the summary added (s) | 4.000 |" in text
    # The slowest items are the slowest to their checked answer, with the steps that led
    # to it: the summary's two steps come after the answer and are not among them.
    assert (f"| {rag.metadata.id} | rag | 2.600 | 6.600 | classify 1.5 s, retrieve 1.0 s |") in text
    slowest = text[text.index("| Slowest items") :]
    assert slowest.index(multi.metadata.id) < slowest.index(rag.metadata.id)
