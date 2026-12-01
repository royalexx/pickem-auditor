from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from research.v25_forward import nfl


class ScoreboardBindingTests(unittest.TestCase):
    def test_event_binds_to_fresh_archived_scoreboard(self):
        kickoff = datetime(2026, 12, 7, 1, 15, tzinfo=timezone.utc)
        observed = kickoff - nfl.FORWARD_WINDOW_OPEN
        teams = [
            {"homeAway": side, "team": {"id": str(num), "abbreviation": abbr}}
            for side, num, abbr in (("home", 1, "ATL"), ("away", 2, "BUF"))
        ]
        board = {"events": [{"id": "401873094", "date": kickoff.isoformat(), "competitions": [{
            "date": kickoff.isoformat(), "competitors": teams,
            "status": {"type": {"name": "STATUS_SCHEDULED"}},
        }]}]}
        offers = {"status": "BLOCKED_ORIGINAL_OFFER_SOURCE", "quotes": [], "receipts": []}

        def fetch(url, _headers):
            return json.dumps(board if "/scoreboard?" in url else {}).encode()

        with TemporaryDirectory() as temp, patch.object(nfl, "now", return_value=observed):
            root = Path(temp)
            day = "2026-12-06"
            games, first = nfl.board_for_day(day, root / "advance_sources", fetch)
            # An unrelated scoreboard field changes between the two reads.
            board["provider_metadata"] = "new response"
            result = nfl.capture_game(games[0], day, root, offers, fetch=fetch)
            self.assertEqual(result["status"], "ORIGINAL_RESEARCH_SNAPSHOT")
            event_dir = root / "event_401873094"
            snapshot = json.loads((event_dir / "snapshot.json").read_bytes())
            receipt = snapshot["source_receipts"][0]
            self.assertNotEqual(first["original_raw_sha256"], receipt["original_raw_sha256"])
            self.assertEqual(snapshot["event"]["board_receipt"], receipt["original_raw_sha256"])
            self.assertTrue((event_dir / "sources" / receipt["relative_archive"]).is_file())


if __name__ == "__main__":
    unittest.main()
