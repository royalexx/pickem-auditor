"""Offline two-team prior rebound pool, conditional on playing."""

import argparse
import json
from pathlib import Path

from .prior_assist_pool import evaluate, load


PINS = {"2024": "669b49265e923d662d18c3badf8fca0d5e8e73522f95e3ce143dcb7f66f6747b",
        "2025": "35c14ce18c6b9f9f00cd82958a6f19a1358924950da8699c7814f0abf85ba111"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population_directory", type=Path)
    args = parser.parse_args()
    report = evaluate(load(args.population_directory, PINS), stat="rebounds", tail_threshold=12)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
