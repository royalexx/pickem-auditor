import math

import pytest

from research.nhl_goalie_integrated.joint_replay import integrate_slate, observed_score
from research.nhl_goalie_integrated.model import CountArm, IntegratedStart


def test_all_named_goalies_are_emitted_even_when_a_count_law_is_missing():
    start = {"game": "g", "team": "A", "named_candidates": ["1", "2"],
             "models": {"0.0": {"1": .4, "2": .4, "other": .2}}}
    counts = [{"gid": "g", "team": "A", "player": "1", "conditioning": "starter", "models": ["arma", "armb"]}]
    row, = integrate_slate({("g", "A")}, [start], counts)
    assert row["named_counts"] == {"1": ["arma", "armb"], "2": None}
    assert row["starts"]["other"] == .2
    with pytest.raises(ValueError, match="Incomplete"):
        integrate_slate({("g", "A"), ("g", "B")}, [start], counts)


def test_coarsened_states_and_unobserved_counts_have_distinct_denominators():
    law = IntegratedStart({"1": .4, "2": .4, "other": .2},
                          {"1": (CountArm(4., .65, .8), CountArm(4., .72, .8))})
    status, missing = observed_score(law, "1", None)
    assert status == "COUNT_OUTCOME_UNKNOWN"
    assert set(missing) == {"start"}
    for player, probability in (("2", .4), ("9", .2)):
        _, coarsened = observed_score(law, player, (1, 1))
        assert set(coarsened) == {"start", "coarsened_joint"}
        assert coarsened["coarsened_joint"]["history"] == -math.log(probability)
    status, complete = observed_score(law, "1", (3, 2))
    assert status == "COMPLETE"
    for model in ("history", "joint_50_50"):
        assert complete["complete_joint"][model] == pytest.approx(
            complete["complete_start"][model] + complete["conditional_joint"][model])
    assert observed_score(law, None, None) == ("START_OUTCOME_UNKNOWN", {})
