"""Numeric grounding: a number in a draft must appear in a source."""

from friis.guardrails.numbers import extract_numbers, ungrounded_numbers

# The worked example (blueprint §6): limit_check results and the clauses it cites.
TOOL_RESULTS = [15.7, 25, 8.5, 7.2, 5, 12]
DRAFT = (
    "Technology is 15.7%, within its 25% cap (FRIIS-DOC-001 §3). Apple (8.5%) and "
    "Microsoft (7.2%) exceed DOC-001's 5% issuer limit but sit within DOC-002's 12% (E8)."
)


def test_worked_example_is_fully_grounded():
    assert ungrounded_numbers(DRAFT, TOOL_RESULTS) == []


def test_an_invented_number_is_caught():
    assert ungrounded_numbers(DRAFT.replace("7.2%", "7.4%"), TOOL_RESULTS) == ["7.4%"]


def test_identifiers_are_not_quantities():
    assert extract_numbers("See FRIIS-DOC-007 §3-4, trigger E2, conflict P1, GQ-009.") == []


def test_currency_and_text_sources():
    assert ungrounded_numbers("Market value $21,250,000.", ["market_value: 21250000"]) == []
