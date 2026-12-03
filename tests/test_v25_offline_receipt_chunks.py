"""Synthetic byte fixtures for the local pack and verify entry points."""

import hashlib
import json
import subprocess
import sys

import pytest

from scripts import v25_offline_receipt_chunks as chunks


@pytest.fixture
def sample(tmp_path):
    raw = (b'{"fixture":"\xe2\x98\x83","blob":"' + b"a" * 46080 + b"b" * 46080 + bytes(range(256)) * 40 + b'"}\r\n')
    receipt = tmp_path / "fixture.receipt"
    receipt.write_bytes(raw)
    bundle = tmp_path / "bundle"
    sha256 = hashlib.sha256(raw).hexdigest()
    return receipt, bundle, sha256


def cli(action, receipt, bundle, sha256, *extra):
    command = [sys.executable, "-m", "scripts.v25_offline_receipt_chunks", action,
               "--bundle", str(bundle), "--source-id", "fixture-source", "--expected-sha256", sha256]
    if action == "pack":
        command += ["--input", str(receipt)]
    return subprocess.run(command + list(extra), text=True, capture_output=True)


def test_cli_deterministic_and_byte_exact(sample):
    receipt, bundle, sha256 = sample
    assert cli("pack", *sample).returncode == 0
    twin = bundle.with_name("twin")
    assert cli("pack", receipt, twin, sha256).returncode == 0
    assert {p.name: p.read_bytes() for p in bundle.iterdir()} == {
        p.name: p.read_bytes() for p in twin.iterdir()}
    assert all(p.stat().st_size <= 65536 for p in bundle.iterdir())
    assert cli("verify", *sample).returncode == 0
    output = bundle.with_name("restored")
    result = cli("verify", *sample, "--output", str(output))
    assert result.returncode == 0, result.stdout
    assert output.read_bytes() == receipt.read_bytes()
    assert json.loads(result.stdout)["sha256"] == sha256


@pytest.mark.parametrize("defect", ["missing", "extra", "out_of_order", "tampered", "symlink", "wrong_identity",
                                   "wrong_source_chunk", "self_consistent_substitution"])
def test_invalid_bundles_never_publish_partial_output(sample, defect):
    receipt, bundle, sha256 = sample
    chunks.pack(receipt, bundle, "fixture-source", sha256)
    first, second, last = sorted(bundle.glob("chunk-*"))
    manifest = bundle / "manifest.json"
    doc = json.loads(manifest.read_bytes())
    if defect == "missing":
        last.unlink()
    elif defect == "extra":
        (bundle / "chunk-000003.b64").write_bytes(b"")
    elif defect == "out_of_order":
        before, after = first.read_bytes(), second.read_bytes()
        first.write_bytes(after)
        second.write_bytes(before)
    elif defect == "tampered":
        last.write_bytes(last.read_bytes()[:-5] + b"AAAA\n")
    elif defect == "symlink":
        last.unlink()
        last.symlink_to(receipt)
    elif defect == "wrong_identity":
        doc["source_id"] = "different-fixture-source"
        manifest.write_bytes(chunks.manifest_bytes(doc))
    else:
        other = receipt.with_name("other.receipt")
        other.write_bytes(b"x" * receipt.stat().st_size)
        other_bundle = bundle.with_name("other-bundle")
        chunks.pack(other, other_bundle, "other", chunks.digest(other.read_bytes()))
        last.write_bytes((other_bundle / last.name).read_bytes())
        if defect == "self_consistent_substitution":
            doc["chunk_sha256"][-1] = json.loads((other_bundle / "manifest.json").read_bytes())["chunk_sha256"][-1]
            manifest.write_bytes(chunks.manifest_bytes(doc))
    output = bundle.with_name("restored")
    run = cli("verify", *sample, "--output", str(output))
    assert run.returncode == 1
    assert json.loads(run.stdout)["status"] == "BLOCKED"
    assert not output.exists()


def test_bad_pack_has_no_completion_manifest_and_output_is_create_only(sample):
    receipt, bundle, sha256 = sample
    assert cli("pack", receipt, bundle, "0" * 64).returncode == 1
    assert not (bundle / "manifest.json").exists()
    assert cli("verify", *sample).returncode == 1
    complete = bundle.with_name("complete")
    chunks.pack(receipt, complete, "fixture-source", sha256)
    output = bundle.with_name("restored")
    output.write_bytes(b"preexisting")
    assert cli("verify", receipt, complete, sha256, "--output", str(output)).returncode == 1
    assert output.read_bytes() == b"preexisting"


def test_empty_byte_stream_round_trips(tmp_path):
    source = tmp_path / "empty"
    source.touch()
    bundle = tmp_path / "bundle"
    output = tmp_path / "restored"
    sha256 = chunks.digest(b"")
    chunks.pack(source, bundle, "empty-fixture", sha256)
    assert chunks.verify(bundle, "empty-fixture", sha256, output)["chunks"] == 0
    assert output.read_bytes() == b""


def test_restored_fixture_is_accepted_by_existing_receipt_reader(tmp_path):
    from v2.freeze_pipeline import canonical, digest
    from v2.hosted_audit_evidence import Evidence

    body = {"observed_at": "2026-12-01T23:12:34.000001+00:00", "fixture": "x" * 80000}
    envelope = {"body": body, "sha256": digest(body)}
    raw = (canonical(envelope) + "\n").encode()
    original = tmp_path / "exported-fixture.json"
    original.write_bytes(raw)
    bundle = tmp_path / "bundle"
    copy = tmp_path / "review"
    copy.mkdir()
    expected = hashlib.sha256(raw).hexdigest()
    chunks.pack(original, bundle, "sources/fixture.json", expected)
    chunks.verify(bundle, "sources/fixture.json", expected, copy / "fixture.json")
    evidence = Evidence(copy)
    assert evidence.read("fixture.json", envelope["sha256"]) == body
    assert evidence.files["fixture.json"] == expected
