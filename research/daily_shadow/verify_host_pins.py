"""Capture or verify exact bytes of local owner-exported host artifacts."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

FILES = ("block.source", "runner.zip", "morning.prompt", "stage.prompt")


def pins(root):
    return {name: sha256((root / name).read_bytes()).hexdigest() for name in FILES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="private directory of four unmodified host exports")
    parser.add_argument("--expect", type=Path, help="compare with a previously captured manifest")
    args = parser.parse_args()
    actual = pins(args.export)
    if args.expect is not None:
        expected = json.loads(args.expect.read_bytes())
        if actual != expected:
            differences = [name for name in FILES if actual[name] != expected.get(name)]
            parser.exit(1, "PIN_MISMATCH " + ", ".join(differences) + "\n")
    print(json.dumps(actual, sort_keys=True))


if __name__ == "__main__":
    main()
