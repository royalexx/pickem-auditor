# Joint appearance and played-conditional assists

This Phase 7 retrospective combines the frozen 2013–15-initialized appearance forecasts at `75a6e45` and the frozen selected prior-pool assists at `6fe75f0`. It covers 2016–17 through 2025–26 on the previously viewed archive with reconstructed Toronto dates and a two-midnight eligibility embargo. It makes no recommendation about a selection or contract.

## Fixed decomposition before scoring

Compare the recent-role appearance baseline with the learned appearance challenger. Both arms share the same full Poisson-mixture distribution of assists conditional on playing. Preserve the conditional law and each appearance probability as separate fields. For each arm, the complete state space is DNP with mass `1-p`, and played with exactly `k` assists with mass `p*q(k)`. Played zero is one such count category. A missing, conflicting, identityless or ambiguous result is unresolved.

Generate the frame before opening any target outcome file. Verify both prior-only streams against their committed uncompressed hashes and use the union of all locked candidate keys (Toronto date, event, team, player). Join only exact keys. Keep one-component rows and both-component abstentions in the frame. Keep source state hashes from both components. Use no target minutes, lineup or player rows in frame construction. Any calendar disagreement remains an unmatched date/event rather than a remapped prediction.

Score the common full-law candidates against the static ESPN-derived hoopR box labels from the appearance study. DNP uses the existing explicit DNP rule. Played requires explicit participation and an integer assist count, including zero. A played label without an explicit assist count enters appearance diagnostics only. Count absent archived candidate labels as outside the forecast frame separately. Report missing appearance/count components, unresolved outcomes, true DNP, played zero, and other played counts. Preserve the original unknown-role appearance slice over all labeled appearance predictions alongside its joint-coverage denominator.

The joint log score is negative log mass at the recorded categorical outcome. The joint Brier score is the sum of squared errors over DNP and all played-count states, including the full count support. Compute the Poisson-mixture squared-mass sum analytically. Report paired date-block resampling intervals with 1,000 draws and seed 20261203. Conditional CRPS is computed on the identical played-assist distributions for both arms, only where a joint forecast and explicit played count exist. No hyperparameter is selected or changed.

## Results and coverage

The two source clocks agreed on the date of all 11,977 shared events. Two more events appeared only in the appearance forecast. The union held 379,578 named candidates across 11,979 games. It contained 300,230 full laws, 30,796 appearance-only rows, 36,423 count-only rows and 12,129 candidate rows with neither usable component. Three event frames had no joinable player box.

- The joint test scored **271,206** exact candidate outcomes across **1,574** dates. It contained **40,286 DNPs**, **56,854 played zero-assist outcomes** and **174,066 positive played outcomes**. Another 29,024 full-law candidates remained unresolved. There were no missing count labels within the explicitly played full-law cohort.
- The union contained 79,800 unresolved rows, including 78,797 without a same-team player box row. An additional 7,983 explicit box outcomes fell outside the entire union, including 5,629 played and 2,354 DNP. The frame cannot measure eligibility for people outside both recorded universes.
- None of the unknown-role appearance predictions had a usable conditional assist law. The separately retained appearance-only diagnostic reproduces 2,343 labeled rows and worsening Brier from **0.25676 to 0.27083**. Observed play was **40.38%** versus the challenger mean of **22.70%**. The favorable joint numbers therefore give no evidence on that subgroup.

| Paired metric | Baseline | Challenger | Challenger minus baseline and descriptive 95% date interval |
| --- | ---: | ---: | --- |
| Joint Brier | 0.791419 | 0.789924 | −0.001495 [−0.001627, −0.001348] |
| Joint log loss | 1.853176 | 1.849838 | −0.003337 [−0.003563, −0.003098] |
| Conditional assists CRPS | 0.948345 | 0.948345 | 0 on 230,920 explicitly played rows |

The difference comes from the appearance probabilities. The conditional assists distribution is identical between arms. The archive was previously viewed and lacks original pregame roster and settlement clocks. The date intervals describe this reconstruction. Selection confidence stays unrated because there is no authentic pregame offer.

```bash
python -m research.nba_ws2.appearance_assist_joint freeze APPEARANCE.gz ASSIST_LOCK.gz PRIVATE_FRAME.gz research/nba_ws2/APPEARANCE_REPLAY_RESULTS.json research/nba_ws2/EARLY_COUNT_DECADE_RESULTS.json > FRAME_REPORT.json
python -m research.nba_ws2.appearance_assist_joint score PRIVATE_FRAME.gz STATIC_ROOT research/nba_ws2/APPEARANCE_STATIC_MANIFEST.json FRAME_REPORT.json
```

Forty-five focused tests passed. The frame hash was read back before the outcome join. Raw sources and private predictions remain outside Git. [Exact component and frame hashes, denominators and metrics](APPEARANCE_ASSIST_JOINT_RESULTS.json)
