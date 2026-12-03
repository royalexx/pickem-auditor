# NHL sequential archive adapter

Research under PA-V25-MASTER-2026-11-09 v1.1, Phase 7. The NHL adapter
accepts only fixture identity and team pairs at prediction, and separately
accepts released final rows at update. It records the analyst-imposed
availability bound of midnight Toronto two calendar dates after the game.
The whole slate is predicted at Toronto midnight. There are no native
settlement clocks or start times in these source files. Completed-game
team/fixture metadata reconstructs the calendar and can omit
unplayed or postponed fixtures. These are retrospective forecasts on that
calendar. No target roster or workload enters prediction. Missing outcomes
stay unknown and explicit zeros score as counts.

The archive revision is `97a8bb566826afe5a3e5a7b8c632043d8a1dca24`.
Use `data/bayesian_warehouse/populations/nhl/{shots_on_goal,blocked_shots,hits,saves}/SEASON.jsonl.gz`.
2018–19 through 2025–26 are usable. 2016–17, 2017–18 and all three
requested initialization seasons are absent from this pinned population.
Fixed existing coefficients are carried in as-is. Season state starts
empty and uses only that season's released finals to learn. No pooled
initialization or calibration was fitted on the test seasons.

## Model inventory

- SOG empirical and frozen 90/10, with same-team recent counts and Phase 5
  own/peer admission. #202 frozen-input Poisson and C10 remain separate
  experiments, with distinct source and comparator contracts.
- Blocks empirical, Gamma–Poisson, same-mean Poisson and opponent-neutral
  Gamma–Poisson. Opportunity totals come only from identity-matched
  earlier blocks and SOG tables. The opponent proxy excludes misses.
- Hits position baseline and the rejected prior-TOI mixture are evaluated
  together for historical comparison. Arena is unsupported by source IDs.
- The saves archive contains played rows with TOI and saves, without
  verified starter, shots faced, or unknown-vs-DNP eligibility. It cannot
  score the goalie joint law, starter-history versus matchup, or a
  marginal start/appearance model. The separate October 2026 goalie
  scope is outside the window and retains its original interpretation.
- No market threshold or selected-side confidence is generated. The
  pinned season population has no authentic historical as-of line/side.
  Per-forecast outputs record this abstention explicitly. Full-law
  scoring still measures zero and upper-tail calibration at 5+ SOG
  and 3+ blocks/hits, without synthetic market contracts.

The adapter exposes `read_season`, `NHLState.predict`, `update`,
`snapshot` and `restore`. `scoring.score` consumes a serialized law
and a separately joined final count. Log masses use analytical count
laws. CRPS sums through 127 and rejects any omitted tail bound >1e-9.
`report.py` aggregates paired score differences by game and Toronto date.
No held-out rule was changed after pilot results.
