"""Deterministic query understanding: glossary expansion, portfolio filters, doc hints."""

from friis.retrieval.query import understand_query


def test_abbreviations_and_aliases_resolve():
    plan = understand_query("What is the EM fund's exposure if volatility keeps rising?")
    assert plan.portfolio_ids == [3]
    assert "emerging markets" in plan.expansions
    assert "stress testing" in plan.expansions


def test_question_wording_maps_to_document_wording():
    plan = understand_query("Is the Global Growth Fund within its concentration limits?")
    assert plan.portfolio_ids == [1]
    assert "single issuer limit" in plan.expansions
    assert plan.search_text.endswith(" ".join(plan.expansions))


def test_intent_picks_documents_to_search_first():
    plan = understand_query("Which sectors face rising regulatory scrutiny?", "regulatory_exposure")
    assert plan.doc_filter == ["FRIIS-DOC-003", "FRIIS-DOC-006"]


def test_same_question_same_plan():
    question = "What diversification rules are recommended for high-risk portfolios?"
    assert understand_query(question) == understand_query(question)
    assert understand_query(question).expansions == sorted(understand_query(question).expansions)
