# Phase 7 frozen NHL count pairs

PA-V25-MASTER-2026-11-09 v1.1, research only. The SOG law is from
`aa4b22f`. The blocks replay module is copied byte-for-byte from
`48aace6`. The projected-TOI hits challenger at `43edd5d` is closed
as no-go. C10 uses a different SOG exposure challenger, comparator and
contract-level outcome. This entry point leaves C10 and production alone.

Run `python -m research.nhl_frozen_count.forecast packet.json`.
See the CLI fixture in `tests/test_nhl_frozen_count_forecast.py`.
Supply one upstream-admitted candidate per game, player and stat. Use
official game dates for day rules and aware timestamps for ordering.
latest_play_at identifies the latest historical played observation.
The upstream caller owns candidate selection and the as-of eligibility of
all components. The CLI does not build, fetch, or certify input history.

For SOG first apply the existing Phase 5 candidate eligibility and
`build_params` admission used by `nhl_sog_tail.population`. Then take
the latest eight within 60 days,
filter to the candidate's latest team, require four explicit played
counts, and supply the empirical histogram. For blocks use the latest
eight filtered to the candidate's latest team and role, with five
remaining. Supply projected opportunity inputs from the prior team and
opponent windows of up to ten games, each with five or more, the
off-player prior F/D rate per minute, and prior league means. The
existing research replay defines opponent pressure as opponent SOG
plus their attempts blocked by opponents. Use strictly earlier game
dates for all features. Output laws refer to the full-game official
count conditional on play with explicit stat. In the negative binomial,
p is the success probability and the variate counts failures.

## Proposed one-shot decision rule

Freeze a consecutive 60-date evaluation window before any forecasts
or outcomes and evaluate once after settlement. Use identical unique
game/player/stat pairs and separately report attempted, rejected,
abstained, forecast, matched played, missing/unknown and confirmed DNP
denominators. Report CRPS and log loss per stat, with game- and
date-block uncertainty (95% percentile intervals, 2,000 resamples,
whole games or seven consecutive dates respectively, seed 782), preserving infinite empirical losses and
reporting log loss on the common finite subset. Keep zeros explicit.
For research advancement require a favorable paired CRPS interval
under both cluster choices and no increase in common-finite log loss.
As proposed engineering tolerances, require absolute aggregate
calibration error no greater than 3 percentage points at zero and
2 points at the upper event, separately for SOG (5+) and blocks (3+).
Retain the comparator if any criterion fails or evidence is inconclusive.
Neither the plan nor this CLI registers a campaign or grants release.
