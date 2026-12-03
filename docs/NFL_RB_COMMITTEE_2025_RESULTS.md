# NFL RB committee carries comparison

**No-go. Retain the recent-player Poisson control for this comparison.** The [locked protocol](NFL_RB_COMMITTEE_2025_PROTOCOL.md) at `622f2ced27a7d10293c374a5eedce99a9a85696a` specified one chronological 2025 development comparison. Both models used the same prior-only candidate set and were scored on the same observed-played rows. The challenger used a shared team RB carry pool and an explicit residual bucket in both committee states.

| On 1,076 observed-played pairs | Recent-player Poisson | Committee mixture |
| --- | ---: | ---: |
| Count CRPS | 2.6676 | 2.7239 |
| Exact-count log loss | 3.3071 | Infinite (5 zero-mass outcomes) |
| Mean error, forecast minus actual (carries) | −0.2787 | −0.8874 |
| Predicted zero rate | 8.46% | 13.73% |
| Zero Brier | 0.05858 | 0.06681 |
| Central 80% interval coverage | 67.01% | 69.70% |
| Mean central interval width (carries) | 6.85 | 7.46 |
| Observations above forecast p90 | 18.68% | 21.19% |

Observed zeros were 111 of 1,076 (10.32%). The committee model predicts no positive counts for candidates with zero recorded carries throughout the allocation window. Five such candidates gained 2 to 13 carries in their forecast games; these cases remained in the cohort. Their exact identities and full aggregate results appear in the [machine-readable output](../validation/nfl_rb_committee_2025.json). The week-cluster 95% interval for challenger-minus-control CRPS was [−0.0066, +0.1194] over 15 weeks; the game-cluster interval was [−0.0019, +0.1112]. Challenger p90 exceedance worsened by 2.51 percentage points (week-cluster interval +0.93 to +4.04 pp). Wider central intervals modestly improved coverage, while bias, zero calibration, upper-tail behavior and the count scores favored the control.

The 272 games gave 544 team-games, all with reconciled carry totals. Ninety-six team-games lacked three earlier valid team games. In the remaining 448, the two arms issued the same 1,384 candidate forecasts. Of these, 1,076 had qualifying carry outcomes, 57 had explicit zero offensive snaps, 35 had positive offensive snaps but no carry observation, and 216 lacked both a matching count and snap observation. The study cannot identify DNPs from missing rows or from zero offensive snaps alone. Another 380 observed-played RB rows fell outside the pregame universe. Seven RB snap rows lacked an unambiguous ID link. The weekly ledger retains these exclusions.

Source inputs are existing static [nflverse releases](https://github.com/nflverse/nflverse-data/releases). Exact byte hashes and weekly denominators appear in the output. The 2025 development result is retrospective with an assumed publication lag. 2026 remained untouched. A distinct future role study would need credible pregame evidence of a change in ball-carrying opportunity for backs with only prior zero-carry appearances or no prior history. The related [receiver role-entry experiment](NFL_WR_TE_ROLE_ENTRY_2025_RESULTS.md) remains a no-go.

```bash
python -m scripts.nfl_rb_committee_2025 /path/to/five-csvs
python -m pytest -q tests/test_nfl_rb_committee_2025.py tests/test_nfl_qb_retrospective_2025.py tests/test_nfl_qb_zero_hurdle_2025.py tests/test_nfl_qb_opponent_volume_2025.py tests/test_nfl_wr_te_target_pool_2025.py tests/test_nfl_wr_te_role_entry_2025.py
```

Seventeen tests passed. The offline CLI reproduced the output byte for byte, SHA-256 `93ce4b9b2aaaec0ddba8c4e483bed9226f91ddc9886e0410d8f671008f550dc4`.
