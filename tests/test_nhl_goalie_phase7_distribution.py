"""Numerical and admission checks for a checksum-pinned synthetic goalie bank."""
from dataclasses import replace
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from research.nhl_goalie_phase7.distribution import GoalieIdentity, load_goalie_distribution
from scripts import nhl_context_data
from scripts.c03_context_cohorts import canonical

ROOT = Path(__file__).parent / "fixtures" / "nhl_goalie_phase7_bank_v1"
DIGEST = "20d9452a127cd8bd9ce7d6a52dc31951045f3e777a7f2d050828e85b78e1a84d"
IDENTITY = GoalieIdentity("fixture-event", "TST", "OPP", "fixture-goalie")


def reference_mass(shots, saves):
    """Direct two-case summation with integer-shape NB coefficients."""
    first = (0.5 ** (shots + 1)) * math.comb(shots, saves) * 0.5**shots
    second = (shots + 1) * 0.4**2 * 0.6**shots * math.comb(shots, saves)
    second *= 0.75**saves * 0.25**(shots - saves)
    return (first + second) / 2


class GoalieDistributionTests(unittest.TestCase):
    def setUp(self):
        self.raw = (ROOT / "bank.json").read_bytes()

    def load(self, change=None, *, expected=IDENTITY, digest=DIGEST):
        raw = self.raw
        if change is not None:
            packet = json.loads(raw)
            change(packet)
            raw = canonical(packet)
            digest = sha256(raw).hexdigest()
        return load_goalie_distribution(raw, expected_sha256=digest,
                                       expected_identity=expected, source_root=ROOT)

    def test_joint_count_mass_preserves_paired_exposure_and_conversion(self):
        result = self.load()
        self.assertEqual(result.status, "FIXTURE_DISTRIBUTION_READY")
        self.assertEqual(result.input_sha256, DIGEST)
        self.assertIsNone(result.start_probability)
        self.assertEqual(result.conditioning, "conditional_on_starting")
        law = result.distribution
        for shots in range(6):
            for saves in range(shots + 1):
                self.assertAlmostEqual(law.joint_mass(shots, saves), reference_mass(shots, saves), places=14)
        self.assertEqual(law.joint_mass(4, 5), 0)
        self.assertEqual(law.expected_goalie_seconds, 2700)
        self.assertEqual(law.expected_shots_faced, 2)
        self.assertEqual(law.expected_saves, 1.375)

    def test_marginals_match_direct_joint_sums_without_tail_truncation(self):
        law = self.load().distribution
        joint = [(n, k, reference_mass(n, k)) for n in range(150) for k in range(n + 1)]
        for stat, index in (("shots_faced", 0), ("saves", 1)):
            for line in (0, 2, 2.5):
                with self.subTest(stat=stat, line=line):
                    result = law.probabilities(stat, line)
                    self.assertAlmostEqual(result.over, math.fsum(r[2] for r in joint if r[index] > line), places=13)
                    self.assertAlmostEqual(result.under, math.fsum(r[2] for r in joint if r[index] < line), places=13)
                    self.assertAlmostEqual(result.push, math.fsum(r[2] for r in joint if r[index] == line), places=13)
        self.assertGreater(law.probabilities("saves", 80).over, 0)
        self.assertEqual(law.probabilities("saves", 2.5).push, 0)

    def test_exact_zero_and_all_save_rate_endpoints(self):
        def change(packet):
            packet["scenarios"] = packet["scenarios"][:1]
            packet["scenarios"][0]["conditional_save_probability"] = 0

        law = self.load(change).distribution
        self.assertEqual(law.probabilities("saves", 0).push, 1)
        self.assertEqual(law.joint_mass(1, 1), 0)
        self.assertAlmostEqual(law.joint_mass(1, 0), 0.25)

        def all_saves(packet):
            change(packet)
            packet["scenarios"][0]["conditional_save_probability"] = 1

        law = self.load(all_saves).distribution
        self.assertEqual(law.probabilities("saves", 1), law.probabilities("shots_faced", 1))
        self.assertEqual(law.joint_mass(2, 1), 0)

    def test_saves_marginal_matches_existing_context_engine_at_frozen_draw_seam(self):
        import numpy as np
        from scipy.special import logit

        with patch.dict(sys.modules, {"nhl_context_data": nhl_context_data}):
            from scripts.nhl_context_model import forecast

        scenarios = json.loads(self.raw)["scenarios"]
        goalie = np.array([s["goalie_seconds"] / 60 for s in scenarios])
        duration = np.array([s["game_seconds"] / 60 for s in scenarios])
        log_rate = np.log([s["shots_per_minute"] for s in scenarios])
        probability = np.array([s["conditional_save_probability"] for s in scenarios])
        arrays = {
            "population_workload": logit((goalie + .05) / (duration + .1))[:, None],
            "population_log_rate": log_rate[:, None],
            "player_effect": np.zeros((2, 1, 2)),
            "team_effect": np.zeros((2, 2, 2)),
            "season_effect": np.zeros((2, 1, 2)),
            "beta_workload": np.zeros((2, 3)),
            "beta_volume": np.zeros((2, 3)),
            "workload_sigma": np.zeros(2),
            "volume_dispersion": np.array([s["volume_dispersion"] for s in scenarios]),
            "population_logit_save": logit(probability),
            "save_concentration": np.full(2, 4),
        }
        picks = np.tile([0, 1], 50)
        rng = Mock()
        rng.integers.return_value = picks
        rng.choice.return_value = duration[picks]
        rng.normal.side_effect = lambda mean, _: mean
        rng.beta.side_effect = lambda a, b: a / (a + b)
        packet = json.loads(self.raw)
        start = packet["event_start_at"]
        data = {"market": "saves", "cutoff_exclusive": packet["model_cutoff_at"], "players": [IDENTITY.player_id],
                "teams": [IDENTITY.team_id, IDENTITY.opponent_id], "seasons": ["fixture"],
                "player_position": {IDENTITY.player_id: 0}, "positions": ["G"],
                "availability_policy": "fixture", "feature_names": ["a", "b", "c"],
                "center": np.zeros(3), "scale": np.ones(3), "feature_set": "base",
                "training_game_durations": list(enumerate(duration)), "source_digest": DIGEST}
        matchup = {"game_id": IDENTITY.event_id, "team": IDENTITY.team_id,
                   "opponent": IDENTITY.opponent_id, "home": True, "season": "fixture", "start_time": start}
        features = {"computed_before": start, "names": data["feature_names"],
                    "availability_policy": "fixture", "values": [0, 0, 0],
                    "identity": {"game_id": IDENTITY.event_id, "team": IDENTITY.team_id,
                                 "opponent": IDENTITY.opponent_id, "home": True,
                                 "player_id": IDENTITY.player_id, "position": "G"}}
        cache = {"count": 2, "arrays": arrays, "source_digest": DIGEST}
        law = self.load().distribution
        with patch("numpy.random.default_rng", return_value=rng), patch("scipy.stats.nbinom.rvs", return_value=np.zeros(100)):
            legacy = forecast(None, data, matchup=matchup, player_id=IDENTITY.player_id,
                              features=features, line=2, diagnostic={"posterior_sampling_ok": True},
                              draws=100, cache=cache)
        actual = law.probabilities("saves", 2)
        self.assertAlmostEqual(actual.over, legacy["q_over"], places=14)
        self.assertAlmostEqual(actual.under, legacy["q_under"], places=14)
        self.assertAlmostEqual(actual.push, legacy["q_push"], places=14)
        self.assertAlmostEqual(law.expected_shots_faced, legacy["expected_shots_faced"], places=14)

    def test_starter_and_input_provenance_abstentions(self):
        cases = [
            (self.load(expected=replace(IDENTITY, event_id="wrong-event")), "GOALIE_BANK_IDENTITY_MISMATCH"),
            (self.load(digest="0" * 64), "SCENARIO_DIGEST_MISMATCH"),
            (self.load(lambda p: p["source_claims"].pop()), "NHL_STARTING_GOALIE_UNVERIFIED"),
            (self.load(lambda p: p.update(source_class="original")), "ORIGINAL_SCENARIOS_NOT_ADMITTED"),
            (self.load(lambda p: p.update(generated_at=p["event_start_at"])), "SCENARIO_AFTER_PUCK_DROP"),
            (self.load(lambda p: p.update(model_version="unverified")), "GOALIE_BANK_MODEL_UNSUPPORTED"),
            (self.load(lambda p: p.update(conditioning="unconditional")), "GOALIE_CONDITION_OR_COUNT_SCOPE_INVALID"),
        ]
        for result, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(result.status, "ABSTAIN")
                self.assertEqual(result.reason, reason)
                self.assertIsNone(result.distribution)

    def test_invalid_components_and_outcome_injection_abstain(self):
        cases = [
            ({"goalie_seconds": 0}, "GOALIE_EXPOSURE_INVALID"),
            ({"goalie_seconds": 3601}, "GOALIE_EXPOSURE_INVALID"),
            ({"shots_per_minute": -1}, "GOALIE_BANK_PARAMETER_INVALID"),
            ({"volume_dispersion": True}, "invalid_number:volume_dispersion"),
            ({"conditional_save_probability": 1.1}, "GOALIE_BANK_PARAMETER_INVALID"),
            ({"actual_saves": 25}, "GOALIE_BANK_COMPONENT_FIELDS_INVALID"),
        ]
        for fields, reason in cases:
            with self.subTest(fields=fields):
                result = self.load(lambda p: p["scenarios"][0].update(fields))
                self.assertEqual(result.reason, reason)
                self.assertIsNone(result.distribution)
