from collections import Counter

import pytest

from scripts.nfl_signed_receiving_yards import compound, marks, signed_score


def test_signed_mark_rounding_conserves_totals_and_keeps_accounting_exclusion():
    assert marks(3, -4) == Counter({-1: 2, -2: 1})
    assert marks(2, 0) == Counter({0: 2})
    assert marks(0, 0) == Counter()
    with pytest.raises(ValueError, match="zero catches"):
        marks(0, 10)


def test_compound_preserves_zero_and_negative_outcomes():
    low, pmf = compound([.5, .5], {-2: 1, 1: 1})
    assert low == -2
    assert pmf == pytest.approx([.25, 0, .5, .25])
    metrics = signed_score((low, pmf), -2)
    assert metrics["p_zero"] == .5
    assert metrics["log_loss"] == pytest.approx(1.38629436112)


def test_signed_crps_outside_support_includes_exact_distance():
    law = compound([1.], {1: 1})
    for actual in (-3, 3):
        result = signed_score(law, actual)
        assert result["crps"] == pytest.approx(3)
        assert result["log_loss"] is None
