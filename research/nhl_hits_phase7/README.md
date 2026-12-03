# Phase 7 NHL hits · historical ice-time mixture

Predeclared under PA-V25-MASTER-2026-11-09 v1.1. This bounded comparison
uses the 2025–26 regular-season file
`data/bayesian_warehouse/populations/nhl/hits/2025.jsonl.gz` at
`97a8bb566826afe5a3e5a7b8c632043d8a1dca24`. The fixed scoring window is
Jan. 6 to Apr. 16, 2026. Earlier games initialize history. The window is
a later-season retrospective with played-conditional selection.

The archived NHL Gamecenter normalizer records explicit skater box-score
`hits` with positive TOI. Target is this full-game official count. A
missing row remains unmatched and its absence alone cannot identify a DNP.
The archive supplies home/away and teams, without historical venue IDs or
hit opportunities. Do not estimate a reporting effect or substitute home
team as venue. Team and opponent identify the fixture only.

Build candidates from the prior player list on either fixture team, with
a latest appearance no more than 21 days earlier. Require five of the last
eight previous appearances in that latest team and F/D group. Both laws
use these exact same recent appearances and the same preceding-date F/D
pool. Update history only after the whole date has scored. Target player
identity and count are used only to match and score, with no target
dressed roster, role or TOI in prediction.

Control implements the five position-average pseudo-game Gamma–Poisson
formula from `scripts/nhl_context_evaluate.py` on these matchable inputs.
Run it on the full count support. The challenger preserves the Gamma
shape and converts the rate denominator to prior minutes, with five
pseudo-games at the F/D pool's mean TOI. It averages negative binomial
laws at each retained personal prior TOI with equal weights. No fits or
tuning. This contrast evaluates the combined use of TOI normalization
and TOI uncertainty. It is separate from the historical NUTS and context
model threshold comparisons and does not evaluate the NUTS posterior.

Score paired CRPS, count log loss, mean zero and 3+ probabilities versus
observed frequencies, and unmatched/insufficient denominators. Quantify
CRPS and log loss differences separately by whole-game and whole-date
95% percentile bootstrap with 1,000 replicates and seed 782. The
row-weighted clustered intervals are descriptive and ignore serial
dependence between dates.

```sh
python -m research.nhl_hits_phase7.replay "$HITS_GZIP"
```
