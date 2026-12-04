# November 11 NHL SOG original-line replay

Phase 1/1.5 research under PA-V25-MASTER-2026-11-09 v1.1, on the
existing Git archive at `f39219c8e8d535b4f7a7c9247c50924fe4aae776`.
The morning scope comes from settlement reference lines and bookmaker
lists. The pregame export separately preserves original collector
quote bytes, per-row bindings and a pregame collector quote snapshot.
All 86 contracts match one or more listed bookmakers on exact
provider namespace/event, time, player name, team/opponent, stat,
line, two-sided prices and collector retrieval time. The afternoon
binding verifies the underlying quote digest. These clocks establish
collector possession and archive capture. They do not authenticate
provider publication time or demonstrate an offer remained open.
The 172 exported source-certified side flags are recorded separately.

One common cutoff is 18:00 Toronto on November 11, 60 minutes before
the earliest archived pregame fixture. The collector quote snapshot
was observed at 21:02:14 UTC, before this 23:00 UTC cutoff. The
forecast stage checks the pregame clocks and uses no target final,
minutes or availability status as a model feature. It preserves
`STATUS_NOT_VERIFIED` and its data veto on all 86 contracts.
The original model was never upgraded retrospectively.

## Conditional comparison

The empirical and frozen 80/20 laws use identical prior counts from
the most recent eight entries in each bound pregame usage record.
We kept only entries independently joined to an explicit, played,
earlier official game by game/player identity, date, team and count.
Earlier morning exports have capture clocks. Older normalized boxes
have pre-cutoff Git checkpoints and independently matched pregame
usage. Earlier same-team joins verified at least five games for
60 contracts. None had eight verified games, and the exact historical
peer eligibility screen was not reconstructed. This is a conditional
retrospective on the verified subset of usable histories.

After locking the forecast file, scoring crosswalks provider games
to official finals by exact start and home/away teams. It matches the
same player and team with explicit positive played TOI and SOG.
TOI only distinguishes a played outcome at scoring. Integer lines
score under, push and over. Half lines have zero push mass. Each
contract counts once with summed multiclass Brier and log loss.

| Scope | Count |
| --- | ---: |
| Exported, matched to pregame collector quote bytes | 86 contracts, six games |
| Strict eligibility after the availability veto | 0 |
| Fewer than five matched independent prior counts | 26 |
| Conditional proper-score pairs | 60 contracts, five games |

Empirical Brier was 0.590037 and 80/20 Brier was 0.581704. Mean log
loss went from 0.800955 to 0.787723, finite on all paired contracts.
The observed difference is descriptive for one slate and does not
support a launch or confidence rating.

## Reproduce locally

With the pinned Git object already available and a private directory
for the unredacted lock, run the forecast stage before scoring.

```sh
python -m research.nhl_authentic_line.replay prepare "$PRIVATE_LOCK"
python -m research.nhl_authentic_line.replay score "$PRIVATE_LOCK" --lock-sha256 "$LOCK_SHA256"
python -m pytest -q tests/test_nhl_authentic_line.py
```

Only redacted aggregate and digests are published. The next no-launch
step is an offline fixture comparison on a separate archived slate
with original availability clearance and complete timestamped
same-team history. Preserve raw quote bindings and paired
denominators. [Aggregate](result.json)
