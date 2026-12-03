import numpy as np
import pytest

from research.nba_ws2.early_count_tuning import choose, scored, transform
from research.nba_ws2.offline_forecast import mixture, poisson
from research.nba_ws2.prior_assist_pool import score_model


def test_frozen_ties_and_same_mean_mixture():
    assert choose({0.: 1., .5: 1., 1.: 1. + 5e-11}) == 1.
    assert choose({0.: .99, .5: .99, 1.: 1.}) == 0.
    laws = {"prior_pool": mixture((1., 5.)), "same_mean_poisson": poisson(3.)}
    assert transform("assists", laws, .5)["rates"] == (1., 5., 3., 3.)
    assert transform("rebounds", laws, 0.) == laws["same_mean_poisson"]
    with pytest.raises(ValueError, match="outside"):
        transform("assists", laws, .75)


def test_nb_transform_preserves_mean_and_scales_extra_variance():
    laws = {"matched_moment_nb": {"family": "negative_binomial", "shape": 4., "probability": .25}}
    result = transform("points", laws, 1.5)
    mean = result["shape"] * (1 - result["probability"]) / result["probability"]
    assert mean == pytest.approx(12)
    assert mean ** 2 / result["shape"] == pytest.approx(54)
    limit = {"matched_moment_nb": poisson(0.)}
    assert transform("points", limit, 1.5) == limit["matched_moment_nb"]


def test_vector_metrics_match_reference_and_keep_structural_zero():
    laws = [mixture((1., 4.)), mixture((3., 5.))]
    block = [("2018-01-01", str(i), i, {"test": law, "same_law": law})
             for i, law in enumerate(laws)]
    result = scored(block, 8)
    expected = score_model(np.asarray([law["rates"] for law in laws]), np.array([0, 1]))
    assert result["test"] == pytest.approx(expected)
    assert np.array_equal(result["test"], result["same_law"])
    assert np.isinf(scored([("2018-01-01", "g", 1, {"zero": poisson(0.)})], 8)["zero"][0, 1])


def test_lock_preserves_all_named_candidates_and_checks_prior_hash(tmp_path):
    import gzip
    import json
    from research.nba_ws2.early_count_tuning import DECADE, lock, source_hash

    source, target = tmp_path / "source.gz", tmp_path / "lock.gz"
    with gzip.open(source, "wt") as stream:
        manifest = {"kind": "manifest", "stat": "assists", "inputs": dict.fromkeys(map(str, DECADE), "hash")}
        laws = {"prior_pool": mixture((1., 5.)), "same_mean_poisson": poisson(3.)}
        game = {"kind": "game", "day": "2016-11-06", "game_id": "g", "state_sha256": "state",
                "forecasts": [{"team": "BOS", "player_id": "p", "laws": laws},
                              {"team": "BOS", "player_id": "q", "laws": {}}]}
        for row in (manifest, game):
            stream.write(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="artifact hash"):
        lock("assists", source, {"setting": .5}, "wrong", target)
    digest = lock("assists", source, {"setting": .5}, source_hash(source), target)
    assert source_hash(target) == digest
    with gzip.open(target, "rt") as stream:
        _, selected = list(map(json.loads, stream))
    assert selected["confidence"] is None
    assert selected["forecasts"] == [["BOS", "p", {"family": "equal_weight_poisson_mixture",
                                                   "rates": [1., 5., 3., 3.]}],
                                      ["BOS", "q", None]]


def test_full_evaluation_serializes_paired_wins(tmp_path, monkeypatch):
    import gzip
    import json
    from research.nba_ws2 import early_count_tuning as tuning
    from research.nba_ws2.sequential_count_replay import input_rows

    monkeypatch.setattr(tuning, "DECADE", (2017,))
    (tmp_path / "assists").mkdir()
    shard = tmp_path / "assists" / "2017.jsonl.gz"
    with gzip.open(shard, "wt") as stream:
        stream.write(json.dumps({"sport": "NBA", "stat": "assists", "season": "2017",
                                 "game_id": "g", "player_id": "p", "team": "BOS",
                                 "workload": 25, "value": 3}) + "\n")
    _, manifest = input_rows(tmp_path, "assists", [2017])
    prior = tmp_path / "prior.gz"
    with gzip.open(prior, "wt") as stream:
        laws = {"prior_pool": mixture((1., 5.)), "same_mean_poisson": poisson(3.)}
        for row in (
            {"kind": "manifest", "stat": "assists", "inputs": manifest},
            {"kind": "game", "day": "2016-11-06", "game_id": "g", "state_sha256": "state",
             "forecasts": [{"team": "BOS", "player_id": "p", "laws": laws}]},
        ):
            stream.write(json.dumps(row) + "\n")
    result = tuning.evaluate(tmp_path, "assists", prior, {"setting": 1.},
                             tuning.source_hash(prior), tmp_path / "locked.gz")
    assert result["pairs"]["early_tuned__vs__prior_pool"]["game_ties"] == 1
    json.dumps(result, allow_nan=False)
