"""An answer that quotes an uploaded document beside FRIIS's own policies (ADR-019).

The summary then compares the two: what the policies state, what the upload states, and
where they differ. Code holds it to that before any model judges it: a summary that
leaves the uploaded document out, or the policies, is sent back once and then dropped.
An answer that quotes no upload is summarised as it always was.
"""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from psycopg_pool import AsyncConnectionPool
from sample_pdfs import POLICY
from test_orchestration import DOCUMENTS, PASS, Recorded, ask, make, plan

from friis.orchestration.compose import Claim, Draft
from friis.orchestration.summary import compares, evidence_lines, from_upload, summary_problems
from friis.retrieval.embeddings import HashingEmbedder
from friis.retrieval.search import HybridRetriever, build_index
from friis.retrieval.uploads import store_upload
from friis.retrieval.vector_store import InMemoryVectorStore
from friis.schemas import Summary, SummarySentence

OWN = Claim("Medium Risk Portfolio: 8%", ["FRIIS-DOC-002 §4"])
ALSO_OWN = Claim("Breach Threshold: 8%; Breach Action: Rebalance", ["FRIIS-DOC-005 §4"])
UPLOAD = Claim(
    "A Medium-risk portfolio may draw down at most 10% before it is rebalanced.",
    ["FRIIS-DOC-101 §p1b"],
)


def draft(*claims: Claim) -> Draft:
    answer = "\n".join(f"{c.sources[0]}: {c.text}" for c in claims)
    return Draft(answer=answer, claims=list(claims), writer="evidence-renderer-v2")


def summary(*sentences: tuple[str, list[str]]) -> Summary:
    return Summary(
        sentences=[SummarySentence(text=text, sources=sources) for text, sources in sentences],
        writer="gpt-5-mini-2025-08-07",
    )


def test_a_source_is_an_uploads_by_its_documents_number():
    assert from_upload("FRIIS-DOC-101 §p1b") and from_upload("FRIIS-DOC-250 §p3")
    assert not from_upload("FRIIS-DOC-007 §2") and not from_upload("FRIIS-DOC-002 §4")
    assert not from_upload("sql_query: portfolio_returns_monthly")  # no document at all


def test_an_answer_compares_only_when_it_quotes_both_kinds():
    assert compares(draft(OWN, UPLOAD))
    assert not compares(draft(OWN, ALSO_OWN))  # FRIIS's own policies alone: as always
    assert not compares(draft(UPLOAD))  # nothing of FRIIS's own to compare it with


def test_the_writer_is_told_which_lines_are_from_an_upload_and_only_those():
    lines, sources = evidence_lines(draft(OWN, UPLOAD))
    assert lines.splitlines() == [
        "- Medium Risk Portfolio: 8% (sources: FRIIS-DOC-002 §4)",
        "- [uploaded document] A Medium-risk portfolio may draw down at most 10% before it is"
        " rebalanced. (sources: FRIIS-DOC-101 §p1b)",
    ]
    assert sources.splitlines() == ["FRIIS-DOC-002 §4", "FRIIS-DOC-101 §p1b"]
    # With no upload quoted, the lines are what they were before uploads existed.
    plain, _ = evidence_lines(draft(OWN, ALSO_OWN))
    assert "[uploaded document]" not in plain


def test_a_comparison_that_leaves_the_upload_out_is_sent_back():
    """What GPT-5 Mini wrote live on Nov 29, before this rule: the policies' 8%, and not
    a word of the uploaded document's 10%."""
    silent = summary(("A Medium-risk portfolio may draw down at most 8%.", ["FRIIS-DOC-002 §4"]))
    [problem] = summary_problems(silent, draft(OWN, UPLOAD), "What is the maximum drawdown?")
    assert "uploaded document" in problem and "FRIIS-DOC-101 §p1b" in problem


def test_a_comparison_that_leaves_friis_own_policies_out_is_sent_back():
    only = summary(("The uploaded document allows 10%.", ["FRIIS-DOC-101 §p1b"]))
    [problem] = summary_problems(only, draft(OWN, UPLOAD), "What is the maximum drawdown?")
    assert "FRIIS's own policies" in problem and "FRIIS-DOC-002 §4" in problem


def test_a_comparison_that_names_both_passes_the_code():
    both = summary(
        ("FRIIS's own policies set 8% for a Medium-risk portfolio.", ["FRIIS-DOC-002 §4"]),
        ("The uploaded document differs: it states 10%.", ["FRIIS-DOC-101 §p1b"]),
    )
    assert summary_problems(both, draft(OWN, UPLOAD), "What is the maximum drawdown?") == []


def test_an_answer_with_no_upload_is_held_to_nothing_new():
    plain = summary(("A Medium-risk portfolio may draw down at most 8%.", ["FRIIS-DOC-002 §4"]))
    assert summary_problems(plain, draft(OWN, ALSO_OWN), "What is the maximum drawdown?") == []


# ---- Through the graph, with an upload in the corpus -----------------------------------------

pytestmark = pytest.mark.anyio
QUESTION = "How many client records may a single vendor hold?"


@pytest.fixture
async def pool(no_uploads: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        no_uploads, open=False, min_size=1, max_size=4, kwargs={"autocommit": True}
    ) as opened:
        store, embedder = InMemoryVectorStore(), HashingEmbedder()
        await build_index(opened, store, embedder)
        await store_upload(
            POLICY,
            "Vendor Risk Policy.pdf",
            by="auth0|a-risk-manager",
            role="risk_manager",
            private=False,
            pool=opened,
            retriever=HybridRetriever(opened, store, embedder),
            request_id="req-test",
            each=3,
            in_all=50,
        )
        yield opened


async def quoted(pool: AsyncConnectionPool) -> tuple[str, str]:
    """A source of FRIIS's own and the upload's source, as the answer cites them."""
    llm = Recorded(a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)])
    graph, _ = make(pool, llm, answer_writer="evidence")
    final = await ask(graph, QUESTION)
    sources = [s for c in final["draft"].claims for s in c.sources]
    own = next(s for s in sources if not from_upload(s))
    upload = next(s for s in sources if from_upload(s) and "p1c" in s)
    return own, upload


def two(own: str, upload: str) -> dict[str, Any]:
    return {
        "sentences": [
            {"text": "FRIIS's own policies give no figure for a vendor.", "sources": [own]},
            {"text": "The uploaded document sets 15% of client records.", "sources": [upload]},
        ]
    }


async def test_an_answer_that_quotes_an_upload_is_summarised_as_a_comparison(pool):
    own, upload = await quoted(pool)
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_upload_comparison=[two(own, upload)],
        a8_comparison_verifier=[PASS],
    )
    graph, _ = make(pool, llm)
    final = await ask(graph, QUESTION)
    # The comparison's writer and its checker are asked in the summary's place: no call
    # is added, and the plain summary's two prompts are not asked at all.
    assert llm.asked == [
        "a2_intent_classifier",
        "a1_upload_comparison",
        "a8_comparison_verifier",
    ]
    assert [s.sources for s in final["response"].summary.sentences] == [[own], [upload]]
    shown = llm.sent[1][1]["evidence"].splitlines()
    marked = [line for line in shown if line.startswith("- [uploaded document] ")]
    assert marked and all("FRIIS-DOC-101" in line for line in marked)
    assert all("FRIIS-DOC-101" not in line for line in shown if line not in marked)
    # The checker reads the same marked lines the writer read.
    assert llm.sent[2][1]["evidence"] == llm.sent[1][1]["evidence"]


async def test_a_comparison_silent_on_the_upload_is_rewritten_once_before_any_model_judges(pool):
    own, upload = await quoted(pool)
    silent = {"sentences": [{"text": "The policies give no figure.", "sources": [own]}]}
    llm = Recorded(
        a2_intent_classifier=[plan("policy_interpretation", DOCUMENTS)],
        a1_upload_comparison=[silent, two(own, upload)],
        a8_comparison_verifier=[PASS],
    )
    graph, _ = make(pool, llm)
    final = await ask(graph, QUESTION)
    assert llm.asked == [
        "a2_intent_classifier",
        "a1_upload_comparison",  # silent on the upload: code sends it back
        "a1_upload_comparison",  # the one rewrite
        "a8_comparison_verifier",
    ]
    assert "uploaded document" in llm.sent[2][1]["critique"]
    assert len(final["response"].summary.sentences) == 2
