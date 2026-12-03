# NBA daily assists shadow adapter

NBA regular-season assists only. This sidecar uses the frozen `3d2469f45952f7526e0742ea755d4bf509201b92` offline assist emitter. Five settled same-team player appearances estimate a smoothed assist share, and five preceding complete team totals supply the Poisson mixture. The reference Poisson receives the exact mixture mean. Both arms are conditional on playing and having an explicit assist count. The comparison isolates the distribution shape at the same mean. The adapter carries no calibrated line or selection confidence.

| Model ID | Model specification SHA-256 |
| --- | --- |
| `PA-V25-NBA-ASSIST-PRIOR-TEAM-POOL-1` | `c8517b19d935e2636eb0d97f77300447f4cd9073d0fedf70a39a7b8879e33ae9` |
| `PA-V25-NBA-ASSIST-SAME-MEAN-POISSON-1` | `2dce30eae1c8f482ba103de4091b3c4310a8afe167d8e722cb15b873d297f746` |

## Coordinator handoff

Use `predict(bundle, generated_at)` in the daily NBA dispatch after its native schedule recheck. Supply the NBA common-slate plan, game ID, pinned cutoff no later than `opens_at`, normalized earlier FINAL rows available by the cutoff, and explicit regular-season IDs for that export and target. The normalized records drop season type. Carry the season-phase evidence from the archived scoreboard upstream and exclude Cup finals and non-regular games. Use the same bounded historical source window as the daily incumbent if corresponding candidate coverage is desired. The adapter's eligible candidates and all abstentions stay separate from the incumbent's four-appearance eligibility. Enforce the existing half-open worker window `[opens_at, stop_at)` before staging, and let the coordinator govern the actual seal/deadline. The adapter packet includes input and plan digests and distinct model IDs, distribution laws, candidate and forecast counts.

Store this as a separately hashed multi-model sidecar. The deployed #217 native verifier and grader reproduce incumbent rows and consume histograms only. The shared integration needs a separate sidecar stage, verifier and grade dispatch. Verify selected model IDs, spec hashes, packet hash, and native plan revision and recheck before any on-time sidecar seal. Do not feed analytical laws to the incumbent histogram grader. The daily morning comparison should use the exact same scored event, player, team and stat intersection and retain each model's unmatched and abstained denominators. This branch supplies the adapter and offline grade functions for the shared owner. It doesn't register a runtime, change an incumbent, or alter the daily schedule.

Use `grade(packet, final)` on the existing normalized verified FINAL artifact. Join by exact event, start, teams and `(player, team, "assists")`. A played zero is valid, absence is `NO_EXPLICIT_PLAYED_STAT`, and analytical CRPS and log loss use the complete law. Poisson variants are distinct from the incumbent finite histogram, so keep its structural infinite log-loss rows explicit.

The frozen points NB depends on prior same-player minutes alongside points. #217's normalized final and prepared model history omit `observed_workload_minutes`. Minutes also need the player minute history itself. Both remain out of daily activation on these inputs. The adapter neither synthesizes workloads nor reads raw provider sources.

## Public local entry points

```bash
python -m research.nba_ws2.daily_assist_adapter forecast BUNDLE.json GENERATED_AT PRIVATE_PACKET.json
python -m research.nba_ws2.daily_assist_adapter grade PRIVATE_PACKET.json FINAL.json PRIVATE_GRADE.json
```

The opt-in historical test reads pinned, already available hoopR static calendar and box files. Simulate #217 deadline functions by exporting the exact core source without starting a scheduler.

```bash
git show 4df20e5097b6671221f9030d4629478e5bbbc99d:v2/freeze_pipeline.py > /tmp/nba-shadow-core-217.py
NBA_DAILY_STATIC_ROOT=STATIC_DIRECTORY NBA_DAILY_217_CORE=/tmp/nba-shadow-core-217.py \
NBA_DAILY_HISTORICAL_EVIDENCE=/tmp/nba-daily-assist-simulation.json \
python -m pytest -q tests/test_nba_daily_assist_historical.py
```

The fixed 2025-11-18 slate uses the ESPN-derived final schedule and explicit positive-minute box statistics, projected into the native normalized schema. Availability is reconstructed at D+2 Toronto midnight. The runner forecasts inside the pinned deadline work window, opens target FINAL files for grading only after emitting the packets, and uses the exact incumbent core forecast. Available-final clocks and plan revisions are simulated. The test does not establish observed live capture, next-morning grading availability, or seal durability.

Across six games and 199 earlier finals, each assist sidecar had 186 candidates, 161 complete forecasts and 120 explicit played-assist grades. All 120 graded rows were common with the incumbent. The prior pool, same-mean Poisson and incumbent CRPS were 0.94622, 0.94722 and 0.95246. This one slate is an integration check. [Exact coverage, model hashes and packet hashes](DAILY_ASSIST_SIMULATION.json)
