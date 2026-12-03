"""Local NBA snapshot harness. Forecast and score are separate commands."""

import argparse
from collections import Counter, defaultdict, deque
from datetime import date
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

import numpy as np

from .points_pairing_attribution import score_nb
from .prior_assist_pool import FRANCHISES, score_model
from .sequential_count_adapter import CountHistory, STATS, available_day, game_batches


# The three NBA Cup finals in the pinned archive are outside the regular season.
CUP_FINAL_IDS = {"401607495", "401734908", "401809839"}


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def input_rows(root, stat, seasons):
    manifest = {}
    rows = []
    seen = set()
    for season in seasons:
        path = root / stat / f"{season}.jsonl.gz"
        if not path.exists():
            continue
        manifest[str(season)] = sha256(path.read_bytes()).hexdigest()
        with gzip.open(path, "rt") as source:
            for row in map(json.loads, source):
                key = row["game_id"], row["player_id"]
                if (row["sport"] != "NBA" or row["stat"] != stat
                        or row["season"] != str(season) or key in seen
                        or type(row["value"]) is not int or not 0 <= row["value"] <= 200
                        or not 0 < row["workload"] <= 65):
                    raise ValueError("invalid NBA shard eligibility or identity")
                seen.add(key)
                rows.append(row)
    return rows, manifest


def freeze(root, stat, seasons, destination, max_days):
    rows, manifest = input_rows(root, stat, seasons)
    model, pending = CountHistory(stat), deque()
    state = sha256(b"nba-sequential-count-v1").hexdigest()
    ledger = Counter(source_rows=len(rows))
    payload = sha256()
    with gzip.open(destination, "xb") as stream:
        def write(record):
            line = encode(record) + b"\n"
            payload.update(line)
            stream.write(line)

        write({"kind": "manifest", "inputs": manifest, "stat": stat,
               "clock": "reconstructed_toronto_date_plus_two_midnights",
               "confidence_status": "no_as_of_contract_or_side"})
        for day, games in groupby(game_batches(rows), key=lambda game: game[0]):
            if max_days is not None and ledger["slates"] == max_days:
                break
            cutoff = date.fromisoformat(day)
            while pending and available_day(pending[0][0]) <= cutoff:
                _, _, _, members = pending.popleft()
                model.update(members)
                state = sha256(bytes.fromhex(state) + encode(members)).hexdigest()
            ledger["slates"] += 1
            for game in games:
                _, game_id, teams, members = game
                if game_id in CUP_FINAL_IDS:
                    ledger["cup_final_rows"] += len(members)
                    continue
                if not set(teams) <= FRANCHISES:
                    ledger["non_franchise_rows"] += len(members)
                    continue
                records, allocation = model.predict(teams, cutoff)
                write({"kind": "game", "day": day, "game_id": game_id, "state_sha256": state,
                       "confidence": None, "forecasts": records, "rebound_allocation": allocation})
                pending.append(game)
                ledger["games"] += 1
            write({"kind": "checkpoint", "day": day, "state_sha256": state})
    return dict(ledger, forecast_sha256=payload.hexdigest(), state_sha256=state)


def collect_score(root, stat, seasons, destination):
    rows, manifest = input_rows(root, stat, seasons)
    games = defaultdict(dict)
    for row in rows:
        games[row["game_id"]][row["team"], row["player_id"]] = row["value"]
    matched, ledger = defaultdict(list), Counter()
    with gzip.open(destination, "rt") as stream:
        header = json.loads(next(stream))
        if header["inputs"] != manifest or header["stat"] != stat:
            raise ValueError("scoring sources differ from frozen manifest")
        for game in map(json.loads, stream):
            if game["kind"] != "game":
                continue
            actual = games[game["game_id"]]
            ledger["played_outcomes"] += len(actual)
            covered = set()
            for row in game["forecasts"]:
                ledger["named"] += 1
                key = row["team"], row["player_id"]
                if not row["laws"]:
                    ledger["abstentions"] += 1
                if key not in actual:
                    ledger["named_without_played_stat"] += 1
                    continue
                if row["laws"]:
                    covered.add(key)
                for arm, law in row["laws"].items():
                    matched[arm].append((game["day"], actual[key], law))
                for selector, baseline in (("normalized_pool", "prior_pool"),
                                           ("crossed_moment_control", "prior_paired")):
                    if selector in row["laws"]:
                        matched[f"{baseline}_matched_to_{selector}"].append(
                            (game["day"], actual[key], row["laws"][baseline])
                        )
            ledger["played_without_distribution"] += len(actual.keys() - covered)
    return {"ledger": dict(ledger), "arms": {arm: summarize(values) for arm, values in matched.items()}}


def summarize(records):
    batches = defaultdict(list)
    for day, actual, law in records:
        rates = law.get("rates", [law.get("rate")])
        batches[law["family"], len(rates)].append((actual, law, rates))
    results = []
    for (family, _), values in batches.items():
        for start in range(0, len(values), 512):
            batch = values[start:start + 512]
            y = np.asarray([row[0] for row in batch])
            if family == "negative_binomial":
                shape = np.asarray([row[1]["shape"] for row in batch])
                probability = np.asarray([row[1]["probability"] for row in batch])
                mu = shape * (1 - probability) / probability
                scores = score_nb(mu, mu ** 2 / shape, y)
            else:
                scores = score_model(np.asarray([row[2] for row in batch]), y)
            results.append(scores)
    scores = np.concatenate(results)
    finite = np.isfinite(scores[:, 1])
    return {"rows": len(scores), "dates": len({row[0] for row in records}),
            "crps": float(scores[:, 0].mean()),
            "log_loss": float(scores[:, 1].mean()) if finite.all() else None,
            "infinite_log_loss": int((~finite).sum()),
            "zero_brier": float(scores[:, 3].mean()), "coverage90": float(scores[:, 4].mean()),
            "width90": float(scores[:, 5].mean())}



def checkpoint(root, stat, seasons, artifact, state_path):
    """Materialize a recoverable terminal state after verifying the frozen chain."""
    rows, manifest = input_rows(root, stat, seasons)
    with gzip.open(artifact, "rt") as stream:
        header = json.loads(next(stream))
        if header["inputs"] != manifest or header["stat"] != stat:
            raise ValueError("checkpoint sources differ from frozen manifest")
        for line in stream:
            terminal = line
    last = json.loads(terminal)
    if last["kind"] != "checkpoint":
        raise ValueError("artifact lacks a terminal checkpoint")
    cutoff = date.fromisoformat(last["day"])
    model = CountHistory(stat)
    state = sha256(b"nba-sequential-count-v1").hexdigest()
    pending = []
    for day, game, teams, members in game_batches(rows):
        if day > last["day"]:
            break
        if game in CUP_FINAL_IDS or not set(teams) <= FRANCHISES:
            continue
        if available_day(day) <= cutoff:
            model.update(members)
            state = sha256(bytes.fromhex(state) + encode(members)).hexdigest()
        else:
            pending.append([day, game])
    if state != last["state_sha256"]:
        raise ValueError("reconstructed state disagrees with terminal checkpoint")
    snapshot = {"stat": stat, "day": last["day"], "inputs": manifest,
                "state_sha256": state, "pending_source_keys": pending,
                "players": [[key, list(values)] for key, values in sorted(model.players.items())],
                "pools": {key: list(values) for key, values in model.pools.items()},
                "latest": model.latest, "rosters": model.rosters}
    encoded = encode(snapshot)
    with gzip.open(state_path, "xb") as dest:
        dest.write(encoded)
    return {"state_sha256": state, "snapshot_sha256": sha256(encoded).hexdigest(),
            "last_day": last["day"], "pending_games": len(pending)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("forecast", "score", "checkpoint"))
    parser.add_argument("root", type=Path)
    parser.add_argument("stat", choices=STATS)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--season", type=int, action="append")
    parser.add_argument("--max-days", type=int)
    parser.add_argument("--state-output", type=Path)
    args = parser.parse_args()
    seasons = sorted(set(args.season or range(2017, 2027)))
    if any(not 2017 <= s <= 2026 for s in seasons):
        parser.error("test season must end in 2017–2026")
    if args.phase == "forecast":
        result = freeze(args.root, args.stat, seasons, args.artifact, args.max_days)
    elif args.phase == "checkpoint":
        if args.state_output is None:
            parser.error("checkpoint requires --state-output")
        result = checkpoint(args.root, args.stat, seasons, args.artifact, args.state_output)
    else:
        result = collect_score(args.root, args.stat, seasons, args.artifact)
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
