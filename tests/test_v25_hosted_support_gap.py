"""Checks for the read-only support diagnostic with a two-point reference."""

import pytest

from v2.hosted_score_audit import verified_support_gap


@pytest.mark.parametrize(("actual", "expected"), [
    (1, ("below_support", -1)),
    (5, ("above_support", 1)),
    (3, ("internal_zero_mass", 1)),
])
def test_gap_against_two_point_reference(actual, expected):
    forecast = {"histogram": [[2, 1], [4, 1]], "sample_size": 2}
    # E|X-y| - 0.5 E|X-X'| for equal mass at 2 and 4.
    crps = (abs(2 - actual) + abs(4 - actual)) / 2 - .5
    grade = {"actual": actual, "status": "SCORED", "crps": crps,
             "log_loss": None, "infinite_log_loss": True}
    assert verified_support_gap(forecast, grade, actual)[1] == expected


@pytest.mark.parametrize(("status", "actual", "crps"), [
    ("NO_EXPLICIT_PLAYED_STAT", 1, 1.5), ("SCORED", 5, 1.5), ("SCORED", 1, 2),
])
def test_unverified_or_ungraded_row_is_rejected(status, actual, crps):
    grade = {"actual": actual, "status": status, "crps": crps,
             "log_loss": None, "infinite_log_loss": True}
    with pytest.raises(ValueError, match="UNVERIFIED"):
        verified_support_gap({"histogram": [[2, 1], [4, 1]], "sample_size": 2}, grade, 1)
