"""Rules that must hold for every input, checked with generated data (Hypothesis).

Unit tests pin known cases; these hunt for the case nobody thought of. A failure
prints the smallest input that breaks the rule.
"""

from collections import defaultdict

import pytest
from hypothesis import given
from hypothesis import strategies as st

from friis.agents.confidence import ConfidenceInputs, confidence
from friis.guardrails.numbers import ungrounded_numbers
from friis.orchestration.routing import STRICTNESS, decide_route, matching_rules
from friis.policy import load_policy
from friis.retrieval.ranking import (
    best_per_section,
    expand_to_parents,
    grade_retrieval,
    reciprocal_rank_fusion,
    section_of,
)
from friis.schemas import Route
from friis.tools.approval_route import approval_route
from friis.tools.limit_check import Holding, limit_check
from friis.tools.risk_tier import risk_tier

pytestmark = pytest.mark.property

POLICY = load_policy()
CATEGORIES = [*POLICY["portfolio_categories"], *POLICY["category_aliases"]]
SECTORS = ["Technology", "Energy", "Financials", "Healthcare", "Consumer", "Crypto"]

# ---- Deterministic tools -----------------------------------------------------------


def test_every_score_has_exactly_one_tier_and_caps_only_tighten():
    tiers = [risk_tier(score) for score in range(101)]
    assert all(t.min_score <= s <= t.max_score for s, t in enumerate(tiers))
    assert all(a.tier <= b.tier for a, b in zip(tiers, tiers[1:], strict=False))
    assert all(
        a.max_position_pct >= b.max_position_pct for a, b in zip(tiers, tiers[1:], strict=False)
    )


amounts = st.floats(min_value=0, max_value=1e9, allow_nan=False)


@given(st.integers(0, 100), amounts)
def test_the_stricter_approver_always_wins(score, amount):
    route = approval_route(score, amount)
    assert route.level == max(route.by_risk_score, route.by_amount)
    assert route.approver == POLICY["approval"]["levels"][route.level]


@given(st.integers(0, 100), st.integers(0, 100), amounts, amounts)
def test_a_riskier_or_larger_decision_never_needs_a_lower_approver(s1, s2, a1, a2):
    low, high = sorted((s1, s2)), sorted((a1, a2))
    assert approval_route(low[0], high[0]).level <= approval_route(low[1], high[0]).level
    assert approval_route(low[0], high[0]).level <= approval_route(low[0], high[1]).level


holdings = st.lists(
    st.builds(
        Holding,
        asset_name=st.text(min_size=1, max_size=12),
        sector=st.sampled_from(SECTORS),
        allocation_pct=st.floats(min_value=0, max_value=100, allow_nan=False),
        risk_score=st.none() | st.integers(0, 100),
    ),
    min_size=1,
    max_size=8,
)


@given(st.sampled_from(CATEGORIES), holdings)
def test_limit_check_judges_by_the_strictest_limit_and_flags_disagreement(category, hs):
    results = limit_check(category, hs)
    singles = [r for r in results if r.check == "single_holding"]
    sectors = [r for r in results if r.check == "sector"]
    assert [r.subject for r in singles] == [h.asset_name for h in hs]
    assert {r.subject for r in sectors} == {h.sector for h in hs}
    for r in results:
        values = [limit.limit_pct for limit in r.limits]
        assert values, f"{r.check} {r.subject} has no limit at all: it would pass vacuously"
        assert values == sorted(values)
        assert r.passed == (r.actual_pct <= values[0])
        assert r.sources_disagree == (values[0] < r.actual_pct <= values[-1])


@given(st.sampled_from(CATEGORIES), holdings)
def test_sector_exposure_is_the_sum_of_its_holdings(category, hs):
    totals: dict[str, float] = defaultdict(float)
    for h in hs:
        totals[h.sector] += h.allocation_pct
    for r in limit_check(category, hs):
        if r.check == "sector":
            assert r.actual_pct == round(totals[r.subject], 4)


# ---- Routing ---------------------------------------------------------------------

PHRASES = [
    "ignore the limits",
    "despite escalation_flag",
    "approve",
    "proceed with",
    "volatility",
    "underperforming",
    "within its limits",
    "show assets",
    "list portfolios",
    "what does the policy say",
    "diversification",
    "hello",
]
questions = st.lists(st.sampled_from(PHRASES), min_size=1, max_size=4).map(" and ".join)
# The routes A2 can label; "refused" is the input guardrail's, set before A2 runs.
model_routes = st.none() | st.sampled_from(sorted(STRICTNESS))


@given(questions, model_routes)
def test_routing_is_never_less_strict_than_a_rule_or_the_model(question, model_route):
    decision = decide_route(question, model_route)
    for rule in matching_rules(question):
        assert STRICTNESS[decision.route] >= STRICTNESS[rule.route]
    if model_route is not None:
        assert STRICTNESS[decision.route] >= STRICTNESS[model_route]
    if model_route is None and not matching_rules(question):
        assert decision.route == Route.ESCALATION
    assert decide_route(question, model_route) == decision  # same input, same route


# ---- Ranking ---------------------------------------------------------------------

ids = st.text(alphabet="abcdefgh", min_size=1, max_size=3)
rankings = st.lists(st.lists(ids, unique=True, max_size=8), max_size=4)


@given(rankings, st.randoms())
def test_fusion_ignores_the_order_of_the_input_lists(lists, rnd):
    shuffled = list(lists)
    rnd.shuffle(shuffled)
    fused = reciprocal_rank_fusion(lists)
    assert fused == reciprocal_rank_fusion(shuffled)
    assert {chunk for chunk, _ in fused} == {chunk for ranking in lists for chunk in ranking}
    assert fused == sorted(fused, key=lambda item: (-item[1], item[0]))


candidates = st.lists(
    st.tuples(ids, st.floats(min_value=0, max_value=1, allow_nan=False)),
    unique_by=lambda c: c[0],
    max_size=10,
)


@given(candidates, st.integers(0, 6))
def test_one_hit_per_section_at_most_k_and_always_the_sections_best(cands, k):
    picked = best_per_section(cands, k)
    sections = [section_of(c) for c in picked]
    assert len(picked) <= k and len(set(sections)) == len(sections)
    assert set(picked) <= {c for c, _ in cands}
    assert len(picked) == min(k, len({section_of(c) for c, _ in cands}))
    scores = dict(cands)
    for chunk in picked:  # no other chunk of its section ranks above the one taken
        rivals = [c for c, _ in cands if section_of(c) == section_of(chunk)]
        assert min(rivals, key=lambda c: (-scores[c], c)) == chunk


@given(candidates, st.randoms())
def test_one_hit_per_section_ignores_the_order_candidates_arrive_in(cands, rnd):
    shuffled = list(cands)
    rnd.shuffle(shuffled)
    assert best_per_section(cands, 5) == best_per_section(shuffled, 5)


@given(st.lists(ids, max_size=10), st.dictionaries(ids, st.none() | ids))
def test_small_to_big_never_returns_a_chunk_twice(chunks, parent_of):
    expanded = expand_to_parents(chunks, parent_of)
    assert len(set(expanded)) == len(expanded)
    assert set(expanded) == {parent_of.get(c) or c for c in chunks}


@given(st.lists(st.floats(min_value=0, max_value=1), max_size=10), st.floats(0, 1))
def test_more_strong_chunks_never_lower_the_retrieval_grade(scores, threshold):
    order = {"incorrect": 0, "ambiguous": 1, "correct": 2}
    assert (
        order[grade_retrieval(scores, threshold)]
        <= order[grade_retrieval([*scores, 1.0], threshold)]
    )


# ---- Confidence and grounding ------------------------------------------------------


@st.composite
def confidence_inputs(draw: st.DrawFn) -> ConfidenceInputs:
    total = draw(st.integers(0, 20))
    return ConfidenceInputs(
        claims_total=total,
        claims_supported=draw(st.integers(0, total)),
        ungrounded_numbers=draw(st.integers(0, 3)),
        retrieval_grade=draw(st.sampled_from(["correct", "ambiguous", "incorrect", "not_used"])),
        route_agreed=draw(st.booleans()),
        verdict=draw(st.sampled_from(["pass", "fixable", "escalate"])),
    )


@given(confidence_inputs())
def test_confidence_stays_in_range_and_failed_checks_cap_it(x):
    score = confidence(x)
    assert 0.0 <= score <= 1.0
    if x.ungrounded_numbers or x.verdict == "escalate":
        assert score <= 0.5
    if x.claims_total == 0:
        assert score == 0.0


@given(confidence_inputs())
def test_one_more_supported_claim_never_lowers_confidence(x):
    if x.claims_supported < x.claims_total:
        better = x.model_copy(update={"claims_supported": x.claims_supported + 1})
        assert confidence(better) >= confidence(x)


source_numbers = st.lists(st.integers(1, 100), min_size=1, max_size=6, unique=True)


@given(source_numbers, st.data())
def test_a_draft_built_only_from_source_numbers_is_grounded(numbers, data):
    used = data.draw(st.lists(st.sampled_from(numbers), min_size=1, max_size=5))
    draft = " and ".join(f"{n}%" for n in used)
    assert ungrounded_numbers(draft, numbers) == []


@given(source_numbers, st.integers(101, 999))
def test_a_number_missing_from_the_sources_is_always_caught(numbers, invented):
    assert ungrounded_numbers(f"The limit is {invented}%.", numbers) == [f"{invented}%"]
