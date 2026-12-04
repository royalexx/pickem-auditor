# November 11 NBA archived line eligibility

Scope is the existing private archive pinned at `f39219c8e8d535b4f7a7c9247c50924fe4aae776`. Candidate lines come from `settlements[].reference_line` and `settlements[].market.books` in the November 11 morning packet. Its top-level quote arrays are both empty. The separate November 11 afternoon packet has the original book quote receipt bytes, per-side evaluated market receipts, and an independent copy of the collector snapshot. A provider publication timestamp is unavailable. The snapshot's per-market clock can represent the collector fallback.

The common retrospective Toronto cutoff is the archived pregame batch capture at **2026-11-11 16:09:20.332640 EST** (21:09:20.332640 UTC), before the earliest candidate start at 19:00 EST. Original row freezes ranged from 21:04:50.618701 to 21:05:04.129502 UTC. The separate quote snapshot was observed at 21:02:14 UTC. This preserves both the original row timing and the common later pre-tip cutoff. It does not relabel this check as a historical model execution.

One contract is keyed by Toronto date, event namespace and ID, start, team and opponent, player ID, stat, and exact decimal line. An over and under source row sharing that identity count once. The recheck binds both rows to the separate pregame export and verifies the archived quote and evaluated-market bytes and clocks. Books must match exact market identity, line, side price, opposite price and retrieval time. A separately hashed snapshot match is reported only when it contains every book for both sides. This is distinct from the exported certification flag.

| Stat | Unique contracts | Both sides verified against original book receipt | All books also match timestamped quote snapshot | Original availability and hard/data veto |
| --- | ---: | ---: | ---: | ---: |
| Assists | 24 | 24 | 9 | 24 |
| Points | 36 | 36 | 21 | 36 |
| Rebounds | 33 | 33 | 15 | 33 |

Each stat spans five games. All 93 contracts retained unsupported-prior flags and original vetoes. No archived candidate event context established official pregame phase or an exact official-event crosswalk. Do not interpret PropLine event identity as an ESPN event ID. The archived historical-usage and older player-slate products are player-level logs and summaries, with no complete game-side assist pool or event phase evidence. The eight earlier morning bundles contain 39 distinct prior completed NBA event IDs. Even counting every such game before validating pool completeness or phase, the seven assist candidate teams have at most three earlier games each (two teams with zero, one with one, three with two, one with three). None can support five earlier team totals. The frozen assist laws at `5740c98` therefore have zero eligible inputs. Exact points and rebounds laws likewise have zero eligible forecasts under the same veto and phase gates, and no substitute was evaluated.

The run freezes a redacted forecast-side abstention report. The program reads the morning container to extract line and pregame receipt metadata and does not consume its target actuals or final sources. No local official outcome join, score, confidence, or rank was computed. The multiclass test cases show an integer equality is a push, half-lines partition integer outcomes into over and under, and played zero stays distinct from missing. They are synthetic kernel checks.

A no-launch follow-up can use a separately available earlier archive or an already-authorized private historical snapshot with five complete as-of normalized finals per side, same-team played history, explicit regular-season evidence, exact cross-namespace event and player binding, and a recorded eligible pregame status. Freeze the two forecast laws first. Then independently match official FINAL rows and score one over/under/push vector per original line on the identical cohort. Keep any unverified phase, workload, or result unresolved. No new collector, paid input, or daily integration is required for that offline check.

```bash
# Export the named archive objects to private paths with git show PIN:PATH.
PYTHONPATH=scripts python -m research.nba_ws2.archived_authentic_line MORNING.gz PREGAME.gz PRIVATE_AGGREGATE.json EARLIER-MORNING*.gz
python -m pytest -q tests/test_nba_archived_authentic_line.py tests/test_nba_daily_assist_adapter.py tests/test_nba_phase7_offline_assist_finals.py
```

Nine tests passed. [Exact aggregate counts, input hashes and clocks](ARCHIVED_AUTHENTIC_LINE_RESULTS.json)
