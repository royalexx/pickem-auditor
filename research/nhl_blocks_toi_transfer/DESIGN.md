# NHL blocks with propagated pregame TOI

Phase 7 research under PA-V25-MASTER-2026-11-09 v1.1. Freeze the
full blocks Gamma–Poisson at 48aace6 and the selected 25% standalone
TOI peer law at ad7451d. The earlier hits TOI rejection used a
different outcome and exposure model.

Use only player/team/game/date matched forecasts and the exact same
last-eight, same-team/F-D prior workload history. Verify the archived
blocks and SOG source history agrees on identity, team, opponent,
position, TOI and source record prior to updating. Reconstruct the TOI
law with its fixed embargo and verify the recent history and peer
histogram against its persisted lock. Keep the frozen block posterior
shape and rate, opponent and team factors, and empirical eligibility.
A team pressure factor therefore multiplies every exposure scenario
equally. The original median TOI stays the benchmark.

Use one fixed three-arm comparison with no fitting. Given original
p0, shape r and median workload m, preserve r and set the NB odds
(1-p)/p to ((1-p0)/p0)*T/m. First compare the original median benchmark
to a deterministic plug-in at the TOI distribution's mean. Then
average negative binomial laws over 16 fixed equal-probability TOI
quantile cells represented by their within-cell means. This is a
numerical approximation to the exposure integral, preserving mean
TOI exactly while retaining between-cell variance. Every component
retains its complete unbounded count support. Record how much TOI
variance the approximation retains. There is no target TOI,
cutoff-dependent choice or tuning on 2016–25.

Score the same valid played outcomes under all arms. Compare
mean-only against the median proxy and TOI mixture against both.
Report CRPS, full-support log loss, zero and 3+ count calibration,
availability and whole-game/whole-date 95% paired bootstrap intervals
(1,000 draws, seed 782). Numerical CRPS truncation is permitted only
with the existing 1e-9 upper error bound. Keep the frozen models if
evidence is inconclusive or trade-offs do not justify research
advancement. The decade is reconstructed and historically exposed.
No change to hits, SOG, production or the one-evening trial.
