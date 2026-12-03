# Detached daily shadow pool

Preserves hosted baseline `4df20e5097b6671221f9030d4629478e5bbbc99d`.
NHL model and scoring come from `c21423f8e622420b56508ce6f5ecf501db407bc6`;
use the guarded coordinator entry point, not the raw adapter hooks.
Default is disabled. The only active family with the explicit opt-in is NHL
played-conditional SOG 80/20 versus the empirical law. NBA assists at
`5740c98bbea9737779b4ad10ffb8c47da00443db` needs a verified pre-opening
regular-season export with archived scoreboard phase and explicit season IDs,
which the sealed candidate rows omit. NFL and other NHL families stay disabled.

After independent QA and the separately approved canary, use a pinned checkout and private
persistent pool outside the hosted archive. Keep ordinary tick and morning
runner, its ZIP and hashes exactly as deployed. Use the already available
archive read-only and invoke the attachment independently; do not make the
ordinary scheduler wait for it or pipe its results into incumbent selection.

```sh
umask 077
python -m research.daily_shadow emit --enable-nhl-sog --day TORONTO_DATE \
  --archive NORMAL_ROOT --pool PRIVATE_ROOT
python -m research.daily_shadow score --enable-nhl-sog --day TORONTO_DATE \
  --archive NORMAL_ROOT --pool PRIVATE_ROOT --normal-morning ORIGINAL_MORNING_SUMMARY.json
```

Dispatch after normal seal readback and before the existing cutoff. Recheck
pending events only within authorized windows. Failed or late publication
leaves no scoreable ready record. If the host cannot expose normal artifacts
safely and in time to this separate process, leave the attachment disabled.
For morning use the next Toronto day's original normal summary, which
identifies each ordinary grade by digest. Missing grades remain unresolved.
Scoring never reruns providers or waits on behalf of the 06:00 job. It
reports shared paired CRPS, common-finite log loss, infinite counts and
coverage. Each stored comparison is content-addressed by the actual grade.
No authentic as-of contract is available, so selection confidence is null.

Before activation verify the pinned synthetic canary and real storage
permissions and latency with the owner after the current slate. This
proposal does not rebuild or replace the normal runner ZIP. Rollback is
removing the detached invocation/opt-in, preserving the shadow evidence.
Never backfill an emission after cutoff.

```sh
python -m pytest -q tests/test_v25_daily_shadow.py tests/test_nhl_daily_sog_sidecar.py tests/test_v25_deadline_hosted.py
```
