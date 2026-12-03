"""Optional replay against the authorized original local archive copy."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

PROJECT = Path(__file__).resolve().parents[1]
CHECKPOINT = PROJECT / "docs/research/v25_shadow_checkpoint_20261203"
ANCHOR = CHECKPOINT / "dec02_morning_aggregate.json"


@pytest.fixture
def bounded_archive(tmp_path):
    source = Path(os.environ.get("V25_DEC02_REPLAY_INPUT", "/tmp/v25-reconciliation-originals-20261202"))
    if not source.is_dir():
        pytest.skip("authorized original archive is unavailable")
    for relative in [*json.loads(ANCHOR.read_bytes())["audit_file_sha256"], "morning-run.json"]:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / relative, target)
    return tmp_path


@pytest.mark.parametrize(("mutation", "expected"), [
    ("none", None), ("stdout", "STDOUT_HASH_MISMATCH"), ("hash", "ARCHIVE_FILE_HASH_MISMATCH"),
    ("missing", "ARCHIVE_INVENTORY_MISMATCH"), ("wrong_day", "ARCHIVE_INVENTORY_MISMATCH"),
])
def test_checkpoint_replay(bounded_archive, mutation, expected):
    day = bounded_archive / "days/2026-12-02.json"
    if mutation == "stdout":
        path = bounded_archive / "morning-run.json"
        raw = path.read_text()
        changed = raw.replace(r'SCORED\": 656', r'SCORED\": 999', 1)
        assert changed != raw
        path.write_text(changed)
    elif mutation == "hash":
        day.write_bytes(day.read_bytes() + b" ")
    elif mutation == "missing":
        day.unlink()
    elif mutation == "wrong_day":
        shutil.copyfile(day, day.with_name("2026-12-03.json"))
    run = subprocess.run([sys.executable, str(CHECKPOINT / "replay_dec02_morning.py"), str(bounded_archive)],
                         cwd=PROJECT, env={**os.environ, "PYTHONPATH": str(PROJECT)}, capture_output=True)
    if expected is None:
        assert run.returncode == 0, run.stderr.decode()
        assert run.stdout == ANCHOR.read_bytes()
    else:
        assert run.returncode != 0 and expected.encode() in run.stderr
        assert run.stdout == b""


def test_input_and_rewritten_manifest_cannot_override_anchor(bounded_archive):
    outside = bounded_archive.with_name(bounded_archive.name + "-recipe")
    outside.mkdir()
    script = outside / "replay_dec02_morning.py"
    shutil.copyfile(CHECKPOINT / script.name, script)
    raw = (bounded_archive / "morning-run.json").read_bytes()
    mutated = raw.replace(rb'SCORED\": 656', rb'SCORED\": 999', 1)
    assert mutated != raw
    (bounded_archive / "morning-run.json").write_bytes(mutated)
    anchor = json.loads(ANCHOR.read_bytes())
    output = json.loads(mutated)["snapshotBlocks"][2]["outputs"][0]["text"]
    anchor["stdout_sha256"] = hashlib.sha256(output.encode()).hexdigest()
    (outside / ANCHOR.name).write_text(json.dumps(anchor))
    run = subprocess.run([sys.executable, str(script), str(bounded_archive)],
                         cwd=PROJECT, env={**os.environ, "PYTHONPATH": str(PROJECT)}, capture_output=True)
    assert run.returncode != 0 and b"CHECKPOINT_METADATA_HASH_MISMATCH" in run.stderr
    assert run.stdout == b""
