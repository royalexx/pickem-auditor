# Offline signed WR/TE yardage sidecar

The adapter reuses the frozen reception conversion strength 24 and signed mark strength 36. It stores the compound count law as the reception PMF and signed mark weights. Its paired reference is the evaluated full-support two-sided geometric law with the same signed mean and variance. The forecast command has no outcome argument. The scorer consumes a separately pinned weekly final and writes the actuals only to its own output. Neither command reads the live journal, calls a provider or substitutes ESPN receiving yards.

## Local reconstructed comparison

The four commands below use the already stocked 2013–2026 static nflverse CSVs, including 2019's weekly legacy player file when needed. Use separate private paths. Predate builds a filtered static view before invoking the native transforms. It excludes the target and later fixtures from history. The weekly command is a separate retrospective normalization of the target stat and snap files. Its completion and availability clocks are reconstructed, so these artifacts cannot be used as prospective timing evidence.

```bash
python -m scripts.nfl_signed_yards_sidecar_static predate STATIC_NFLVERSE EVENT.json FEATURES.json
python -m scripts.nfl_signed_yards_sidecar forecast FEATURES.json FORECAST.json
python -m scripts.nfl_signed_yards_sidecar_static weekly STATIC_NFLVERSE EVENT.json WEEKLY.json
python -m scripts.nfl_signed_yards_sidecar score FORECAST.json WEEKLY.json SCORE.json \
  --forecast-sha256 "$(sha256sum FORECAST.json | cut -d' ' -f1)"
```

The real smoke was Nov. 29, 2026, Saints at Bengals. The nflverse and ESPN event IDs were `2026_12_NO_CIN` and `401873087`. Kickoff was 18:00 UTC and the reconstructed cutoff 17:00 UTC. All 14 feature-eligible candidates mapped to unique ESPN IDs. New Orleans issued eight laws and Cincinnati six. The separate weekly final scored six and five respectively. The remaining two and one lacked explicit qualifying weekly rows. No league-wide forecast performance claim follows from this fixture.

| Private artifact | SHA-256 |
| --- | --- |
| Predate features | `593bdc3d5ca24a70405ea973b61d0a445f735e31cae64c0828445c99865e7e9a` |
| Frozen forecasts | `966aeae2f9a0b0ff4074f9113f5e13851b9ad2224f1eb8aa22369542a8708b08` |
| Separate weekly extract | `b02e012463d60dba08208698b1578ec3654f11412a6a25a7add746ec0a339105` |
| Separate score report | `2a276a944a2e537f65f403c50572b8d98f884d85b653861eff38f2d48305a8b7` |

## Prospective handoff contract

- Supply a `nfl-signed-yards-features/1` object with mode `prospective`, actual `observed_at`, SHA-256 `sources` mapping, and an `event` with `event_id`, `espn_event_id`, `teams`, integer `season` and `week`, `kickoff_at` and `cutoff_at`. Supply both teams' event identity and the cutoff independently of any target outcome. In `players`, each row maps `player_id` (GSIS) to `espn_player_id`.
- In `history`, each row contains `event_id`, `team`, integer `season` and `week`, `kickoff_at`, `available_at`, `pool` and `players`. `pool` is the already reconciled team target total or null. Player rows contain `player_id`, WR/TE `role`, explicit played `targets`, `receptions`, and signed `receiving_yards`. Missing catches or yards stay null. Role must be null when catches are missing. Supply all earlier eligible games needed for cumulative role marks and at least the locked six-game same-team windows. Weekly participation and reconciliation must be applied by the source adapter before publishing this bundle.
- An upstream owner must authenticate chronology, completeness, official identities and source semantics. The CLI checks declared timestamps and hashes, and does not authenticate their publisher. Its prospective forecast requires `--features-sha256`, enforces both actual execution and completion before the cutoff, and records the wall-clock completion timestamp. An external consumer must independently pin the resulting bytes before cutoff. The local `predate` producer emits only `reconstructed`.
- The independent `nflverse-weekly-receiving-final/1` requires the same `mode`, `event_id`, `espn_event_id` and `teams`, plus `completed_at`, actual `observed_at`, `source_sha256` and `rows`. Each row includes `team`, `player_id`, `espn_player_id`, `role`, `targets`, `receptions`, signed `receiving_yards` and `offense_snaps`. Prospectively pin the normalized final with `--weekly-sha256`. Scoring waits until its declared availability and requires the exact forecast digest. Event mismatch abstains and player mismatch abstains per row. No row is inferred to be zero.
- Zero-catch/nonzero-yard weekly outcomes are always explicit exclusions. The historical study had five such exclusions; this smoke had zero. A signed negative is eligible, and zero targets require explicit positive offensive snaps to qualify. Prospective rollout remains a separate authorization.

Twelve focused tests passed, including target-history rejection, forecast-only CLI, insufficient same-team history, event and player mismatches, late weekly availability, and the rare accounting exclusion. Official selection confidence and rank remain unavailable. Only code, tests and this report belong in Git.
