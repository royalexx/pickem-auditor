"""Independent arithmetic and public CLI checks for fixed-horizon planning."""

from fractions import Fraction
import hashlib
import json
from math import comb
import subprocess
import sys

import pytest


@pytest.fixture
def design():
    return {
        "family_alpha": .2, "target_power": .6, "maximum_independent_n": 10,
        "claims": [{"id": name, "null_rate": .2, "alternative_rate": .75} for name in ("A", "B")],
        "accrual": {"eligible_legs_per_week": 10, "selected_fraction_of_eligible": .25,
                    "gradeable_fraction_of_selected": .5},
        "gradeable_game_sizes_by_date": [[1, 3], [2]], "within_game_icc": [0, .3],
    }


def cli(tmp_path, design):
    path = tmp_path / "assumptions.json"
    original = ((design if isinstance(design, str) else json.dumps(design)) + "\n").encode()
    path.write_bytes(original)
    run = subprocess.run([sys.executable, "-m", "scripts.phase15_tier_power_plan", str(path)],
                         capture_output=True, text=True, check=False)
    assert path.read_bytes() == original
    return run.returncode, json.loads(run.stdout), hashlib.sha256(original).hexdigest()


def test_two_claims_and_unequal_clusters_match_exact_small_control(tmp_path, design):
    status, report, digest = cli(tmp_path, design)
    assert status == 0
    assert report["design_file_sha256"] == digest
    assert report["design"]["per_claim_alpha"] == .1
    assert report["design"]["fixed_looks_per_claim"] == 1

    def tail(n, k, p):
        return sum(comb(n, j) * p**j * (1 - p)**(n - j) for j in range(k, n + 1))

    valid = [(n, k) for n in range(1, 11) for k in range(n + 1)
             if tail(n, k, Fraction(1, 5)) <= Fraction(1, 10)
             and tail(n, k, Fraction(3, 4)) >= Fraction(3, 5)]
    n, k = min(valid)
    estimate = report["claims"]["A"]
    exact = estimate["exact_independent_fixed_n"]
    assert (n, k) == (exact["independent_events"], exact["minimum_hits_for_rejection"]) == (4, 3)
    assert exact["actual_alpha"] == pytest.approx(tail(n, k, Fraction(1, 5)))
    assert exact["achieved_power"] == pytest.approx(tail(n, k, Fraction(3, 4)))
    assert report["claims"]["B"] == estimate
    profile = report["assumed_gradeable_cluster_profile_per_claim"]
    assert (profile["date_clusters_in_profile"], profile["game_clusters_in_profile"]) == (2, 3)
    assert profile["size_weighted_mean_game_size"] == pytest.approx(Fraction(7, 3))
    assert estimate["assumptions_only"][1] == {
        "assumed_within_game_icc": .3, "design_effect_sensitivity": 1.4,
        "approx_gradeable_legs_required": 6, "approx_selected_legs_required": 12,
        "approx_eligible_legs_required": 48, "approx_weeks_required": 5,
    }
    assert report["assumed_weekly_accrual_per_claim"]["gradeable_legs_per_week"] == 1.25
    assert all(value is None for value in report["measured"].values())


def test_zero_yield_and_unattained_search_do_not_invent_accrual(tmp_path, design):
    design["accrual"]["gradeable_fraction_of_selected"] = 0
    _, report, _ = cli(tmp_path, design)
    result = report["claims"]["A"]["assumptions_only"][0]
    assert result["approx_gradeable_legs_required"] == 4
    assert result["approx_selected_legs_required"] is None
    assert result["approx_weeks_required"] is None
    design["maximum_independent_n"] = 3
    status, report, _ = cli(tmp_path, design)
    assert status == 0
    assert report["claims"]["A"]["exact_independent_fixed_n"]["status"] == "not_reached_with_maximum"
    assert report["claims"]["A"]["assumptions_only"][0]["approx_gradeable_legs_required"] is None


@pytest.mark.parametrize("defect", ["sequential", "duplicate", "bad_sizes", "bad_icc", "overlap_rates"])
def test_invalid_or_unsupported_design_is_blocked(tmp_path, design, defect):
    if defect == "sequential":
        design["looks"] = 2
    elif defect == "duplicate":
        design["claims"][1]["id"] = design["claims"][0]["id"]
    elif defect == "bad_sizes":
        design["gradeable_game_sizes_by_date"][1] = [True]
    elif defect == "bad_icc":
        design["within_game_icc"].append(1.01)
    elif defect == "overlap_rates":
        design["claims"][0]["alternative_rate"] = .2
    status, report, _ = cli(tmp_path, design)
    assert status == 1
    assert report["status"] == "BLOCKED"


@pytest.mark.parametrize(("family_alpha", "target", "admitted"), [
    ("0.02", "0.49", True),
    ("0.019999999999999999999999999999", "0.49", False),
    ("0.020000000000000000000000000001", "0.49", True),
    ("0.02", "0.489999999999999999999999999999", True),
    ("0.02", "0.490000000000000000000000000001", False),
])
def test_decimal_boundary_via_cli(tmp_path, design, family_alpha, target, admitted):
    design.update(family_alpha="ALPHA", target_power="TARGET", maximum_independent_n=2)
    for claim in design["claims"]:
        claim.update(null_rate=.10, alternative_rate=.70)
    raw = json.dumps(design).replace('"ALPHA"', family_alpha).replace('"TARGET"', target)
    status, report, _ = cli(tmp_path, raw)
    assert status == 0
    null = Fraction(1, 10)**2
    power = Fraction(7, 10)**2
    assert admitted == (null <= Fraction(family_alpha) / 2 and power >= Fraction(target))
    for result in report["claims"].values():
        exact = result["exact_independent_fixed_n"]
        if admitted:
            assert (exact["independent_events"], exact["minimum_hits_for_rejection"]) == (2, 2)
            assert (exact["actual_alpha"], exact["achieved_power"]) == (float(null), float(power))
        else:
            assert exact["status"] == "not_reached_with_maximum"


@pytest.mark.parametrize(("p0", "p1", "answer"), [
    (.70, .80, 119), (.75, .80, 437), (.80, .85, 365), (.85, .90, 281), (.90, .95, 179),
])
def test_standard_phase15_reference_sizes(tmp_path, design, p0, p1, answer):
    design.update(family_alpha=.05, target_power=.80, maximum_independent_n=5000,
                  claims=[{"id": "A", "null_rate": p0, "alternative_rate": p1}])
    status, report, _ = cli(tmp_path, design)
    assert status == 0
    assert report["claims"]["A"]["exact_independent_fixed_n"]["independent_events"] == answer


def test_precision_bound_and_full_search_without_a_candidate(tmp_path, design):
    design.update(maximum_independent_n=5000, target_power=.8,
                  claims=[{"id": "A", "null_rate": "P0", "alternative_rate": "P1"}])
    raw = json.dumps(design).replace('"P0"', "0.5").replace('"P1"', "0.5" + "0" * 62 + "1")
    status, report, _ = cli(tmp_path, raw)
    assert status == 0
    assert report["claims"]["A"]["exact_independent_fixed_n"]["status"] == "not_reached_with_maximum"
    bad = raw.replace("0.5" + "0" * 62 + "1", "1e-65")
    status, report, _ = cli(tmp_path, bad)
    assert status == 1
    assert "PROBABILITY_PRECISION_EXCEEDS_64_PLACES" in report["reason"]
