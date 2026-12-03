# WR/TE prior-snap role-entry result

**No-go.** The [coverage protocol](NFL_WR_TE_ROLE_ENTRY_2025_PROTOCOL.md) was locked at `c1d9ad91d4d5835057599f5f3d27209e45282a39`. A player outside the existing pool was admitted only if his latest available prior snap row showed at least 20 offensive snaps as a WR/TE for that team within 84 days. Latest ties and ambiguous ID mappings were excluded. The input clocks use a retrospective 48-hour lag. No target-game data was used to construct either candidate set.

| Measure across 544 team-games | Frozen pool | Expanded pool |
| --- | ---: | ---: |
| Candidates | 4,726 | 4,857 |
| Observed-played target observations captured | 3,232 | 3,254 |
| Recall (denominator 3,641 observed-played player-games) | 88.77% | 89.37% |
| Observed-played target precision proxy | 68.39% | 67.00% |

The rule recovered 22 of 409 misses (5.38%), meeting the recall requirement. Only 22 of the 131 additions (16.79%) had a qualifying observed-played target outcome, below the 50% minimum. Those 22 included three explicit played zeros. A further 16 additions had positive offensive snaps with no qualifying target outcome, and 93 had unmatched participation or target evidence. No added row showed explicit zero offensive snaps. Even counting all 38 appearances with positive evidence gives 29.0% of additions. Unmatched rows stay unresolved. The [machine-readable result](../validation/nfl_wr_te_role_entry_2025.json) retains weekly counts, including the early weeks with thin history.

The frozen target count laws were reused only for the original candidate definition. Neither was changed or rescored. There is no fallback distribution and no count-score claim for the new admissions. The 2026 sample was unused. Keep the old candidate pool for this comparison. A distinct future study would need contemporaneous evidence for first appearances or role changes, which a same-team prior-snap proxy cannot anticipate.

```bash
python -m scripts.nfl_wr_te_role_entry_2025 /path/to/five-csvs
```

The same static sources as the [target pool study](NFL_WR_TE_TARGET_POOL_2025_RESULTS.md) are pinned by byte hash in the result. The command reproduced byte-identical output, SHA-256 `2922dc5d6d9d4d32c7b67ee4bbef555b691c2c1cbf028ecb8d1bd46bed25fb87`. Eighteen focused tests passed.
