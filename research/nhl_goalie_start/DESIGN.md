# NHL goalie-start opportunity experiment

Phase 7 research under PA-V25-MASTER-2026-11-09 v1.1. Outcome is each
team's explicitly designated starter, even if the goalie leaves early.
The static NHL-derived SportsDataverse goalie boxes and the pinned
fixture schedule provide final identity, team and day. A box must have
exactly one explicit starter on the team. Missing or ambiguous labels
remain unscored. Goalie workload, saves, shots and target box roster
never enter the forecast. This is a categorical start forecast, separate
from the unchanged count law conditional on starting.

Reconstruct each slate at Toronto midnight from fixture IDs and teams.
Keep the two-calendar-date final-result embargo and season resets from
the previous NHL experiments. A previous-day scheduled game can affect
team rest; its actual starter cannot enter state at the next midnight.
The published final fixture calendar is a retrospective schedule proxy.
Use no official-roster or native as-of claim.

For both laws, named candidates are earlier starters whose latest
released start belongs to this team, with a start for it from the last
30 calendar days and among its last 20 released team starts. A player
with no such start remains in `other`. Use recent starting frequencies
with half a pseudo-start per named goalie. When names exist, use the
last 30 resolved prior eligible forecasts for this team's observed
outside-list rate, with Beta(1,9) smoothing, to reserve `other` mass.
If no names exist, forecast `other` with probability one and report
these cold-start fixtures separately. Exclude those from the primary
paired comparison and from learning the outside-list rate.

For the rotation law keep `other` mass fixed and renormalize the named
weights. On days without a previous-calendar-day team fixture, multiply
the latest released starter's weight by 1 + strength. On consecutive
days, multiply each weight by 1 − strength × that goalie's incumbent
start probability locked on the previous slate. A name absent from that
lock gets probability zero for this adjustment. No previous-day actual
starter is imputed or used. Match the same roster proxy and results for
every law.

Grid strengths 0, 0.25, 0.50, 0.75. Minimize pooled multiclass log loss
on eligible 2013–14 through 2015–16 starts, requiring 500 matched starts
per season. Break exact ties toward smaller strength. Freeze the choice
before evaluating 2016–17 through 2025–26, all seasons previously exposed
to other NHL model development. Retain strength zero as incumbent.

Report multiclass sum-of-squares Brier and log loss, top-label and
outside-list calibration with fixed 10 equal-width bins, cold starts,
unmatched labels, named roster coverage, and consecutive-day splits.
Use 1,000 whole-game and whole-date bootstrap replicates, seed 782,
for descriptive paired 95% percentile intervals. Replay and lock the
two laws before joining each slate's starter outcomes. A date is
reconstructed and does not establish prospective performance.
