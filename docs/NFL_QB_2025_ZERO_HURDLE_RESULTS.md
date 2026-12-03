# 2025 presumed-QB zero-attempt hurdle results

The [rule locked before scoring](NFL_QB_2025_ZERO_HURDLE_PROTOCOL.md) at `560c83276571c50966b134c505d98b57a8a6bf04` estimates zero mass from earlier available outcomes and continuity. It preserves the frozen team-history distribution conditional on positive attempts. It uses the same presumed-starter target as the previous retrospective comparison.

| Cohort and metric | Volume only | Hurdle |
| --- | ---: | ---: |
| Season CRPS | 7.232 | 7.131 |
| Season count log loss | 5.263 | 3.564 |
| Season signed bias, attempts | +4.55 | −0.89 |
| Season 80% interval width, attempts | 24.35 | 32.73 |
| Season 80% coverage | 75.11% | 83.86% |
| Season zero Brier | 0.11653 | 0.11337 |
| Season expected zero count (52 observed) | 0.05 | 75.16 |
| Season log loss on actual zeros | 17.81 | 1.69 |
| Uncertain CRPS | 11.765 | 11.162 |
| Uncertain count log loss | 8.339 | 3.262 |
| Uncertain signed bias, attempts | +10.47 | −7.63 |
| Uncertain 80% interval width, attempts | 25.51 | 36.28 |
| Uncertain expected zero count (22 observed) | 0.02 | 37.66 |

The exact original cohort was retained: 446 paired across 544 scheduled team-games, with 98 volume abstentions and no missing attempt outcomes in this release. The uncertain group had 67 scored of 96 scheduled and 21 of 67 scored presumed starters failed to match the schedule's start label (31.3%). The stable group scored 379 of 448, with 30 of 379 misses (7.9%). There were 73 such misses across the scheduled universe, 51 among scored rows. Among the 52 scored zeros, 50 had an unmatched snap record and two had positive offensive snaps in nonstarter relief. Three other scored relief rows had positive attempts. There were no explicit zero-offensive-snap rows. The unmatched rows cannot be classified as confirmed nonparticipants.

Mean zero mass was 16.85% overall versus 11.66% observed. The uncertain group received 56.20% versus 32.84% observed. No earlier 2025 labels were available at the first origins, so the locked Jeffreys cold start assigned 50% zero mass. Week 2 worsened by 5.96 CRPS. The season paired delta intervals were [−0.834, +1.002] for CRPS and [−2.694, −0.939] for log loss. Uncertain-group intervals were [−4.187, +3.703] and [−7.962, −1.437], respectively. These are descriptive week-cluster intervals on viewed development data.

**Carry forward one experimental comparator.** The locked mean-score rule passed. The improvement in count log loss and reduced zero Brier justify evaluating the hurdle on a fresh, unviewed cohort. Wider intervals, excessive uncertain-group zero mass, and the inconclusive CRPS intervals leave the current probabilities unvalidated. Hold the positive-count distribution fixed in the next comparison and preregister evaluation of the cold start before accessing new outcomes.

```bash
python -m scripts.nfl_qb_zero_hurdle_2025 /path/to/seven-csvs --compact
python -m pytest -q tests/test_nfl_qb_zero_hurdle_2025.py tests/test_nfl_qb_retrospective_2025.py tests/test_nfl_qb_starter_volume.py tests/test_phase15_qb_archive_bridge.py tests/test_phase15_diagnostics.py
```

The public CLI reproduced [the compact result](../validation/nfl_qb_2025_zero_hurdle.json) byte-for-byte, SHA-256 `53a02324557f9f54d33c3fd56a19e95ee36381220f0bc8f01d14724dddc5d5c5`. All 34 focused tests passed. Source hashes, weekly denominators and volume-only scores agreed exactly with the previous run.
