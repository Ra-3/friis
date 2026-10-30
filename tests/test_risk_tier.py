import pytest

from friis.tools.risk_tier import risk_tier


@pytest.mark.parametrize(
    ("score", "tier", "cap"),
    [
        (0, 1, 12),
        (25, 1, 12),
        (26, 2, 10),
        (45, 2, 10),
        (46, 3, 8),
        (65, 3, 8),
        (66, 4, 5),
        (80, 4, 5),
        (81, 5, 2),
        (100, 5, 2),
    ],
)
def test_score_maps_to_doc007_tier_and_cap(score, tier, cap):
    result = risk_tier(score)
    assert (result.tier, result.max_position_pct) == (tier, cap)
    assert result.source == "FRIIS-DOC-007 §2"


@pytest.mark.parametrize("score", [-1, 101])
def test_out_of_range_score_is_rejected(score):
    with pytest.raises(ValueError):
        risk_tier(score)
