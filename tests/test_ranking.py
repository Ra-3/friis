"""Deterministic ranking: fusion, diversity, small-to-big and the retrieval grade."""

from friis.retrieval.ranking import (
    expand_to_parents,
    grade_retrieval,
    mmr_select,
    reciprocal_rank_fusion,
)


def test_rrf_rewards_chunks_found_by_both_searches():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "c", "d"]])
    assert [chunk for chunk, _ in fused] == ["b", "c", "a", "d"]


def test_rrf_ties_break_on_chunk_id_and_ignore_list_order():
    rankings = [["x", "y"], ["y", "x"]]
    assert reciprocal_rank_fusion(rankings) == reciprocal_rank_fusion(rankings[::-1])
    assert [chunk for chunk, _ in reciprocal_rank_fusion(rankings)] == ["x", "y"]


def test_mmr_skips_a_near_duplicate():
    same = {frozenset({"doc2-s4-high", "doc2-s4-high-copy"})}

    def similarity(a: str, b: str) -> float:
        return 1.0 if frozenset({a, b}) in same else 0.0

    candidates = [("doc2-s4-high", 0.90), ("doc2-s4-high-copy", 0.89), ("doc1-s3-tech", 0.60)]
    assert mmr_select(candidates, similarity, k=2) == ["doc2-s4-high", "doc1-s3-tech"]


def test_small_to_big_returns_each_table_once_in_rank_order():
    parent_of = {"t4-row-high": "doc2-table4", "t4-row-low": "doc2-table4", "s2-clause": None}
    assert expand_to_parents(["t4-row-high", "s2-clause", "t4-row-low"], parent_of) == [
        "doc2-table4",
        "s2-clause",
    ]


def test_retrieval_grade():
    assert grade_retrieval([0.9, 0.8, 0.7, 0.1], threshold=0.5) == "correct"
    assert grade_retrieval([0.9, 0.2], threshold=0.5) == "ambiguous"
    assert grade_retrieval([0.3, 0.2], threshold=0.5) == "incorrect"


# Added after mutation testing: exact values, not just the order.


def test_fusion_scores_are_exactly_the_sum_of_reciprocal_ranks_counted_from_one():
    fused = dict(reciprocal_rank_fusion([["c7", "c2", "c9"], ["c2", "c4", "c7"]]))
    assert fused == {
        "c2": round(1 / 62 + 1 / 61, 10),
        "c7": round(1 / 61 + 1 / 63, 10),
        "c4": round(1 / 62, 10),
        "c9": round(1 / 63, 10),
    }


def test_two_strong_chunks_are_ambiguous_and_a_score_at_the_threshold_counts():
    assert grade_retrieval([0.9, 0.8, 0.1], threshold=0.5) == "ambiguous"
    assert grade_retrieval([0.5, 0.5, 0.5], threshold=0.5) == "correct"


def test_mmr_breaks_ties_by_chunk_id_whatever_the_input_order():
    # Determinism (SLO 20): equal scores must not fall back on the order the search
    # happened to return. Found by mutation testing, where only random inputs covered it.
    def no_similarity(a: str, b: str) -> float:
        return 0.0

    assert mmr_select([("b", 0.5), ("a", 0.5), ("c", 0.5)], no_similarity, k=2) == ["a", "b"]
    assert mmr_select([("c", 0.5), ("b", 0.5), ("a", 0.5)], no_similarity, k=3) == ["a", "b", "c"]
