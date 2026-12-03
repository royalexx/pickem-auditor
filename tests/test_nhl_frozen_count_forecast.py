import json
import subprocess
import sys

import pytest

from research.nhl_frozen_count.forecast import BLOCKS, SOG, forecast_packet


def packet(stat, features):
    return dict(game_id="fixture", player_id="1", team="A", opponent="B", stat=stat,
                game_date="2027-01-03", latest_play_date="2027-01-01",
                start_at="2027-01-04T00:00:00Z", as_of="2027-01-03T23:00:00Z",
                latest_play_at="2027-01-02T03:00:00Z", features=features)


def test_offline_cli_emits_sog_laws(tmp_path):
    path = tmp_path / "packet.json"
    path.write_text(json.dumps(packet(SOG, dict(histogram=[[0, 2], [3, 2]], sample_size=4))))
    cmd = [sys.executable, "-m", "research.nhl_frozen_count.forecast", str(path)]
    first = subprocess.check_output(cmd)
    assert first == subprocess.check_output(cmd)
    row = json.loads(first)
    assert row["status"] == "FORECAST"
    assert row["challenger"]["weights"] == [.9, .1]
    assert row["challenger"]["components"][1]["shape"] == 6.5
    assert row["participation_probability"] is None


def test_blocks_and_abstention():
    features = dict(prior=[dict(count=2, toi=20)] * 5, role="D", team_blocks=[16] * 5,
                    opponent_pressure=[40] * 5, peer_rate=.1, league_blocks=16, league_pressure=40)
    row = forecast_packet(packet(BLOCKS, features))
    assert row["challenger"] == dict(family="negative_binomial", shape=16., p=160/180)
    assert row["comparator"]["histogram"] == [(2, 5)]
    assert forecast_packet(packet(BLOCKS, dict(features, actual=2)))["status"] == "ABSTAIN"
    stale = dict(packet(BLOCKS, features), latest_play_date="2026-11-01")
    assert forecast_packet(stale)["reason"] == "STALE_PLAYER_HISTORY"
    with pytest.raises(ValueError, match="UNEXPECTED_INPUT_FIELDS"):
        forecast_packet(dict(packet(BLOCKS, features), outcome=2))
