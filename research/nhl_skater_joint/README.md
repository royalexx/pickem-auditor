# NHL skater SOG and blocks dependence

| Component | Rule |
| --- | --- |
| Opportunity | The same played-conditional candidate identity must pass both frozen marginal contracts. Shared deployment is represented only by a bounded outcome-rank association. Neither actual nor separately projected TOI enters the coupling. |
| Marginals | Initial-only 80/20 SOG law and frozen full blocks Gamma–Poisson. Joint and independent forecasts use exactly those complete count laws. |
| Dependence | One signed Farlie–Gumbel–Morgenstern coefficient, pooled across roles and opponents. This compares residual association after each marginal's own context. |
| Updates | Reuse outcome-free season/date locks from the earlier NHL replay. The mixed SOG weights are already pinned at `41e69f8`. The joint coefficient is fixed after training on 2013–15. |
| Outcomes | Official SOG and blocks for the same played skater, matched to the same game/team/player record. The prior inputs use the two-calendar-date Toronto embargo. |
| Trade-off | Analytic exact marginal preservation and count supports, with restricted dependence strength and no flexibility for asymmetrical tail dependence. |

The joint discrete cell is the product of marginal masses times
`1 + theta*(1-F(x)-F(x-1))*(1-G(y)-G(y-1))`. The finite differences
telescope, so summing out either variable gives its original marginal.
The compound-count CDF through integer 127 uses two convolutions.
For higher indices, a union bound splits the compound tail into
the two marginal tails at half the index. The omitted squared
survival is bounded by four times the sum of each marginal survival
at 64 times its truncated first moment above 64. The scorer rejects
a bound above 1e-9. There is no forecast truncation or tail renormalization.

The 51,944 initialization pairs gave theta **−0.01071935**. The choice
was committed at `c284848` before the decade evaluation. All test years
are reconstructed and had been viewed in earlier marginal work.
There is no authentic offered contract or ranking.

```sh
python -m research.nhl_skater_joint.replay fit "$ASSETS" "$PRIOR_ARCHIVE" "$SELECTION" "$LOCKS"
python -m research.nhl_skater_joint.replay evaluate "$ASSETS" "$PRIOR_ARCHIVE" "$SELECTION" "$LOCKS"
python -m pytest -q tests/test_nhl_skater_joint.py
```

Input locations follow the [early NHL archive](../nhl_early_bulk/README.md).
The output forecasts carry both marginal laws and the frozen
coefficient. Every team-qualified candidate forecast intersection is
written before joining actuals. [Design](DESIGN.md) · [Selection](selection.json)

## Decade result

Across 1,704 reconstructed dates, 524,777 unique candidate identities
produced 306,060 complete joint forecasts. There were 257,129 scored
pairs on 10,147 games and 1,406 dates. Of the remaining candidate
identities, 160,547 had only blocks, 1,931 only SOG and 56,239 neither.
Another 48,931 joint forecasts had missing or nonmatching outcomes.

| Measure | Independence | Dependence minus independence | Date-cluster 95% interval |
| --- | ---: | ---: | ---: |
| Sum CRPS | 0.954233 | +0.00004398 | [+0.00004171, +0.00004635] |
| Joint log loss | 3.052525 | −0.00001369 | [−0.00002756, +0.00000042] |
| Both zero Brier | 0.098876 | −0.00001716 | [−0.00001812, −0.00001611] |
| Both upper Brier | 0.044011 | −0.00000915 | [−0.00000987, −0.00000849] |
| Sum ≥5 Brier | 0.116445 | +0.00000502 | [+0.00000433, +0.00000578] |

The observed both-zero, both-upper and sum ≥5 rates were respectively
11.25%, 4.72% and 14.25%. Independence predicted 11.79%, 5.07% and
14.64%, versus 11.76%, 5.05% and 14.62% with dependence. Despite small
anchor gains, compound CRPS worsened and the joint log-loss interval
by date crossed zero. Keep independence as the research reference.
Do not fit another coefficient to the viewed decade.

All 1,704 daily lock hashes verified. 13 targeted tests passed,
including direct enumerations at both dependence endpoints.
[Scores, calibration and exclusions](test_result.json) · [Lock hashes](lock_manifest.json)
