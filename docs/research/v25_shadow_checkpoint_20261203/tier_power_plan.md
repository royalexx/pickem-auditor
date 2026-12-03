# P1.5-06 fixed-horizon planning sensitivity

The [V2.5 plan](../../Pickem_Auditor_V2_5_Master_Implementation_Plan_v1_1_2026-11-10.md) calls for exact fixed-sample power, multiplicity planning, cluster sensitivity and prospective accrual. This opt-in exercise implements the offline portion. The existing [Phase 1.5 diagnostics](../../../scripts/phase15_diagnostics.py) retain the same default report and floating-point solver. The opt-in planner uses an integer recurrence for exact decimal-boundary comparisons. The nearby C10 work at `e16ad46ba0928255e6da54fc6dc98ecc0f5e02e7` and `cc94acdb6fc4f0fc37c768ca41c7d13058c6c138` stress serial dependence for the separately registered NHL SOG evaluation. The current NFL QB evidence owner retains the primary archive research. [Code commit](https://github.com/royalexx/pickem-auditor/commit/db79183a6ccc7b28088f2af92b5bc9afbfea957c)

Provide one JSON file and run `python -m scripts.phase15_tier_power_plan assumptions.json`. The CLI reads the file, prints JSON and includes the exact input SHA-256. This synthetic control illustrates the required fields. Its values have no sport, Tier or policy interpretation.

```json
{
  "family_alpha": 0.20,
  "target_power": 0.60,
  "maximum_independent_n": 10,
  "claims": [
    {"id": "fixture-A", "null_rate": 0.20, "alternative_rate": 0.75},
    {"id": "fixture-B", "null_rate": 0.20, "alternative_rate": 0.75}
  ],
  "accrual": {
    "eligible_legs_per_week": 10,
    "selected_fraction_of_eligible": 0.25,
    "gradeable_fraction_of_selected": 0.50
  },
  "gradeable_game_sizes_by_date": [[1, 3], [2]],
  "within_game_icc": [0, 0.30]
}
```

Each claim gets the same share of family alpha, with one prespecified terminal analysis per claim. Bonferroni controls the family error bound for valid individual tests even when claims overlap. The exact solver treats observations **within** each test as independent and identically distributed Bernoulli trials. The target power is marginal per claim. Sequential or repeated looks require their own prespecified procedure and fall outside this CLI.

Each nested list describes one hypothetical date and each entry is the number of gradeable legs within one game. Under common within-game correlation `rho` and independence across games, the variance design effect for the leg-weighted mean is `1 + rho * (sum(m_i²)/sum(m_i) - 1)`. Dates are counted in the supplied profile. This formula does not account for dependence between games on the same date, repeated teams or players across dates, or changing selection and grading. Multiplying the exact independent sample size by the design effect is a planning approximation. It can expose that a horizon is implausible under given yields without validating power for correlated data.

Accrual uses the named inputs in order, eligible legs → selected legs → gradeable legs. The scenario assumes each claim has that accrual and cluster profile, without summing across claims that may overlap. With the fixture profile, the size-weighted mean is 7/3 and the design effect at ICC 0.30 is 1.4. The exact independent minimum is four. The scenario implies approximately six gradeable, 12 selected and 48 eligible legs, or five weeks at 1.25 gradeable legs per week. All projections assume constant yields and are not probability bounds for calendar completion. Zero yields and an unreached exact search leave the corresponding projections unknown. Game and date counts describe the input profile. Historical measured fields remain null.

Before a Tier or release decision, preregister the family of claims, horizon and look rule, distinct original offered-contract denominator, inclusion/abstention and settlement treatment, and a dependence-aware analysis with calibration and selection evidence on untouched prospective outcomes. Estimate yield and dependence only on eligible source-backed cohorts. Preserve pending and voided outcomes in the denominator. The next independently ready design task is to agree on those measurement fields with the relevant sport owner. Dec 1 and Dec 2 archive reads remain paused.

```sh
python -m pytest -q tests/test_phase15_tier_power_plan.py tests/test_phase15_diagnostics.py
python -m pytest -q tests/test_phase15*.py tests/test_v25*.py
```

The targeted command passed 26 tests. The seven new tests exercise the public offline CLI, exact independent small-tail enumeration with rational arithmetic, the unequal-cluster calculation and rejection of ambiguous inputs.

The wider command passed 364 tests and 96 subtests.


## Exact decimal boundary follow-up

The original planner converted decimal thresholds to binary floats before calling the legacy solver. For two claims, family alpha 0.02, null 0.10, alternative 0.70, target power 0.49 and maximum n=2, that conversion could reject the inclusive boundary. The planner now parses JSON probabilities as decimals and evaluates each binomial tail comparison with integer cross-multiplication. This admits n=2 and k=2 with exact alpha 0.01 and exact power 0.49. Inputs immediately below and above both thresholds retain their distinct decisions even when they round to the same displayed float.

The recurrence visits every n in increasing order. Between consecutive n, the smallest rejection threshold can stay in place or increase by one. Coupling the two binomials by one additional Bernoulli trial gives that bound. Each step updates the tail and the probability mass immediately below the cutoff with integer arithmetic. The original limits of 5,000 trials per claim and eight claims still apply. Probabilities allow up to 64 decimal places after removing trailing zeros. Greater precision is rejected explicitly. There are no ambiguous comparisons inside that domain. Decimal renderings of achieved probabilities are rounded for display. The report also gives exact fractions for the specified per-claim alpha and target power.

The regression tests exercise the public CLI at equality and on both sides, reproduce the five standard Phase 1.5 sample sizes and cover a full 5,000-trial search with a 64-place probability. This correction changes the arithmetic of the planning scenarios. The prospective source, dependence, calibration and release requirements still apply.

The focused suites passed 37 tests. The wider Phase 1.5 and V2.5 suites passed 375 tests and 96 subtests. A separate seeded check matched direct rational enumeration on 120 small designs. A stress run on this workspace with eight distinct 64-place designs and all 5,000 trials per claim took 65.452 seconds while the wider tests were also running. That observation describes the run and supplies no wall-clock guarantee.
