"""Split and verify already-exported local evidence without changing its bytes."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from v2.hosted_audit_evidence import require, unique_fields

FORMAT = "v25-offline-receipt-chunks/1"
FILE_LIMIT = 64 * 1024
CHUNK_BYTES = 45 * 1024
MAX_CHUNKS = 900


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def identity(source_id, sha256):
    require(isinstance(source_id, str) and 0 < len(source_id.encode()) <= 512, "INVALID_SOURCE_ID")
    require(valid_hash(sha256), "INVALID_EXPECTED_SHA256")


def manifest_bytes(manifest):
    raw = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    require(len(raw) <= FILE_LIMIT, "MANIFEST_TOO_LARGE")
    return raw


def chunk_path(bundle, index):
    return bundle / f"chunk-{index:06d}.b64"


def pack(receipt, bundle, source_id, expected_sha256):
    identity(source_id, expected_sha256)
    bundle.mkdir()
    manifest = {"schema": FORMAT, "source_id": source_id, "sha256": expected_sha256,
                "bytes": 0, "chunk_sha256": []}
    full = hashlib.sha256()
    with receipt.open("rb") as original:
        while part := original.read(CHUNK_BYTES):
            index = len(manifest["chunk_sha256"])
            require(index < MAX_CHUNKS, "TOO_MANY_CHUNKS")
            full.update(part)
            manifest["bytes"] += len(part)
            manifest["chunk_sha256"].append(digest(part))
            chunk_path(bundle, index).write_bytes(base64.b64encode(part) + b"\n")
    require(full.hexdigest() == expected_sha256, "SOURCE_SHA256_MISMATCH")
    # This is the completion marker. A failed split leaves a bundle without it.
    atomic_write(bundle / "manifest.json", manifest_bytes(manifest))
    return result(manifest)


def atomic_write(target, raw):
    with tempfile.NamedTemporaryFile(dir=target.parent) as temp:
        temp.write(raw)
        temp.flush()
        os.fsync(temp.fileno())
        os.link(temp.name, target)


def bounded_read(path, limit):
    require(path.is_file() and not path.is_symlink(), f"MISSING_OR_INVALID_FILE {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, f"FILE_TOO_LARGE {path.name}")
    return raw


def result(manifest):
    return {"status": "VERIFIED", "source_id": manifest["source_id"], "sha256": manifest["sha256"],
            "bytes": manifest["bytes"], "chunks": len(manifest["chunk_sha256"])}


def verify(bundle, source_id, expected_sha256, output=None):
    identity(source_id, expected_sha256)
    raw = bounded_read(bundle / "manifest.json", FILE_LIMIT)
    manifest = json.loads(raw, object_pairs_hook=unique_fields)
    require(isinstance(manifest, dict) and manifest.get("schema") == FORMAT, "INVALID_MANIFEST")
    require(manifest.get("source_id") == source_id and manifest.get("sha256") == expected_sha256,
            "WRONG_SOURCE")
    total, hashes = manifest.get("bytes"), manifest.get("chunk_sha256")
    require(type(total) is int and 0 <= total <= MAX_CHUNKS * CHUNK_BYTES
            and isinstance(hashes, list) and len(hashes) == (total + CHUNK_BYTES - 1) // CHUNK_BYTES
            and all(valid_hash(value) for value in hashes), "INVALID_CHUNK_MANIFEST")
    expected_names = {chunk_path(bundle, i).name for i in range(len(hashes))}
    require({p.name for p in bundle.iterdir()} == expected_names | {"manifest.json"}, "CHUNK_INVENTORY_MISMATCH")
    if output is None:
        verify_payload(bundle, total, hashes, expected_sha256)
    else:
        require(not output.resolve().is_relative_to(bundle.resolve()), "OUTPUT_INSIDE_BUNDLE")
        with tempfile.NamedTemporaryFile(dir=output.parent) as temp:
            verify_payload(bundle, total, hashes, expected_sha256, temp)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, output)
    return result(manifest)


def verify_payload(bundle, total, hashes, expected_sha256, output=None):
    full = hashlib.sha256()
    for index, expected in enumerate(hashes):
        path = chunk_path(bundle, index)
        wire = bounded_read(path, FILE_LIMIT)
        part = base64.b64decode(wire.removesuffix(b"\n"), validate=True)
        length = min(CHUNK_BYTES, total - index * CHUNK_BYTES)
        require(base64.b64encode(part) + b"\n" == wire and len(part) == length
                and digest(part) == expected, f"CHUNK_MISMATCH {path.name}")
        full.update(part)
        if output is not None:
            output.write(part)
    require(full.hexdigest() == expected_sha256, "REASSEMBLED_SHA256_MISMATCH")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("pack", "verify"):
        sub = actions.add_parser(action)
        sub.add_argument("--bundle", type=Path, required=True)
        sub.add_argument("--source-id", required=True)
        sub.add_argument("--expected-sha256", required=True)
        if action == "pack":
            sub.add_argument("--input", type=Path, required=True)
        else:
            sub.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "pack":
            report = pack(args.input, args.bundle, args.source_id, args.expected_sha256)
        else:
            report = verify(args.bundle, args.source_id, args.expected_sha256, args.output)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}))
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
