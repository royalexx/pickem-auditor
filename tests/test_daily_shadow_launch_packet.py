import json
import subprocess
import sys

from research.daily_shadow.verify_host_pins import FILES


def cli(module, *args):
    return subprocess.run([sys.executable, "-m", "research.daily_shadow." + module, *map(str, args)],
                          capture_output=True, text=True, check=False)


def test_canary_uses_two_processes_and_refuses_conflict(tmp_path):
    root = tmp_path / "shadow-sidecar-canaries"
    root.mkdir()
    args = ("--root", root, "--token", "0" * 32)
    write = cli("storage_canary", "write", *args)
    read = cli("storage_canary", "read", *args)
    assert write.returncode == read.returncode == 0
    assert json.loads(write.stdout)["verified"] == json.loads(read.stdout)["verified"]
    assert cli("storage_canary", "write", *args).returncode != 0
    ready = next(root.rglob("ready.json"))
    ready.unlink()
    assert cli("storage_canary", "read", *args).returncode != 0


def test_bit_exact_block_zip_and_prompt_pins(tmp_path):
    export = tmp_path / "original"
    export.mkdir()
    for name in FILES:
        (export / name).write_bytes((name + "\r\n").encode())
    before = cli("verify_host_pins", export)
    assert before.returncode == 0
    manifest = tmp_path / "expected.json"
    manifest.write_text(before.stdout)
    assert cli("verify_host_pins", export, "--expect", manifest).returncode == 0
    (export / "stage.prompt").write_bytes(b"stage.prompt\n")
    failure = cli("verify_host_pins", export, "--expect", manifest)
    assert failure.returncode == 1 and failure.stderr == "PIN_MISMATCH stage.prompt\n"
