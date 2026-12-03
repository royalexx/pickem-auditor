# Played-conditional NHL skater TOI

Phase 7 under PA-V25-MASTER-2026-11-09 v1.1. The existing SOG exposure
engine uses a 0.5-minute role-pooled exposure mixture and tests shot
count performance. This experiment scores a standalone, exact-second
TOI law and adds a prior-only deployment bucket and team peer pool.

Use the established 2013–15 initialization and 2016–25 test archives.
The SOG warehouse supplies official positive skater TOI in minutes
with stable NHL IDs, F/D group, team and fixture. Convert to nearest
second only if the archived value lies within source-rounding tolerance.
TOI in regular-season play is supported on 1–3,900 seconds, accounting
for regulation plus up to five minutes of overtime. No target overtime
duration is used. An absent or zero-workload row supplies no played
outcome. The model does not forecast participation, a line assignment,
or a specific deployment decision.

Forecast at reconstructed Toronto midnight. Release a game's outcomes
at midnight two calendar dates later. Reset each season. Select
candidates by a latest released appearance on either fixture team
within 21 days and five same-team, same-F/D appearances among the last
eight. Baseline is their equally weighted empirical TOI distribution.
The candidate's observable workload bucket comes from median prior
seconds. F cutoffs are 12 and 17 minutes; D cutoffs are 17 and 22.
Classify each historical peer TOI by that peer's bucket from the
prior-only slate view, before learning its actual TOI. Prefer the same
team/F-D/bucket with 50 off-player observations; otherwise use the
league F-D/bucket with 150, excluding the candidate from either pool.
If neither peer source is available, use the exact baseline in both
arms and flag the fallback. No target roster, actual target role or
actual target minutes are forecast inputs.

Mix recent-player and peer distributions and select one global peer
weight from {0, 0.1, 0.25, 0.5}. Minimize pooled daily-reconstructed
CRPS on 2013–15 only, require 500 matched rows per season, and tie-break
toward less peer weight. Freeze the selected weight before decade
scoring. Use matched paired minutes CRPS, mean error, central 80%
interval coverage and width. Report slices by F/D and pregame workload
bucket, peer source, and unavailable counts. Descriptive paired CRPS
uncertainty uses 1,000 whole-game and whole-date bootstrap replicates,
seed 782. The ten historically exposed test seasons remain separate
from selection. Do not transfer this result to the SOG, blocks or hits
count models without a separate study.
