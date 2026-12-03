"""Exercise detached shadow storage with synthetic fixtures and the hosted writer."""

import argparse
import json
from pathlib import Path
import re

from scripts.deepnote_diagnostic_report import EvidenceError
from scripts.v25_deadline_hosted import Archive
from v2.freeze_pipeline import digest

FAMILIES = ("nhl-sog-80-20", "nba-assist")
DAY = "2001-01-02"


def fixtures(family):
    pair = {"synthetic": True, "day": DAY, "family": family, "event": "001",
            "player": "002", "reference": [0.5, 0.5], "challenger": [0.4, 0.6]}
    ready = {"pair_sha256": digest(pair), "synthetic": True}
    grade = {"pair_sha256": digest(pair), "synthetic": True, "paired": 1}
    return {"pair": pair, "ready": ready, "comparison": grade}


def inspect(archive):
    verified = {}
    for family in FAMILIES:
        expected = fixtures(family)
        for kind, fixture in expected.items():
            if archive.get(f"{family}/{kind}.json") != fixture:
                raise ValueError(f"missing or changed synthetic {family} {kind}")
        verified[family] = {kind: digest(fixture) for kind, fixture in expected.items()}
    return verified


def run(action, root, token):
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        raise ValueError("canary token must be a random 32-character lowercase hex string")
    root = root.resolve(strict=True)
    if root.name != "shadow-sidecar-canaries" or not root.is_dir():
        raise ValueError("dedicated shadow-sidecar-canaries parent required")
    target = root / f"synthetic-{token}"
    if action == "write":
        target.mkdir(mode=0o700)
    if target.is_symlink() or not target.is_dir():
        raise ValueError("canary directory unavailable")
    archive = Archive(target)
    if action == "write":
        for family in FAMILIES:
            values = fixtures(family)
            for kind, fixture in values.items():
                archive.put(f"{family}/{kind}.json", fixture)
            try:
                archive.put(f"{family}/pair.json", {**values["pair"], "player": "999"})
            except EvidenceError:
                pass
            else:
                raise ValueError("conflicting pool write unexpectedly succeeded")
    return {"action": action, "synthetic": True, "verified": inspect(archive)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("write", "read"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--token", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.action, args.root, args.token), sort_keys=True))


if __name__ == "__main__":
    main()
