"""Build a 10-season frozen-control report with explicit source regimes."""
from argparse import ArgumentParser
import json
from pathlib import Path

from research.nhl_sequential.report import build_report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("outputs", type=Path)
    args = parser.parse_args()
    result = build_report(args.outputs)
    if set(result["seasons"]) != {str(year) for year in range(2016, 2026)}:
        raise ValueError("Expected all 10 test seasons and no selection seasons")
    result["source"] = {
        "2016-2017": "SportsDataverse NHL assets pinned in source.json (season opening-year labels)",
        "2018-2025": result["source"],
    }
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
