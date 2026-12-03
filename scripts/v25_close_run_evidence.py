"""Cross-check exported finalizer stdout against original hosted check receipts."""
from collections import Counter, defaultdict
import hashlib
import json
import re
from uuid import UUID

from v2.hosted_audit_evidence import ERRORS, Evidence, Gap, fail_reason, require, unique_fields
from v2 import freeze_pipeline as core


def close_outputs(path, notebook_id, day):
    raw = path.read_bytes()
    doc = json.loads(raw, object_pairs_hook=unique_fields)
    run = doc.get("run", doc)
    require(run["notebookId"] == notebook_id and run["status"] == "success", "WRONG_RUN_OR_STATUS")
    require(str(UUID(run["runId"])) == run["runId"], "INVALID_RUN_ID")
    start, end = map(core.instant, (run["createdAt"], run["completedAt"]))
    require(start <= end, "INVALID_RUN_CLOCK")
    results = []
    for block in run["snapshotBlocks"]:
        require(not block.get("outputHead") and not block.get("outputTail"), "TRUNCATED_SNAPSHOT")
        for output in block["outputs"]:
            if output.get("output_type") != "stream" or output.get("name") != "stdout":
                continue
            require(not output.get("truncated"), "TRUNCATED_STDOUT")
            for line in output["text"].splitlines():
                if not line.strip().startswith("{"):
                    continue
                entry = json.loads(line, object_pairs_hook=unique_fields)
                if "results" not in entry:
                    continue
                require(entry["day"] == day, "WRONG_SNAPSHOT_DAY")
                for name, receipt in entry["results"].items():
                    if name.startswith("seal:"):
                        results.append((name.removeprefix("seal:"), receipt, {
                            "run_id": run["runId"], "block_id": block["id"], "block_content_hash": block.get("contentHash"),
                            "stdout_sha256": hashlib.sha256(output["text"].encode()).hexdigest(),
                            "run_started_at": run["createdAt"], "run_completed_at": run["completedAt"]}))
    require(results, "NO_CLOSE_OUTPUT")
    return results


def count_map(values):
    require(isinstance(values, dict) and all(isinstance(k, str) and type(v) is int and v >= 0
                                             for k, v in values.items()), "INVALID_CLOSE_COUNTS")
    return values


def check_close(evidence, plan, receipts, scope):
    require(len(receipts) == 1, "AMBIGUOUS_CLOSE_OUTPUT" if receipts else "MISSING_CLOSE_OUTPUT")
    value, metadata = receipts[0]
    key = plan["key"].replace(":", "_")
    check_path = f"seals/{key}.check.json"
    check = evidence.read(check_path)
    require(value["status"] == "SEALED" and value["receipt_path"] == f"seals/{key}.json"
            and value["readback"] == check and check["on_time"] is True
            and re.fullmatch(r"[0-9a-f]{64}", check["sha256"]), "CLOSE_CHECK_MISMATCH")
    observed = core.instant(check["observed_at"])
    require(core.instant(plan["seal_at"]) <= observed < core.instant(plan["deadline"])
            and core.instant(metadata["run_started_at"]) <= observed <= core.instant(metadata["run_completed_at"]),
            "CLOSE_TIME_MISMATCH")
    events, counts = count_map(value["events"]), count_map(value["rows"])
    forecast = counts.get("FORECAST", 0)
    require(sum(events.values()) == len(plan["events"]) and (events.get("FORECAST", 0) > 0) == (forecast > 0)
            and forecast >= events.get("FORECAST", 0), "CLOSE_EVENT_COUNT_MISMATCH")
    verified = [e for e in scope["events"] if e["sealed_forecasts"] is not None]
    replayed = sum(e["sealed_forecasts"] for e in verified)
    if len(verified) == len(plan["events"]):
        stages = Counter(e["stage_status"] for e in verified)
        non_forecasts = Counter()
        for event in verified:
            non_forecasts.update(event["other_sealed_rows"])
        if replayed:
            non_forecasts["FORECAST"] = replayed
        require(stages == events and non_forecasts == counts, "CLOSE_BODY_COUNT_MISMATCH")
    require(replayed <= forecast, "CLOSE_BODY_COUNT_MISMATCH")
    return {**metadata, "check_path": check_path, "check_file_sha256": evidence.files[check_path],
            "seal_sha256": check["sha256"], "observed_at": check["observed_at"], "event_counts": events,
            "row_counts": counts, "finalizer_reported_forecasts": forecast, "seal_body_recounted": replayed,
            "finalizer_output_only": forecast - replayed}


def compare_runs(root, day, report, paths, notebook_id):
    evidence = Evidence(root)
    out = {"notebook_id": notebook_id, "issues": [], "scopes": {}, "complete": False}
    receipts = defaultdict(list)
    for path in paths:
        try:
            for key, receipt, metadata in close_outputs(path, notebook_id, day):
                receipts[key].append((receipt, metadata))
        except ERRORS as exc:
            out["issues"].append({"file": path.name, "reason": fail_reason(exc)})
    try:
        bundle = evidence.read(f"days/{day}.json")
        require(evidence.files[f"days/{day}.json"] == report["file_sha256"].get(f"days/{day}.json"),
                "DAY_CHANGED_SINCE_AUDIT")
        by_key = {scope["key"]: scope for sport in report["sports"].values() for scope in sport["scopes"]}
        require(len(by_key) == len(bundle["plans"]), "PLAN_SCOPE_UNAVAILABLE")
        for plan in bundle["plans"]:
            key = plan["key"]
            try:
                out["scopes"][key] = check_close(evidence, plan, receipts.pop(key, []), by_key[key])
            except ERRORS as exc:
                out["issues"].append({"scope": key, "reason": fail_reason(exc)})
        if receipts:
            raise Gap("UNPLANNED_CLOSE_OUTPUT " + " ".join(sorted(receipts)))
        out["complete"] = bool(by_key) and not out["issues"]
    except ERRORS as exc:
        out["issues"].append({"reason": fail_reason(exc)})
    return out
