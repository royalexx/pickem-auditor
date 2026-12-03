# Offline QB pass-attempt forecast

Run `python -m scripts.nfl_qb_forecast_only bundle.json > forecasts.json`. The CLI reads one local JSON file and emits the matched frozen volume and hurdle laws or an abstention per requested team-game. Use one forecast instant per file. All clocks require timezone offsets.

| Input field | Contents |
| --- | --- |
| `schema` | `nfl-qb-forecast-only-1` |
| `as_of` | Forecast timestamp strictly before every target kickoff |
| `baseline_cutoff_at` | Frozen player-start history cutoff, at or before as-of |
| `targets` | Rows containing event_id, team_id, player_id, week, kickoff_at, freeze_at (equal to as-of), and continuity (stable or uncertain). Use unknown-presumed-qb for unresolved identity. |
| `history` | Prior observed starter rows with event_id, team_id, player_id, kickoff_at, available_at, started (true), pass_attempts (nonnegative integer). |
| `prior_presumptions` | Prior presumed-QB rows with those same IDs and clocks, continuity and pass_attempts, with started omitted. Provide only observed or reconciled counts for the player originally presumed, even when another QB started. Omit missing counts. An empty list uses the frozen cold start. |

The caller supplies the locked prior-only presumed starter and continuity, including for the historical presumption cohort. See `locked_targets` in the retrospective replay for its benchmark rule. The CLI checks input shape, identities and declared clocks. It cannot authenticate when the caller obtained an input or establish the continuity classification. It excludes target events entirely, rejects late observations, and additionally applies the frozen 48-hour minimum delay to the hurdle label history. Supply the complete eligible historical label cohort for the intended cold-start policy. The baseline history cutoff, model and input must be locked before the trial.

The volume law is a Poisson mixture with rate and weight pairs. The hurdle uses its own reported zero mass and scales the volume law conditional on a positive count by one minus that mass. A presumed QB may record zero attempts. Both laws abstain together if the required prior-start history is insufficient. No current outcomes are read or accepted. The rejected RB and opponent adjustments are outside this entry point.

The next independent test is a preregistered prospective shadow comparison with unseen slates, timestamped input snapshots frozen before kickoff, and eventual separate matched settlement, including zeros and missing outcomes. Judge it using the existing paired CRPS, log loss, zero calibration and width criteria. This interface does not change the earlier hurdle holdout verdict.
