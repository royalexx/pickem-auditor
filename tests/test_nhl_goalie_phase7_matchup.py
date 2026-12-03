"""Tests for the new goalie matchup research replay."""

import json
from pathlib import Path
import subprocess
import sys

from research.nhl_goalie_phase7.matchup_replay import Starter, replay


def test_target_toi_and_team_shots_do_not_change_same_game_predictions():
    def game(day, team_shots, seconds):
        return f"2026-10-{day}", str(day), {"A": team_shots, "B": 28}, [
            Starter("A", "1", seconds, 29, 26), Starter("B", "2", 3600, 28, 25)]
    history = [game(25, 23, 3600), game(26, 29, 3500)]
    first = replay(history + [game(27, 30, 2800)])
    changed = replay(history + [game(27, 100, 1300)])
    assert first == changed
    assert first["paired_starts"] == 2


def test_public_cli_reproduces_pinned_archived_results():
    result = subprocess.check_output(
        [sys.executable, "-m", "research.nhl_goalie_phase7.matchup_replay"], text=True)
    saved = Path("research/nhl_goalie_phase7/matchup_result.json").read_text()
    assert json.loads(result) == json.loads(saved)
