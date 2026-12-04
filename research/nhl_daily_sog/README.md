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

## Archive-local boundary for large receipts

The hosted runner's `--root` and `Archive.get` operate on local
filesystem JSON envelopes. The normal finalizer writes the empirical
seal and its readback, the opt-in sidecar freezes separately, and the
ordinary morning grader writes a digest-addressed report. The
[hosted ADR](../../docs/architecture_decisions/ADR-20261201-v25-hosted-orchestration.md)
documents the private authoritative archive root. That documents the
ordinary runner's placement. This branch has no evidence that a
separate detached attachment is enabled or authorized to see that
root, and does not attempt to obtain that access.

For a future authorized daily host that already has the archive
mounted read-only, call the bounded CLI on that host. The inputs are an
already-frozen sidecar plus its ordinary sealed forecast and normal
morning grade. The command has no fallback, archive write, source
fetch, connector read, or historical issuance path.

```sh
python -m research.nhl_daily_sog.local_summary "$ARCHIVE_ROOT" "$NHL_PLAN_KEY" "$OFFICIAL_GRADE_SHA256"
```

Only the aggregate crosses the process boundary. It binds the event,
original full seal and final-source digests, immutable deadline and
freeze clock, ordinary grade and sidecar/model digests, matched
denominators, and score summary. Output is capped at 4,096 bytes.
A mismatched fixture, content digest, or post-cutoff seal or sidecar
readback produces a failure. No individual forecast or grade rows
are exported.

A fresh synthetic hosted run used the ordinary dispatch, finalize,
existing `freeze_archive` and normal grading path for 64 forecasts.
Its empirical seal was 166,987 bytes. The archive-local invocation
returned 1,278 bytes, with 60 paired outcomes and four unmatched.
The local test verifies no writes or additional source requests and
checks late and mismatched inputs. This proves the code path on a
local archive fixture. It does not prove mounted access from the
intended detached host or authorize a change to a notebook, mount
or schedule. Until the host owner provides an authorized archive-local
invocation with read-only access to those ordinary artifacts, the
daily attachment remains disabled.

The Dec. 3 New Jersey–Ottawa event 2026020449 stays missing from the
separate evening pilot under its rejected read. This proposal neither
reopens that read nor applies to that trial.

The aggregate verifies the original pregame schedule recheck and
recomputes the fixed NHL worker window from the confirmed fixture.
It compares the preserved sidecar to the exact pinned 80/20 model
and its sealed input rows in memory. There is no reissuance. It then
resolves the ordinary grade's exact final-source reference and checks
its event, body hash and graded counts. Fixed output fields and
validated numeric ranges keep candidate identifiers out of the
aggregate.

The existing hosted grader at 4df20e5 writes the report, but its
fresh source receipt can reside only in the temporary grading
journal. A collector may already have written a source envelope to
the shared archive. Its reference can differ if the observation
clock differs. The attachment requires the **exact** envelope
named by the grade. Missing reference data blocks the aggregation,
with no alternate lookup, fetch or archive write. The local fixture
publishes that exact envelope through ordinary collection before
grading. The real host's read-only placement and exact source
retention remain unverified dependencies.
