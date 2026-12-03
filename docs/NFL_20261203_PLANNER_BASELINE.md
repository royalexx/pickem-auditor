# December 3 NFL prospective acceptance baseline

**Planner verified. Freeze and grade pending evidence.** Phase 0R P0R-02/03/07. Deepnote project `9cc31536-93be-44db-bdeb-06fba3f61410`, notebook `1d5e062bd3a64a8db441069f971a046d`, successful planner run `bd9c63c3-e015-4faa-b393-ec0780fa92ca`. The compact run and archived `days/2026-12-03.json` agree on one NFL event and model reference `6045d0640975bce571f0f520eada603ae2838a279c15c3d2696fce2c66c2825e`. Model bytes and NFL forecast coverage are outside this planner check.

Read back both original hosted envelopes. Recomputed the day-body SHA-256 `b9259066d6aef46d892c4fe8b18951381f80847a75680a185cfd2530692383d4` and schedule receipt content address `7dbb2828a2cc5456f82b3a38f37bf2086c2c9d27e3695e7faaaa4b5172a2d1e5`. The archived ESPN payload decoded and verified against raw SHA-256 `2e878d510595a64aff5e3f298c363fd75f7f982a1a51b66742a339651c9c533b`. The board was observed December 3 at `11:02:48.380704Z`. Recomputed the plan from the archived board using `freeze_sources.all_events` and `freeze_pipeline.plans` at #217 `4df20e5097b6671221f9030d4629478e5bbbc99d`. The plan matched exactly, with canonical SHA-256 `21b68d492980378e897b622d7072f4feeb74fcb11d94b15b44040eee7a56fcbf`.

| Field | Original plan |
| --- | --- |
| Toronto date and ESPN event | December 3, `401873096`, `STATUS_SCHEDULED` |
| Teams | Kansas City away (`12`), Los Angeles Rams home (`14`) |
| Kickoff | December 4 `01:15Z` / December 3 20:15 EST |
| Hosted dispatch and stage window | December 4 `[00:15Z, 00:28Z)` |
| Hosted finalizer and seal readback window | December 4 `[00:30Z, 00:45Z)` |
| Native #215 source capture window | December 4 `[00:15Z, 00:45Z)` |

Native #215 (`e3d4050f1b7a95a4361ff2b00ab9017bb1ce5236`) preserves the first acquisition claim, binds `event_401873096/snapshot.json` to its own fresh archived scoreboard, and hashes that snapshot in `FIRST_CAPTURE.json` before T−30. These receipts apply to the native research collector. The hosted roster-free shadow instead uses a separately staged forecast or abstention and an independently read-back seal. Each collector must use its own original evidence and clock boundaries.

For the hosted audit, use key `2026-12-03_NFL_401873096` under `reports/v25_deadline_hosted_v1`. Require `claims/<key>.json` and `stages/<key>/401873096.json` plus `401873096.ready.json`, with matching plan and packet digests. Recheck the archived in-window ESPN receipt against event ID, both official team IDs, kickoff and scheduled status, and require claim ≤ recheck observation ≤ stage ≤ ready before `00:28Z`. Confirm the original model digest and prior FINAL lineage for any staged forecast. Require `seals/<key>.json` and `seals/<key>.check.json` with matching digest and readback strictly before `00:45Z`. Account separately for forecast rows, abstentions and deadline failures. After official FINAL, require the original FINAL source receipt and `grades/2026-12-03/<key>-<digest>.json`, joining exact original event, team, player and stat identities. A valid abstention seal supplies no forecast to grade.

Offline verification passed the original #215 scoreboard-binding regression (one test) and the exact #217 hosted receipt suite (four tests). Only the planner and its archived source were examined for the live event.
