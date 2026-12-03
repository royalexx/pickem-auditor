"""Read a local outcome-free NHL goalie opportunity packet."""
from argparse import ArgumentParser
import json
from pathlib import Path

from .model import forecast_packet


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("packet",type=Path)
    parser.add_argument("--model", choices=("history","joint_50_50"),default="history")
    args = parser.parse_args()
    print(json.dumps(forecast_packet(json.loads(args.packet.read_bytes()),args.model),
                     indent=2,sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
