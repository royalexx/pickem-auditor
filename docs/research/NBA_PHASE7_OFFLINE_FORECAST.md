# NBA Phase 7 offline forecast handoff

Research-only under PA-V25-MASTER-2026-11-09 v1.1. The native NBA P3 runner uses its own registered P0 features and families. The WS2 shadow entry point emits conditional minutes. Original NBA C/P5 pairs upstream forecasts and outcomes. This CLI applies the frozen Phase 7 research laws on a local snapshot before any outcome join.

```bash
python -m research.nba_ws2.offline_forecast pregame.json frozen/game-id.json
```

Run once per game. The output directory must exist. The CLI writes a new JSON file, refuses to replace an existing file, and records the SHA-256 of the exact input bytes. Retain those bytes and pin the code commit alongside forecasts before access to target outcomes. The file carries shadow status and contains played-conditional laws.

## Local input contract

- Supply `game_id`, `game_date` (the source schedule date), `tipoff`, `as_of`, `roster_available_at`, `teams` (two IDs), `team_pools`, and `players`. All timestamps include an explicit UTC offset.
- Freeze the candidate universe before cutoff. For the normalized rebound comparison, use the players from each club's latest eligible prior game, matching the development proxy, and supply the complete universe including players with insufficient history. Populate player entries with `player_id`, `team`, and `history`, keyed by `assists`, `rebounds`, and `points`.
- Use the five most recent eligible played appearances for that player and club, or supply the available shorter history. Each row has `game_id`, `game_date`, `tipoff`, `available_at`, `count`, and positive `minutes`. Assists and rebounds also require the historical `pool`. The pool sums player credits for the player's team for assists and both teams for rebounds. Use prior games with at least five played rows per side for pool histories, matching the development replays.
- Key `team_pools` by the two target clubs, each with `assists` and `rebounds` arrays of up to five eligible games per stat. Each row uses the same four game and clock fields plus `pool`. If a prior game appears in both rebound histories, the two slots are retained, as in the frozen law.
- Absent history is an empty array. Short history emits an explicit stat abstention. Invalid input rejects the file before write. The CLI checks the declared clocks and chronology. Source completeness, availability claims and selection of the latest eligible rows are responsibilities of the supplied snapshot. Target results or target playing status do not belong in this input.

## Frozen laws

For assists the output contains the prior pool mixture, its same-mean Poisson, and the historical workload Poisson. For rebounds it adds the normalized marginal and a shared pool descriptor. To draw the conserved allocation, sample the rebound pool from its equal-weight Poisson mixture, then allocate that integer using one multinomial draw with the named shares and the explicit unassigned share. For points the matched-moment negative binomial uses the Poisson limit at zero extra variance. The recent-mean Poisson and frozen paired mixture are reference arms. Development attribution did not support the paired mixture's added complexity against matched-moment NB.

Synthetic CLI tests cover complete distribution parameters, abstention, malformed or future history, and refusal to overwrite. The viewed development archive was not rescored. A future one-shot comparison requires an unviewed chronological cohort, a frozen input construction and model manifest, and independently joined played outcomes after forecasts are frozen.
