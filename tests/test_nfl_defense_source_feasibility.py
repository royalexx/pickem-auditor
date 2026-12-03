from scripts.nfl_defense_source_feasibility import defensive_volume_proxy, tackle_credits


def test_exact_credit_sum_requires_three_distinct_components():
    good = {"def_tackles_solo": "4", "def_tackles_with_assist": "1",
            "def_tackle_assists": "2", "def_tackles": "99", "def_sacks": "2"}
    assert tackle_credits(good) == 7
    assert tackle_credits({**good, "def_tackle_assists": ""}) is None
    assert tackle_credits({**good, "def_tackle_assists": "-1"}) is None
    assert tackle_credits(dict.fromkeys(good, "0")) == 0


def test_weekly_attempt_proxy_requires_explicit_sacks():
    good = {"attempts": "30", "carries": "25", "sacks_suffered": "4"}
    assert defensive_volume_proxy(good) == 59
    assert defensive_volume_proxy({**good, "sacks_suffered": ""}) is None
