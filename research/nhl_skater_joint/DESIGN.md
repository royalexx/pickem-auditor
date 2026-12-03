# Joint NHL SOG and blocks with fixed marginals

Phase 7 research under PA-V25-MASTER-2026-11-09 v1.1. The candidate
intersection uses the existing daily locked SOG and blocks forecasts
and exact game, team, and player equality. Both targets are official
counts conditional on playing with explicit stat. Target-only role,
TOI and roster are never model inputs. Require the observed source
rows to agree on identity, F/D group, TOI and source record when scoring.
Do not change either prior-only candidate admission rule.

Keep the frozen 80/20 SOG law from `41e69f8` and the frozen full
blocks Gamma–Poisson law from `48aace6`. Only their joint dependence
changes. The control is independence. The challenger uses one pooled
signed Farlie–Gumbel–Morgenstern copula with CDF
C(u,v)=uv + theta*u*(1-u)*v*(1-v). It is a bounded rank association
model and can represent negative, zero, or positive dependence.
It does not attribute dependence to actual TOI or predict latent
physical exposure directly. No role-specific dependence variant is
fitted.

Select theta by maximum discrete joint likelihood on matched
2013–14 through 2015–16 outcomes over [-1,1]. Compare the interior
optimum to both endpoints and zero, breaking exact ties toward zero.
Freeze theta before evaluating the exposed, reconstructed 2016–17
through 2025–26 decade. No online dependence updates or other tuning.

Report paired compound-count CRPS for SOG plus blocks, exact joint
log loss, Brier scores for both zero, both SOG ≥3 and blocks ≥2,
and sum ≥5. The two complete marginals remain unchanged. For sum
CRPS evaluate the analytic CDF at integers 0–127. Bound the omitted
squared survival using the marginal upper first moments at 64,
and reject a numerical result above 1e-9 or observed sum above 127.
The number 127 is solely a scoring bound and does not cap the law.
Use 1,000 whole-game and whole-date bootstrap replicates with seed
782. Explicitly count all forecast-side and scored intersections,
unpaired candidates and missing outcomes. No market probability or
tonight's SOG changes.
