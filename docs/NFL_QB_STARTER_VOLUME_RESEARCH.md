# NFL starter pass-attempt volume research

PA-V25-MASTER-2026-11-09 v1.1, bounded Phase 1.5 QB opportunity research. This offline challenger predicts full-game QB pass attempts conditional on a confirmed pregame start, including early exits after that start. Dropbacks remain out of scope until the same-source outcome definition separates attempts, sacks and scrambles. The implementation uses no target-game realized snaps or team volume.

The control freezes the most recent 12 available starts by that quarterback at one cutoff before the evaluation window, with a minimum of four. Each start contributes a Poisson component with rate equal to observed attempts plus 0.5. The challenger blends that distribution with up to six most recent same-team starts available before the target freeze, within 365 days, with a minimum of three. Team history uses prior starting quarterbacks' actual attempts as an estimate of the team's recent usage environment. Its mixture weight is n/(n+6), at most half. The full nonnegative count distribution remains available as component rates and weights. Neither rule fits parameters to the scored games.

## Offline entry point

```bash
python -m scripts.nfl_qb_starter_volume bundle.json /path/to/source-root --outcomes outcomes.json
python -m pytest -q tests/test_nfl_qb_starter_volume.py tests/test_phase15_qb_archive_bridge.py tests/test_phase15_diagnostics.py
```

Omit the outcomes file for inference. The CLI builds all forecasts before opening the outcome file. The bundle uses schema `nfl-qb-starter-volume-1` and a timezone-aware `baseline_cutoff_at`.

- `targets` lists every candidate by event, team, player, season-week string, kickoff and input freeze. Keep backups and candidates missing evidence in this list. Use `event_id`, `team_id`, `player_id`, `week`, `kickoff_at`, and `freeze_at`.
- `starter_receipts` gives one original reference per event/team with `archive_path`, `sha256`, and `retrieved_at`. The source file is an authorized adapter's original archived `nfl-qb-original-starter-1` document with exact event/team/player, `status=confirmed_starter`, `is_postgame=false`, and publication time if known. The CLI checks bytes, identity and possession within six hours before freeze. Use independently attested source semantics before supplying a record. A depth chart, projection or final box score cannot establish the target starter.
- `history` contains one explicitly observed prior starter per event/team, with the same identity, `started=true`, `kickoff_at`, `available_at`, and integer `pass_attempts`. Current and future games and late observations are excluded. Historical history need not contain a projection for the target game.
- The optional separate outcome file lists exact event/team/player, `available_at`, and explicit integer `pass_attempts` from a source-supported final. Missing outcomes stay missing. The operator supplies source lineage for normalized historical and actual rows. This interface validates the stated chronology and starter bytes. Publication authority remains upstream of the model.

## Evidence and limits

Three checked-in NFL feature exports contain 87 pass-attempt rows and no confirmed pregame starter field. The older strict-starter work at `d4c96a5b2e09238a92cbbab769299957e64c88b` records that the frozen 2024 QB cohort had zero source-qualified pregame starters. There were no authentic matched games available for this run. No real-world score or improvement claim follows.

The CLI fixture produces six matched rows, one per synthetic week. With intentionally low frozen QB history and higher team volume, control → challenger was CRPS 12.6842 → 7.0232, log loss 6.7745 → 3.9116, and mean forecast-minus-actual bias −15.50 → −10.33 attempts. Weekly challenger-minus-control CRPS was −4.7891, −5.1883, −5.5500, −5.8734, −6.1585 and −6.4066. Log-loss deltas were −1.7650, −2.1857, −2.6235, −3.0735, −3.5323 and −3.9977. Bias increased by 5.1667 attempts toward zero each week, while the challenger still underpredicted. The synthetic week-cluster 95% ranges were [−6.0861, −5.2171] for CRPS and [−3.4606, −2.2664] for log loss. They exercise the interval code on constructed data. The denominator fixture retains seven attempted candidates with four paired scores, one backup, one missing starter receipt and one missing paired actual. The test suite passed 29 tests.

Next, use already archived or future independently confirmed pregame starters with explicit final attempts and a locked cutoff. Compare paired CRPS, log loss and signed bias by week. Report early exits and team changes separately where observed and retain missing features and candidates. The mean remains a simple team-volume correction and does not explain score-state effects. This checkpoint provides no formal Phase 2 selection or release decision.
