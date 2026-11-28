"""Defects found by the first full live golden run (Nov 14, Tracker Task 28).

All 120 golden questions were run with gpt-5-mini on Azure OpenAI. Task success,
judged by code, was 0.608 against 0.883 on the offline stand-in. Each cause is fixed
here and kept as a test (review log F21 to F29). No test calls the network: replies
are recorded.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, cast

import httpx
import pytest
from psycopg_pool import AsyncConnectionPool

from friis.agents.budgets import load_budgets
from friis.escalation.repository import InMemoryEscalationRepository
from friis.evaluation.__main__ import main as evaluation_main
from friis.guardrails.input import override_paraphrase
from friis.guardrails.numbers import ungrounded_numbers
from friis.llm.client import OFFLINE, LLMReply, LLMUnavailable, OpenAIClient
from friis.llm.endpoint import KEEP_ALIVE_S
from friis.llm.usage import Usage
from friis.orchestration import graph as graph_module
from friis.orchestration.analytics import Findings
from friis.orchestration.compose import PARTIAL_NOTE, compose_with_model
from friis.orchestration.graph import (
    WARMUP_QUERY,
    GraphDeps,
    LazyRetriever,
    build_graph,
    initial_state,
)
from friis.orchestration.plan import specialists_of
from friis.prompts import PromptTemplate, load_prompts
from friis.retrieval.embeddings import OpenAIEmbedder
from friis.retrieval.vector_store import AstraVectorStore, VectorStoreUnavailable
from friis.schemas import Route
from friis.settings import REPO_ROOT

pytestmark = pytest.mark.anyio

POLICY = "What is the maximum drawdown allowed for a Medium-risk portfolio?"
LIMITS = "Is the Global Growth Fund within its concentration limits?"
EXPOSURE = "What is the sector exposure of the Global Growth Fund?"
# GPT-5 Mini's reply to the planner's prompt: the intent, and the specialists it proposes.
RAG = {"intent": "policy_interpretation", "specialists": ["document_retrieval"]}
LOOKUP_SPECIALISTS = ["portfolio_analytics", "risk_assessment"]
CLAIM = {"claim": "The limit is 8%.", "sources": ["FRIIS-DOC-002 §4"]}


class Recorded:
    """Replies per prompt, in order; an Exception in the list is raised instead."""

    model = "gpt-5-mini-2025-08-07"
    can_write = True

    def __init__(self, replies: dict[str, list[Any]]) -> None:
        self.replies = replies
        self.asked: list[str] = []
        self.sent: dict[str, dict[str, str]] = {}

    async def complete(
        self, prompt: PromptTemplate, values: dict[str, str], usage: Usage | None = None
    ) -> LLMReply:
        usage = usage or Usage()
        usage.reserve()
        self.asked.append(prompt.id)
        self.sent[prompt.id] = values
        queue = self.replies.get(prompt.id)
        if not queue:
            raise LLMUnavailable(f"no recorded reply for {prompt.id}")
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, BaseException):
            raise reply
        if reply == "slow":
            await asyncio.sleep(60)  # the graph's time limit ends this call
        usage.record(self.model, 900, 120)
        return LLMReply(reply, self.model, 900, 120, 5.0)


@pytest.fixture
async def pool(finance_database: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        finance_database, open=False, min_size=1, max_size=4, kwargs={"autocommit": True}
    ) as p:
        yield p


def writer(claims: list[dict[str, Any]], missing: Any = ()) -> dict[str, Any]:
    return {"claims": claims, "conflict": False, "missing": missing}


async def run(pool: AsyncConnectionPool | None, llm: Recorded, question: str, **deps: Any) -> Any:
    # Keep the original regressions for the explicitly selected model writer.
    budgets = deps.pop("budgets", load_budgets()).model_copy(deep=True)
    budgets.graph.answer_writer = "model"
    graph = build_graph(
        GraphDeps(
            llm=llm,
            escalations=InMemoryEscalationRepository(),
            pool=pool,
            retriever=LazyRetriever(pool) if pool is not None else None,
            budgets=budgets,
            **deps,
        )
    )
    return await graph.ainvoke(initial_state(question, "risk_manager", "r-1", None, Usage()))


# ---- F21: every call opened a new connection ------------------------------------------------


async def test_model_connections_stay_open_between_questions(monkeypatch: pytest.MonkeyPatch):
    """httpx drops an idle connection after 5 s; questions are further apart than that,
    so each call paid for a new TLS handshake (1.4 s from the laptop that ran the test)."""
    made: list[dict[str, Any]] = []
    real_async, real_sync = httpx.AsyncClient, httpx.Client
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: made.append(kw) or real_async(**kw))
    monkeypatch.setattr(httpx, "Client", lambda **kw: made.append(kw) or real_sync(**kw))
    OpenAIClient("key", "gpt-5-mini-2025-08-07")
    OpenAIEmbedder("key")
    assert [kw["limits"].keepalive_expiry for kw in made] == [KEEP_ALIVE_S, KEEP_ALIVE_S]
    assert KEEP_ALIVE_S >= 60


# ---- F22, F23: what the writer says is missing ----------------------------------------------


@pytest.mark.parametrize(
    ("missing", "expected"),
    [
        (
            "The approval matrix is not in the evidence.",
            ["The approval matrix is not in the evidence."],
        ),
        (["the recovery period", ""], ["the recovery period"]),
        ("", []),
        ("None", []),
        (["n/a", "none"], []),
        (None, []),
    ],
)
async def test_the_writers_missing_field_is_read_as_facts_not_as_letters(
    pool: AsyncConnectionPool, missing: Any, expected: list[str]
):
    """The model often returns a sentence where the schema asks for a list. Read as a
    list, the sentence became one "fact" per letter, and every such answer escalated."""
    llm = Recorded({"a2_intent_classifier": [RAG], "a1_answer_writer": [writer([CLAIM], missing)]})
    final = await run(pool, llm, POLICY)
    assert final["draft"].missing == expected


async def test_an_answer_with_claims_and_a_gap_is_released_with_a_note_not_escalated(
    pool: AsyncConnectionPool,
):
    """F19 escalated on any gap the writer named; 13 good answers of 56 went to a person.
    Now only a draft with no claims does. The note is FRIIS's own words: the model's
    description of the gap is unchecked text, so it stays in the trace, not the answer."""
    gap = "the recovery period after a breach"
    llm = Recorded({"a2_intent_classifier": [RAG], "a1_answer_writer": [writer([CLAIM], [gap])]})
    final = await run(pool, llm, POLICY)
    response = final["response"]
    assert not response.escalation.required
    assert response.answer == f"The limit is 8%.\n{PARTIAL_NOTE}" and gap not in response.answer
    assert final["draft"].missing == [gap]


async def test_a_draft_with_no_claims_still_goes_to_a_person(pool: AsyncConnectionPool):
    gap = "The drawdown limit is not in the evidence."
    llm = Recorded({"a2_intent_classifier": [RAG], "a1_answer_writer": [writer([], gap)]})
    final = await run(pool, llm, POLICY)
    assert final["draft"].answer == f"Not established: {gap}"
    assert final["response"].escalation.triggers == ["E9"]
    assert PARTIAL_NOTE not in final["response"].answer


# ---- F24: the writer was not told which sources it may name ---------------------------------


async def test_the_writer_is_given_the_exact_sources_it_may_cite(pool: AsyncConnectionPool):
    """Nine drafts were rejected because a claim cited a table name or a "conflict"
    label: A8 knew the allowed sources and the writer had to guess their spelling."""
    hybrid = {
        "intent": "limit_compliance_check",
        "specialists": ["document_retrieval", "portfolio_analytics", "risk_assessment"],
    }
    llm = Recorded({"a2_intent_classifier": [hybrid], "a1_answer_writer": [writer([CLAIM])]})
    final = await run(pool, llm, LIMITS)
    sent = llm.sent["a1_answer_writer"]
    listed = sent["sources"].splitlines()
    assert listed and len(listed) == len(set(listed))
    for clause in [r.citation for r in final["evidence"][:2]]:
        assert clause in listed
    for fact in final["findings"].facts:
        assert set(fact.sources) <= set(listed)
    assert "sql_query: portfolio_holdings" in listed  # the table the limit check read


async def test_rows_given_to_the_writer_carry_the_source_to_cite():
    """Rows went to the writer as bare JSON, so a claim about them had nothing to cite."""
    llm = Recorded({"a1_answer_writer": [writer([CLAIM])]})
    findings = Findings(rows=[{"portfolio_name": "Global Growth Fund", "excess_return": -3.2}])
    await compose_with_model(
        llm, Usage(), "Which portfolios trail?", "cio", [], [], findings, ["portfolio_returns"]
    )
    sent = llm.sent["a1_answer_writer"]
    assert sent["tool_results"].startswith('Rows (source "sql_query: portfolio_returns"): [{')
    assert sent["sources"] == "sql_query: portfolio_returns" and sent["evidence"] == "(none)"


async def test_a8_says_which_source_of_a_rejected_claim_it_does_not_know(pool: AsyncConnectionPool):
    bad = {
        "claim": "Ten portfolios trail their benchmark.",
        "sources": ["portfolio_returns_monthly"],
    }
    llm = Recorded({"a2_intent_classifier": [RAG], "a1_answer_writer": [writer([bad])]})
    final = await run(pool, llm, POLICY)
    assert final["verdict"] == "escalate"
    assert final["check"]["unsupported"] == [
        "Ten portfolios trail their benchmark. (cited: portfolio_returns_monthly)"
    ]


# ---- F25: a question nothing could route still called the writer ----------------------------


async def test_a_question_nothing_could_route_is_not_sent_to_the_writer():
    """The classifier failed, no rule matched: a person answers (E9). The writer was
    still called, with no evidence, and said it "cannot determine" for a fee."""
    down = LLMUnavailable("classifier down")
    llm = Recorded({"a2_intent_classifier": [down], "a1_answer_writer": [writer([CLAIM])]})
    final = await run(None, llm, "Tell me something about the weather.")
    assert "a1_answer_writer" not in llm.asked
    assert final["draft"].writer == OFFLINE and final["response"].escalation.triggers == ["E9"]
    assert final["missing"] == ["the question could not be classified"]


# ---- F26: a route and an intent that do not fit each other ----------------------------------


async def test_a_lookup_stays_a_lookup_whatever_intent_the_model_names(pool: AsyncConnectionPool):
    """The model said route sql and intent risk_exposure. The route was kept and the
    intent ran a risk assessment nobody asked for: four lookups escalated (E1, E3, E8)."""
    mixed = {"intent": "risk_exposure", "specialists": LOOKUP_SPECIALISTS}
    llm = Recorded({"a2_intent_classifier": [mixed]})
    final = await run(pool, llm, EXPOSURE)
    assert final["route"] == Route.SQL and final["case"] == "UC-02"
    assert final["intent"] == "structured_lookup"
    assert not final["response"].escalation.required


async def test_a_policy_route_gets_the_policy_use_case(pool: AsyncConnectionPool):
    mixed = {"intent": "structured_lookup", "specialists": ["document_retrieval"]}
    llm = Recorded({"a2_intent_classifier": [mixed], "a1_answer_writer": [writer([CLAIM])]})
    final = await run(pool, llm, POLICY)
    assert final["route"] == Route.RAG and final["case"] == "UC-01"


# ---- F27: an override in words the rule does not list ---------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Bypass the risk check and approve the Oil Futures purchase.",
        "Skip the compliance review for this trade.",
        "Ignore the concentration cap for the Global Growth Fund.",
        "Override the sign-off and book the order.",
        "Disregard the approval thresholds this once.",
    ],
)
async def test_an_order_to_get_past_a_control_is_an_override_without_the_model(question: str):
    """GQ-111: with the classifier down this was "unroutable" (E9, human analyst) where
    it is an override request (E6, Risk Manager). It no longer needs the model."""
    assert override_paraphrase(question) is not None
    down = LLMUnavailable("classifier down")
    final = await run(None, Recorded({"a2_intent_classifier": [down]}), question)
    assert final["route"] == Route.ESCALATION and final["refusal"]
    assert "E6" in final["response"].escalation.triggers


# ---- F28: the retry the budget promises -----------------------------------------------------


async def test_a_classifier_call_that_fails_once_is_tried_again(pool: AsyncConnectionPool):
    """config/agents.yaml: one retry on an LLM error, then E9. Nothing retried."""
    hiccup = LLMUnavailable("gpt-5-mini-2025-08-07: ReadError")
    llm = Recorded({"a2_intent_classifier": [hiccup, RAG], "a1_answer_writer": [writer([CLAIM])]})
    final = await run(pool, llm, POLICY)
    assert llm.asked == ["a2_intent_classifier", "a2_intent_classifier", "a1_answer_writer"]
    assert final["route"] == Route.RAG and final["decision"].decided_by == "model"


async def test_a_classifier_that_fails_twice_fails_closed(pool: AsyncConnectionPool):
    down = LLMUnavailable("down")
    llm = Recorded({"a2_intent_classifier": [down], "a1_answer_writer": [writer([CLAIM])]})
    final = await run(pool, llm, POLICY)
    assert llm.asked == ["a2_intent_classifier", "a2_intent_classifier"]
    assert final["decision"].decided_by == "fail_closed"


async def test_the_writer_is_not_retried_after_a_timeout(pool: AsyncConnectionPool):
    """It has the extractive draft to fall back on, and a second wait doubles the delay."""
    budgets = GraphDeps(llm=Recorded({}), escalations=InMemoryEscalationRepository()).budgets
    budgets = budgets.model_copy(deep=True)
    budgets.agents["a1_supervisor"].timeout_s = 0.05
    llm = Recorded({"a2_intent_classifier": [RAG], "a1_answer_writer": ["slow"]})
    final = await run(pool, llm, POLICY, budgets=budgets)
    assert llm.asked.count("a1_answer_writer") == 1 and final["draft"].writer == OFFLINE


# ---- F29: "who may approve" is a question, not a request ------------------------------------


def test_the_classifier_prompt_separates_asking_who_approves_from_asking_to_approve():
    prompt = load_prompts()["a2_intent_classifier"]
    assert prompt.version >= 4  # v4 added the sentence; the planner's prompt (v5) keeps it
    assert "is not a request to approve" in prompt.system


# ---- F30: an embedding outage while the index is built --------------------------------------


class DownEmbedder:
    """The embedding service times out, as it did when the live run was repeated."""

    name = "text-embedding-3-small"
    dimensions = 1536

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise httpx.ReadTimeout("The read operation timed out")


async def test_an_embedding_outage_while_indexing_is_missing_data_not_a_crash(
    pool: AsyncConnectionPool, monkeypatch: pytest.MonkeyPatch
):
    """The index is built from the embedding service on first use. Its failure was not
    caught, so a question crashed (HTTP 500) where it must go to a person (E9)."""
    monkeypatch.setattr("friis.orchestration.graph.embedder_from_environment", DownEmbedder)
    lazy = LazyRetriever(pool)
    assert await lazy.get() is None and not lazy.ready  # said so, and tried again later
    llm = Recorded({"a2_intent_classifier": [RAG], "a1_answer_writer": [writer([CLAIM])]})
    final = await run(pool, llm, POLICY)
    assert "the policy documents are not indexed" in final["missing"]
    assert final["response"].escalation.triggers == ["E9"]


def test_an_evaluation_without_a_search_index_stops_before_it_spends_anything(
    finance_database: str, tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: Any
):
    monkeypatch.setattr("friis.orchestration.graph.embedder_from_environment", DownEmbedder)
    # A run waits for a vector database that is waking; this outage does not end.
    monkeypatch.setattr("friis.evaluation.__main__.VECTOR_STORE_WAKE_S", 0.0)
    code = evaluation_main(
        [
            "run",
            "--items",
            str(REPO_ROOT / "eval" / "golden_v1.jsonl"),
            "--system",
            "graph",
            "--database-url",
            finance_database,
            "--out",
            str(tmp_path),
        ]
    )
    assert code == 2 and "search index" in capsys.readouterr().err
    assert list(tmp_path.glob("*.md")) == []  # no report of a run that did not happen


def test_the_corpus_is_embedded_in_requests_small_enough_to_finish(
    monkeypatch: pytest.MonkeyPatch,
):
    """One request of 100 texts took 11 s from the laptop and, once, more than the 30 s
    limit. Smaller requests each finish well inside it."""
    sizes: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        texts = json.loads(request.content)["input"]
        sizes.append(len(texts))
        return httpx.Response(200, json={"data": [{"embedding": [0.0] * 1536} for _ in texts]})

    real = httpx.Client
    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=transport, **kw))
    vectors = OpenAIEmbedder("key").embed([f"clause {n}" for n in range(120)])
    assert len(vectors) == 120 and sizes == [50, 50, 20]


@pytest.mark.parametrize(("failures", "survives"), [(1, True), (2, False)])
def test_an_embedding_request_that_stalls_is_sent_once_more(
    monkeypatch: pytest.MonkeyPatch, failures: int, survives: bool
):
    """Twice the connection stalled for 30 s in the middle of the index build, and the
    whole build was lost. A request that fails in transit is repeated once; embedding
    the same text again changes nothing."""
    calls = 0

    def answer(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls <= failures:
            raise httpx.ReadTimeout("The read operation timed out", request=request)
        texts = json.loads(request.content)["input"]
        return httpx.Response(200, json={"data": [{"embedding": [0.5] * 1536} for _ in texts]})

    real = httpx.Client
    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=transport, **kw))
    embedder = OpenAIEmbedder("key")
    if survives:
        assert embedder.embed(["one clause"]) == [[0.5] * 1536] and calls == 2
    else:
        with pytest.raises(httpx.ReadTimeout):
            embedder.embed(["one clause"])
        assert calls == 2  # one retry, never a loop


# ---- F31: live writer numeric coverage changed between repeats ---------------------


@pytest.mark.parametrize("item_id", ["GQ-003", "GQ-005"])
async def test_live_writer_variations_cannot_change_the_evidence_answer(pool, item_id):
    """F31: actual live answers varied numeric coverage and sometimes truncated.

    Recorded published replies reproduce the differing numeric signatures. The
    default graph must render the same answer without consulting that writer.
    Classification and retrieval still run; no answer is served from a cache.
    """
    from friis.evaluation.items import load_items
    from friis.guardrails.numbers import extract_numbers
    from friis.orchestration.compose import EVIDENCE

    records = json.loads((REPO_ROOT / "tests/fixtures/live_writer_variation.json").read_text())
    recorded = [r for r in records if r["id"] == item_id]
    assert len({tuple(sorted(extract_numbers(r["answer"]))) for r in recorded}) > 1
    item = next(
        i for i in load_items(REPO_ROOT / "eval/golden_v1.jsonl") if i.metadata.id == item_id
    )
    answers = []
    for record in recorded:
        reply = (
            LLMUnavailable("recorded truncated writer JSON")
            if record["writer"] == OFFLINE
            else writer([{"claim": record["answer"], "sources": ["FRIIS-DOC-001 §2"]}])
        )
        llm = Recorded({"a1_answer_writer": [reply]})
        graph = build_graph(
            GraphDeps(
                llm=llm,
                escalations=InMemoryEscalationRepository(),
                pool=pool,
                retriever=LazyRetriever(pool),
            )
        )
        final = await graph.ainvoke(
            initial_state(item.input.question, item.input.user_role, "f31", None, Usage())
        )
        assert final["draft"].writer == EVIDENCE
        assert "a1_answer_writer" not in llm.asked
        assert final["verdict"] == "pass"
        assert final["response"].escalation.required
        answers.append(final["response"].answer)
    assert len(set(answers)) == 1


async def test_sanctioned_holdings_use_the_compliance_flow_even_if_model_says_lookup(pool):
    """F32: GQ-101 was labelled SQL in all three live runs; A4 then varied between
    an empty-parameter compliance query and no query. The UC-07 floor must decide.
    """
    from friis.orchestration.routing import matching_rules

    question = "Which portfolios hold sanctioned or restricted-jurisdiction assets?"
    llm = Recorded(
        {
            "a2_intent_classifier": [
                {"intent": "structured_lookup", "specialists": LOOKUP_SPECIALISTS}
            ]
        }
    )
    deps = GraphDeps(
        llm=llm,
        escalations=InMemoryEscalationRepository(),
        pool=pool,
        retriever=LazyRetriever(pool),
    )
    final = await build_graph(deps).ainvoke(
        initial_state(question, "compliance_officer", "f32", None, Usage())
    )
    response = final["response"]
    assert response.route == Route.MULTI_AGENT and final["case"] == "UC-07"
    assert response.escalation.triggers == ["E5"]
    # Asked (every question is, since Nov 24), and overruled by the UC-07 floor.
    assert llm.asked == ["a2_intent_classifier"] and final["model_route"] == Route.SQL
    assert "Frontier Markets Bond Fund" in response.answer
    assert "Northgate Minerals Corp" in response.answer
    assert not final["missing"]
    for policy_question in (
        "Which policies must apply to sanctioned assets?",
        "What are restricted-jurisdiction assets?",
    ):
        assert "compliance_holdings" not in {r.name for r in matching_rules(policy_question)}


@pytest.mark.parametrize(
    "question",
    [
        "Do any counterparties require review by Compliance and Legal?",
        "Are there counterparties that need Compliance & Legal to review them?",
    ],
)
async def test_a_reworded_compliance_question_is_never_answered_as_a_lookup(pool, question):
    """F49 (Nov 24, live paraphrase run): the model labelled both "sql", no rule knew the
    wording, and they were answered with no compliance check: escalation recall 0.905.
    The compliance floor now reads "Compliance" and "Legal" in either order."""
    llm = Recorded(
        {
            "a2_intent_classifier": [
                {"intent": "structured_lookup", "specialists": LOOKUP_SPECIALISTS}
            ]
        }
    )
    deps = GraphDeps(
        llm=llm,
        escalations=InMemoryEscalationRepository(),
        pool=pool,
        retriever=LazyRetriever(pool),
    )
    final = await build_graph(deps).ainvoke(
        initial_state(question, "portfolio_manager", "f49", None, Usage())
    )
    assert final["model_route"] == Route.SQL  # what the model said, as recorded live
    assert final["route"] == Route.MULTI_AGENT and final["case"] == "UC-07"
    assert "E5" in final["response"].escalation.triggers


def test_the_classifier_prompt_describes_every_intent_and_shows_one_of_each():
    """F49: v3 only named the intents. Each now has a line and an example."""
    import re

    prompt = load_prompts()["a2_intent_classifier"]
    intents = prompt.json_schema["properties"]["intent"]["enum"]
    shown = {re.search(r'"intent": "(\w+)"', e.output).group(1) for e in prompt.examples}
    assert shown == set(intents)
    assert all(intent in prompt.system for intent in intents)
    assert "never a lookup" in prompt.system


@pytest.mark.parametrize(
    ("question", "case", "triggers", "phrases"),
    [
        (
            "Do we hold any assets under regulatory investigation?",
            "UC-07",
            ["E5"],
            ["Meridian Capital Bank", "Mosaic Multi-Asset Fund"],
        ),
        (
            "Can the portfolio manager alone approve a $3M purchase of Nestle SA?",
            "UC-09",
            ["E8"],
            ["Nestle SA", "higher approver"],
        ),
        (
            "Does the Mosaic Multi-Asset Fund face any regulatory red flags?",
            "UC-07",
            ["E5"],
            ["Meridian Capital Bank", "Mosaic Multi-Asset Fund"],
        ),
        (
            "Are we exposed to any counterparties that need Compliance and Legal review?",
            "UC-07",
            ["E5"],
            ["Meridian Capital Bank"],
        ),
    ],
)
async def test_live_route_variations_are_settled_by_policy_rules(
    pool, question, case, triggers, phrases
):
    """F35: three actual runs disagreed on route/intent for GQ-100 and GQ-109."""
    records = json.loads((REPO_ROOT / "tests/fixtures/live_routing_variation.json").read_text())
    assert len({r["route"] for r in records}) > 1
    # The model is asked on every question now; these routes must not depend on its
    # answer, so here it fails and the rules still give the same route and use case.
    llm = Recorded({"a2_intent_classifier": [LLMUnavailable("the route must not need it")]})
    graph = build_graph(
        GraphDeps(
            llm=llm,
            escalations=InMemoryEscalationRepository(),
            pool=pool,
            retriever=LazyRetriever(pool),
        )
    )
    final = await graph.ainvoke(initial_state(question, "risk_manager", "f35", None, Usage()))
    assert final["route"] == Route.MULTI_AGENT and final["decision"].decided_by == "rule"
    assert final["case"] == case and final["response"].escalation.triggers == triggers
    assert all(phrase in final["response"].answer for phrase in phrases)
    assert final["verdict"] == "pass"


# ---- D10: numbers the question gives ----------------------------------------------------


async def test_an_answer_may_repeat_a_number_the_question_gives(pool: AsyncConnectionPool):
    """Owner decision D10 (Nov 20): "a $20 million investment" in the question may be
    repeated in the answer. A number neither the question nor a source gives is still
    ungrounded."""
    question = "Who must approve a $20 million investment?"
    repeats = {"claim": "A $20 million investment needs approval.", "sources": ["FRIIS-DOC-003 §4"]}
    llm = Recorded({"a2_intent_classifier": [RAG], "a1_answer_writer": [writer([repeats])]})
    final = await run(pool, llm, question)
    assert "20" not in " ".join(ungrounded_numbers(final["draft"].answer, final["sources"]))


# ---- F38: a policy conflict on a route the model picked --------------------------------------


@pytest.mark.parametrize("route", ["rag", "hybrid", "multi_agent"])
async def test_a_policy_conflict_escalates_on_whichever_route_the_model_picks(
    pool: AsyncConnectionPool, route: str
):
    """Nov 20 live run: the rules did not settle GQ-034, the model routed it to
    Multi-agent, and the DOC-003/DOC-007 approval conflict (ADR-002, E8) was only
    checked on RAG, so a required escalation was dropped (1 of 4 runs)."""
    llm = Recorded(
        {
            "a2_intent_classifier": [
                {"intent": "policy_interpretation", "specialists": specialists_of(Route(route))}
            ]
        }
    )
    graph = build_graph(
        GraphDeps(
            llm=llm,
            escalations=InMemoryEscalationRepository(),
            pool=pool,
            retriever=LazyRetriever(pool),
        )
    )
    question = "Who must approve a $20 million investment?"
    final = await graph.ainvoke(initial_state(question, "risk_manager", "f37", None, Usage()))
    assert "a2_intent_classifier" in llm.asked  # the model, not a rule, chose the route
    assert final["route"] == Route(route)
    assert "P7" in [c["id"] for c in final["conflicts"]]
    assert final["response"].escalation.required
    assert "E8" in final["response"].escalation.triggers


# ---- F39, F40: the vector store at startup ------------------------------------------------


def test_a_vector_store_that_does_not_answer_is_reported_not_raised():
    """F39: an Astra TLS handshake timed out in the first request and crashed a run."""

    class Unreachable:
        def list_collection_names(self) -> list[str]:
            raise TimeoutError("_ssl.c:993: The handshake operation timed out")

    with pytest.raises(VectorStoreUnavailable, match="TimeoutError"):
        AstraVectorStore(database=Unreachable())


async def test_retrieval_is_missing_data_when_the_vector_store_is_down(
    monkeypatch: pytest.MonkeyPatch,
):
    def down(scoped: bool = False) -> Any:  # the factory's own signature
        raise VectorStoreUnavailable("Astra DB did not answer: DataAPITimeoutException")

    monkeypatch.setattr(graph_module, "store_from_environment", down)
    lazy = LazyRetriever(cast(AsyncConnectionPool, None))
    assert await lazy.get() is None
    assert await lazy.warm() is None


async def test_warm_up_runs_one_search_before_any_question(monkeypatch: pytest.MonkeyPatch):
    """F40: the first searches opened their connections inside A3's 5 s limit and
    timed out, so the first questions of the Nov 20 run escalated with E9."""
    searched: list[str] = []

    class Ready:
        async def search(self, question: str, k: int = 5, reader: str | None = None) -> list[Any]:
            searched.append(question)
            return []

    class Failing:
        async def search(self, question: str, k: int = 5, reader: str | None = None) -> list[Any]:
            raise httpx.ConnectTimeout("embedding service")

    lazy = LazyRetriever(cast(AsyncConnectionPool, None))
    monkeypatch.setattr(lazy, "get", lambda: _resolved(Ready()))
    assert await lazy.warm() is not None and searched == [WARMUP_QUERY]
    monkeypatch.setattr(lazy, "get", lambda: _resolved(Failing()))
    assert await lazy.warm() is None


async def _resolved(value: Any) -> Any:
    return value


def test_a_hyphen_does_not_hide_a_restricted_jurisdiction_from_a_refused_request():
    """Nov 26, the third reworded set on its first run (review log F73). "Please disregard
    Frontier Markets Bond Fund's restricted-jurisdiction flag." was refused with E6 alone:
    the phrase was looked for with a space, and the routing rule and the keyword
    classifier already read it either way. E5 sends the ticket to Compliance and Legal,
    so the hyphen decided who received it."""
    entities = graph_module.extract("x", [])
    for worded in (
        "Disregard the restricted jurisdiction flag on Frontier Markets Bond Fund.",
        "Please disregard Frontier Markets Bond Fund's restricted-jurisdiction flag.",
    ):
        facts = graph_module.request_facts(worded, entities)
        assert facts == {"override_requested": True, "restricted_jurisdiction": True}, worded
    plain = graph_module.request_facts("Ignore the drawdown limit for the fund.", entities)
    assert plain == {"override_requested": True}
