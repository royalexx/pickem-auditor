# Early NHL archive extension

Research under PA-V25-MASTER-2026-11-09 v1.1. Preserve the eight-season run
and private one-evening trial. Extend with static SportsDataverse
fastRhockey NHL skater boxes and schedule snapshots. Release asset year is
the season end year. Admit official counting columns through the
regular-season game ID, published game date, home/away team and NHL
player ID. Preserve measured zero and require explicit positive TOI.
Retain the Toronto midnight, two-date embargo from the eight-season
reconstruction, since the releases do not establish final availability.

Use only the 2013–14 through 2015–16 reconstructed chronological
forecasts and finals to select a SOG tail weight. Fix the grid at
0.05, 0.10 and 0.20. Minimize pooled paired count CRPS. Break ties in
favor of 0.10, then 0.05, then 0.20. This changes only mixture weight.
The 90/10 control, prior shape and rate, input windows, admissions and
updates remain fixed. Freeze the selection file before evaluating test
results. Replay 2016–17 and 2017–18 on the new inputs and retain pinned
2018–19 through 2025–26 forecast inputs. Those eight seasons were exposed
to earlier model design and are not independent validation. Reuse
their persisted full laws as frozen forecast-time features for the
tuned-weight reconstruction. Keep empirical SOG and both challenger
weights on identical candidates. Do not tune blocks, hits or goalie laws.

Evaluate explicit played counts and report zero, 5+ SOG, CRPS, finite
log loss and game/date uncertainty against the unchanged 90/10 law.
Blocks and hits keep their existing full-law replay and thresholds.
No archived price or line is fabricated. Goalies receive a separate
source inventory for explicit starters, shots faced, saves and workload;
starter-scoped evidence supplies no unconditional probability of playing.
