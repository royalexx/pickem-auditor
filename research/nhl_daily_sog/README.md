# Proposed NHL daily SOG shadow sidecar

Research proposal under PA-V25-MASTER-2026-11-09 v1.1. This branch is
based on the hosted deadline runner at 4df20e5. It adds isolated code,
an opt-in proposal and a local integration test. It changes no
existing runner, active configuration, schedule or one-evening trial.

## Model and matched scope

The challenger adds the fixed 20% Gamma–Poisson count component
selected at 41e69f8 to the same empirical SOG histogram used by the
daily comparator. Shape is 0.5 plus total prior shots; rate is 0.5
plus prior appearances. Both outputs are conditional on an explicit
played count. Require 5–8 frozen appearances, so daily empirical
rows with four games remain visible and unpaired. The historical
experiment's separate position/TOI peer-admission screen is not
available in the daily empirical forecast contract; record this
as a distinct live-shadow population and do not pool its results
with the historical test or the one-evening trial.

Candidate IDs bind the plan revision, exact event, player, team and
stat. The sidecar freezes the incumbent model hash, individual
empirical input hash, exact challenger model/adapter hash, and full
count parameters. The zero and 5+ predictions are diagnostics.
The ordinary SOG grades supply a count only for explicit played
rows. The comparison preserves all paired outcomes, infinite
empirical losses, the common-finite log-loss denominator, forecast
coverage and missing grades. No authentic offered contract appears
in this forecast path, so confidence stays unavailable and ranks
remain zero.

## Activation and rollback for the shared owner

The proposal file is disabled and is not read by any job. After
review on the actual intended runner revision, vendor the adapter
and pin the reviewed commit and SciPy environment in the hosted
research workspace. Keep a separate, explicit opt-in by stat/model.

1. In the existing finalizer path, call `freeze_archive(archive,
   plan)` only after an NHL empirical seal has been written and
   independently read back on time. Run before the existing
   deadline. The separate sidecar must itself be read back before
   the deadline. The adapter abstains on a missing or late seal.
2. In the morning, pass the normal completed NHL `GRADED` report to
   `grade_archive(archive, plan, report)` after the existing grade
   archive write. Never run a second grading fetch. Use the normal
   grade seal identity to match the forecast. Do not backfill a
   sidecar after the deadline.
3. Surface this comparison as a separate daily research item.
   Preserve the empirical artifact and report. Mixed model results
   stay out of production selection, training, ranking and C10.
   To roll back, disable or remove the two proposed hook calls.
   The existing empirical runner needs no migration.

The blocks endpoint is unavailable. The actual normalizer projects
only SOG into the day's NHL usable history and grades
(`v2/freeze_sources.py`, `CORE_STATS["NHL"]`). The daily forecast
history contract also lacks the TOI, F/D peer and paired team/opponent
aggregates required for the frozen blocks law. No blocks row or
secondary provider path is wired here.

```sh
python -m pytest -q tests/test_nhl_daily_sog_sidecar.py tests/test_v25_deadline_hosted.py
```

The local clock-controlled test runs the actual hosted dispatch,
finalize and ordinary NHL grade against fixture payloads. It then
compares the sidecar with the saved grade and verifies the hook made
zero additional source requests. It covers below-minimum history,
unmatched actuals, an infinite empirical loss and late/missing input.

The sidecar requires a content-addressed empirical model with the
exact hosted model ID, an on-time seal and readback clock, and an
event-stage clock inside its window. It recomputes the sealed rows
from that exact model with the hosted origin rules, so a row with a
target-event history entry or an observation after preparation or
window opening cannot enter the pair. Morning comparison considers
only row grades inside a `FINAL` event. The test suite exercises these
guards using otherwise valid content hashes and the normal hosted
fixture. This remains a disabled proposal.
