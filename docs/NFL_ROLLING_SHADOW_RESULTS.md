# NFL rolling shadow, 2016–2025

The [locked protocol](NFL_ROLLING_SHADOW_PROTOCOL.md) was committed at `ecdf97c` before scoring. The NFL-specific forecast and separate score commands ran at `7f4f2a48d3ba4494657a89b496fc1b654fd6b1de` on 532 Toronto-date slates and 5,278 regular-season team-games from all ten requested seasons. There was a 2016-only pilot before the full run. Static 2013–2015 inputs supply prehistory only, with inherited fixed model parameters and no model search during evaluation. Preseason and postseason are excluded. The schedule reflects historical final scheduling information. Availability uses a reconstructed Toronto calendar embargo and does not authenticate original pregame knowledge.

| Matched family | Scored rows | Count CRPS | Count log loss |
| --- | ---: | --- | --- |
| Presumed QB attempts | 4,291 | Player 7.3285, team 7.1043, hurdle 7.0790, opponent 7.1076 | Player 5.4532, team 5.0885, hurdle 3.6175, opponent 5.0893 |
| WR/TE targets, observed-played | 22,878 | Recent 1.4035, pool 1.4159 | Recent 2.2860, pool 2.3247 |
| RB carries, observed-played | 10,011 | Recent 2.8741, committee 3.0242 | Recent 3.4333, committee infinite (55 zero-mass outcomes) |
| **New presumed QB completions** | **4,122** | **Recent 4.8247, thinned 4.6543** | **Recent 4.9293, thinned 4.1030** |

The new completions law lowered CRPS by 0.1704 and log loss by 0.8263. With 1,000 paired league-week bootstrap replicates, seed 20261203, descriptive 95% intervals were [−0.2041, −0.1360] and [−0.9276, −0.7305], respectively. Interval coverage rose from 65.0% to 79.0%, with mean width rising from 11.91 to 17.72 completions. Mean overprediction rose from 2.11 to 2.19. The observed zero rate was 9.07%, against 0.06% predicted by thinning. Keep this as a distinct shadow research result. The zero failure prevents a persuasive overall forecast verdict and a future experiment would need a fixed participation-aware comparator on fresh evidence.

The QB hurdle's prior no-go remains in force. Its historical log loss improved, but its CRPS difference from the team comparator crossed zero in the week bootstrap and its average central interval widened from 25.28 to 33.51 attempts. The opponent variant remained virtually tied, with slight losses on both proper scores. WR entry recovered 186 of 3,853 missed observed-played identities (4.8%) on 1,052 admissions (17.7% precision proxy), so it remains a coverage-only no-go. WR/RB issued 29,496/13,534 forecasts per arm, of which 6,618/3,523 were unmatched for scoring. The result retains the remaining denominators, source rejects, per-season coverage and weekly score sufficient statistics.

## Model cards

| Candidate | Opportunity | History | Opponent | Updates | Outcomes | Tradeoffs |
| --- | --- | --- | --- | --- | --- | --- |
| QB player | Presumed prior starter | Up to 12 starts by annual cutoff | None | Rebuild yearly fixed player window | Presumed QB attempts | Trades roster immediacy for prior-only identity |
| QB team | Player plus six same-team QB starts | Player window plus team window | None | Rolling team counts, fixed player cutoff | Presumed QB attempts | Team opportunity can reflect a different passer |
| QB hurdle | Same positive law, continuity-specific zero mass | Same season prior presumption outcomes | None | Fixed pooled smoothing after the embargo | Presumed QB attempts | Width and uncertainty-cohort failure retain no-go |
| QB opponent | Team law rescaled by past defense faced | Same-season earlier matched opposing teams | Shrunk allowed volume comparison | Earlier weeks and embargo only | Presumed QB attempts | Retains original zero mass and rejected variant |
| WR recent | Prior player targets | Recent played rows from eligible team games | None | Prior-game window roll | Explicit played targets | No separate allocation constraint |
| WR pool | Reconciled team targets allocated via binomial | Same six-game team pool and shrunk WR/TE share | None | Prior-game window roll | Explicit played targets | Negative finite-support diagnostic |
| WR entry | Coverage from recent 20-snap role evidence | Latest unambiguous prior team appearance | None | Prior snap state roll | Explicit played coverage only | No count law, precision proxy is weak |
| RB recent | Player carry marginal | Recent observed played RB counts | None | Prior-game window roll | Explicit played carries | Player-only marginal |
| RB committee | Two Poisson team RB pools with conserved multinomial allocation | Historical state frequency and carry shares | None | Joint window of six team games | Explicit played carries | Structural zero for a historically zero-only role |
| QB completions recent | Player completion marginal | Four or more eligible starts in prior 365 days | None | Same starts used in challenger | Presumed QB completions | Fixed Poisson misses much of the spread |
| QB completions thinned | Team-mix attempt law times pooled player completion rate | Same completion history plus QB opportunity law | None | Same rolling starts plus fixed 12/20 shrinkage | Presumed QB completions | Wider intervals, large participation-zero gap |

## Reproduction and shared integration

Input releases are static [nflverse data](https://github.com/nflverse/nflverse-data/releases). Use games, players, and 2013–2025 regular-season weekly player and team stats and snap counts. For 2019 use `player_stats_2019.csv` when the newer weekly player asset is absent. Before direct game IDs are available, rows bind through unique historical season/week/team/opponent, including documented code aliases STL/LA, SD/LAC and OAK/LV. Aliases are for joining only. Ten unresolved player rows were excluded, nine in the 2019 legacy asset. Raw files and per-game forecast artifacts are private.

```bash
python -m scripts.nfl_rolling_shadow forecast STATIC_INPUT_DIR PRIVATE_LOCK_DIR
python -m scripts.nfl_rolling_shadow score STATIC_INPUT_DIR PRIVATE_LOCK_DIR > report.json
```

The [aggregate evidence](../validation/nfl_rolling_shadow_2016_2025.json) records all source hashes and the forecast-chain tip and last available-state hash. The raw CLI report SHA-256 is `de5362e5bca2eb57f9f835fc8278a810974220006b002ed740e6ee9cc8329ceb`. Identical-command recovery rebuilds the state from the verified input prefix and checks existing forecast bytes before writing missing dates. Score reads persisted forecasts independently. The forecast process loads the static inputs locally but its model state only receives embargo-cleared results. All historical confidence fields abstain because the inputs lack an as-of offer line and side. There is no ranking or market-score claim.

The shared finite-law interface at `37f38279` can use `scripts.nfl_wr_finite_prequential` for the finite WR pool. Supply the rational shrunk allocation share and list of three to six prior reconciled team pools in the clocked `nfl_wr_pool_parameters` feature. The callback converts the exact binomial mixture to integer mass weights. Its update is a no-op because pregame sufficient statistics must already come from the audited NFL historical state. This callback has a synthetic exact-mass test, separate from the real native NFL run. A matched shared-run migration awaits native Poisson mixtures and compatible participation semantics. Coverage-only WR entry remains a coverage diagnostic. No authentic line or side is available for any variant.
