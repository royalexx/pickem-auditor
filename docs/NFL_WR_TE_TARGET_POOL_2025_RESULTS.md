# WR/TE reconciled target pool comparison

**No-go for this fixed target-pool challenger.** The [protocol](NFL_WR_TE_TARGET_POOL_2025_PROTOCOL.md) was locked at `d56267172260dbb428fe46ee86325d19570bc824) before scoring. The experiment adds a direct, finite eligible-target denominator and analytic marginal comparison to the existing pass-attempt allocation research. It leaves established target engines and the QB branches' previous candidates untouched.

| Metric on the same 2,438 observed-played pairs | Recent-player Poisson | Reconciled team pool |
| --- | ---: | ---: |
| Count CRPS | 1.3069 | 1.3143 |
| Count log loss | 2.1980 | 2.2357 |
| Signed mean error (targets) | +0.0926 | −0.4963 |
| Predicted zero rate | 10.79% | 13.44% |
| Zero Brier | .05786 | .06164 |
| Observations above forecast p90 | 10.75% | 15.42% |
| Outside support or infinite log loss | 0 | 0 |

The 15-week descriptive interval for paired challenger-minus-control CRPS was [−.0148, +.0306] and for log loss was [+.0163, +.0604]. Across 63 UTC dates, the respective intervals were [−.0162, +.0329] and [+.0154, +.0629]. Both proper-score point criteria and the absolute signed-bias criterion failed. The pool estimated too few targets on average and missed more upper-tail observations. The observed zero rate was 8.65% (211 explicitly observed zeros).

All 544 scheduled team-games were processed. The combined coverage ledger tracks prior candidates and postgame-only observations separately. It recorded 1,073 insufficient player histories, 450 rows with insufficient prior team games, 765 candidates without an observed played target count, 409 observed-played receivers outside the prior pool, and 64 outside-pool rows without a qualifying played target. Ninety-six team-games lacked three prior valid team counts. Observed-played status is applied after forecasting. Missing or unmatched rows were never assigned zero.

Run on the same static [nflverse releases](https://github.com/nflverse/nflverse-data/releases): schedule, players, and 2025 player stats, team stats and snap counts. Exact file hashes and weekly counts appear in the [result](../validation/nfl_wr_te_target_pool_2025.json).

```bash
python -m scripts.nfl_wr_te_target_pool_2025 /path/to/five-csvs
```

The offline CLI reproduced the result byte-for-byte, SHA-256 `dd294d097dd2fa37f95ebf44896bbfa26f412363c53f8626bffe2ef78e5e4088`. Sixteen focused tests passed. Keep the recent-player baseline for this scoped comparison and close the fixed shrinkage challenger. The 2026 sample remains unused. Before a separate WR/TE role experiment, prioritize the 409 observed-played identities missing from the pregame pool. A valid next design would need pregame evidence of role entry or team changes, with a fresh comparison.
