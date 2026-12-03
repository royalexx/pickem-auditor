# 2025 QB opponent-volume adjustment

**Do not carry forward this adjustment.** The [protocol](NFL_QB_2025_OPPONENT_VOLUME_PROTOCOL.md) was locked at `665ef380f971cb1832eb0eaa10038021f2ecb054` before scoring. The test used only 2025 development outcomes, with 2023–24 history used by the unchanged frozen control. The 2026 temporal holdout and the zero-hurdle candidate were outside the comparison.

The multiplier used earlier nflverse team attempts allowed by the opponent relative to the typical volume of the offenses it previously faced. The target offense never contributed to that factor. Same-week games and labels available after the freeze were excluded. The factor ranged from .887 to 1.154, with 83 neutral fallbacks from insufficient prior comparisons. The original probability of zero was preserved in the full-cohort comparison.

| Slice and metric | Frozen team-history | With opponent factor | Paired delta and descriptive 95% week interval |
| --- | ---: | ---: | --- |
| All 446, CRPS | 7.2324 | 7.1734 | −.0591 [−.1837, +.0481] |
| All 446, log loss | 5.2633 | 5.2511 | −.0122 [−.0336, +.0065] |
| All 446, signed bias | +4.5464 | +4.5885 | +.0421 [−.0541, +.1291] |
| 394 observed-positive, conditional CRPS | 4.8335 | 4.7517 | −.0819 [−.2024, +.0231] |
| 394 observed-positive, conditional log loss | 3.6074 | 3.5936 | −.0138 [−.0379, +.0074] |
| 394 observed-positive, conditional signed bias | +1.0455 | +1.0750 | +.0295 [−.0853, +.1426] |

All 544 scheduled team-games remained represented, including 98 without sufficient frozen player history. The 446 matched rows retained all 52 zero-attempt outcomes and 51 schedule-labelled nonstarts. The observed-positive slice is a separate conditional diagnostic. Both mean absolute bias criteria failed because each already-positive signed mean bias increased. The proper-score differences were small and every interval covered zero. Keep the frozen control and close this specific opponent adjustment rather than tune it on the same season.

Run against the seven static source files listed in the [2025 volume results](NFL_QB_2025_RETROSPECTIVE_RESULTS.md):

```bash
python -m scripts.nfl_qb_opponent_volume_2025 /path/to/seven-csvs
```

The [compact report](../validation/nfl_qb_2025_opponent_volume.json) contains exact input hashes, weekly denominators and bootstrap intervals. The CLI reproduced it byte-for-byte, SHA-256 `ad2a9d8be0999443028ee73b2c80975f6dae46f29dfc4457abddc2c697cee9ab`. Thirteen focused tests passed. A distinct dropback hypothesis would first need a common explicit attempts, sacks and scrambles definition across the historical input and final target.
