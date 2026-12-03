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

## First prospective use with normalized #216/#217 finals

At #216 `bae2acef3f168f662456af70a71495cca49f90f3` and #217 `4df20e5097b6671221f9030d4629478e5bbbc99d`, `v2/freeze_sources.py` exports a normalized final with `sport`, `event.{id,start,home,away,status}`, `source.observed_at`, and `rows[].{player,team,stat,value}`. `v2/freeze_pipeline.py` supplies the target plan's Toronto date, events, planning time, and opening. Prepared player histories retain per-player values and clocks but cap at eight appearances within 60 days and omit full game denominators. Use an export of game-level normalized finals for team assist sums and exact five-eligible-game histories.

Normalized finals discard the parsed positive minutes (`observed_workload_minutes` in the underlying NBA parser) and do not carry a season type. The points NB and paired reference need paired minutes and points, and the workload assist benchmark needs minutes. Do not approximate these inputs. The assist pool versus its same-mean Poisson controls exactly for the mean and needs only counts and team pools. Both arm formulas are unchanged.

```bash
python -m research.nba_ws2.offline_assist_finals bundle.json frozen/game-id.assists.json
```

Supply the existing NBA plan and normalized finals in a local bundle with keys `plan`, `game_id`, `as_of`, `regular_season_event_ids`, and `finals`. The event list must explicitly identify regular-season games for both target and history because the normalized product does not preserve that classification. Supply sufficient earlier normalized finals to reconstruct the latest five eligible games per team and five appearances per player/team. The adapter uses the latest prior observed team to form the candidate universe and preserves short-history abstentions. It uses prior Toronto dates and finals observed by the fixed pre-opening cutoff. Target outcomes are omitted from the export. Played eligibility for scoring is determined separately after freeze. The first private run needs a regular-season classification export and sufficient normalized finals. Schema review establishes field compatibility only. No archives or collectors were opened to establish availability.
