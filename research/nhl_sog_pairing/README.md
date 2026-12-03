# NHL SOG offline pairing readiness

**Status — blocked by frozen-input equivalence.** This engineering contract applies P1-01, P1.5-04 and Phase 7 of PA-V25-MASTER-2026-11-09 v1.1. It establishes admission requirements for an offline comparison and carries no campaign registration or cohort selection.

| Frozen model | Candidate and inputs | Forecast target |
| --- | --- | --- |
| Deadline empirical `PA-V25-FINAL-BOX-EMPIRICAL-1`, PRs #216–217 | Earlier official FINAL boxes, up to eight observations from 60 days, at least four for the latest observed team. Parameters are prepared by dispatch opening. Team association comes from prior boxes. | Played with an explicit full-game SOG value. The histogram has finite, potentially noncontiguous support. Participation probability is unavailable. |
| Line-independent `v25_nhl_sog_plugin_poisson_signed_own_history_v1`, #201/#202 integration pin `56b6cb9b33d257b34130f2238d2d610fde137c6f` | P2 source manifest and P0 feature record, current signed schedule and both rosters, verified skater group and signed own SOG/TOI observations. The reducer uses up to 20 previous played observations and median recent TOI. | Full-game SOG conditional on playing. For positive frozen rate λ, every nonnegative integer has positive mass. A verified λ of zero is a point mass at zero. DNP probability is unavailable. |

The empirical forecast binds a schedule, prepared model and earlier final boxes. The Poisson snapshot binds a different P2/P0 feature envelope and source chain. Equal IDs or cutoff strings cannot establish common frozen bytes, equivalent eligibility or participation semantics. The referenced archives supply no common input receipt. Pair eligibility remains unavailable. Stripping TOI, backdating a feature or applying a shared hash after freezing cannot repair the source mismatch. [Deadline decision](https://github.com/royalexx/pickem-auditor/blob/bae2acef3f168f662456af70a71495cca49f90f3/docs/architecture_decisions/ADR-20261201-v25-freeze-pipeline.md) · [P2 source handoff](https://github.com/royalexx/pickem-auditor/pull/201) · [P4 law](https://github.com/royalexx/pickem-auditor/pull/202)

The existing P5 `workflow.load_frozen_p0` verifies immutable Poisson forecast, feature and model references and original source bytes. P5 `scoring.full_pmf` reads the analytical rate stored in a P0 snapshot. Reuse these boundaries if the gate is met. Determine structural support from the analytical law. A positive-rate Poisson mass can underflow in a floating-point PMF, whereas zero bins in the empirical histogram are structural. Keep those cases distinct.

C10 `EXP-V25-NHL-SOG-EXPOSURE-EB-001` pairs its registered Poisson control with Gamma–Poisson on authentic matched quotes. The separate native NB2 experiment has its own fixed plug-in control. This market-free compatibility check is outside both protocols. [C10 registration](../../docs/V25_NHL_SOG_EXPOSURE_EB_001_EXPERIMENT.md)

The Dec. 2 checkpoint reports 12 zero-mass rows among 56 descriptive score replays across two games, with six below support, six interior holes and zero above support. Six additional rows had no explicit played statistic. Strict reconciliation credited zero full-lineage scores on the accessible copy. These counts describe that archive and supply neither training inputs nor a comparison denominator. [P1.5-04 evidence](https://github.com/royalexx/pickem-auditor/commit/f98249a2ecfbbb4470a79d9daf38bb8a1da085c8)

## Admission for a separately approved offline comparison

1. Pin the same official NHL event revision and start, player and team/opponent IDs, canonical SOG stat and full-game period. Both sides must use the same versioned target policy for explicitly observed played zeros, DNP, unresolved participation and missing statistics.
2. Require one immutable **common pregame input receipt** independently linked by both original outputs. Verify the exact bytes, source hashes and possession times under a shared freeze. It must account for roster and TOI availability and candidate eligibility. Model-specific deterministic transformations may differ. Verify the declared information set and how each engine selected from it.
3. Validate each snapshot and its analytical distribution at its original clocks. Preserve model version and receipt hash. Admit the pair before accessing the official result, then use only official played games with an explicit SOG value as the scored subset. Retain unresolved results in the admitted-pair denominator.
4. Preserve the full pre-outcome candidate denominator and each model's disposition. **Unavailable** covers absent forecasts or evidence, engine abstention and unproven compatibility. **Rejected** covers evidence that contradicts identity, clocks, source integrity, target or declared input equivalence. Preserve overlapping reasons while counting each candidate once per disposition.

The open dependency is a source-owner-approved common input format with independently linked output receipts and a documented equivalent target and eligibility rule. Until then the unchanged Poisson model can be checked offline by itself.

## Reproducible offline checks

At the Poisson producer pin, run the synthetic P2/P4/P5 ingestion, analytical count distribution and original-source fail-closed tests.

```sh
python -m pytest -q tests/test_nhl_sog_p4_slate.py \
    tests/test_nhl_sog_p4_forecasts.py tests/test_p2_nhl_source_pipeline.py
```

The producer-pin suite passed 68 tests and 27 subtests. A separate public `full_pmf` check agreed with `exp(-2) * 2**k / factorial(k)` at 0, 1, 2, 3, 25 and 80, and returned a point mass at zero when λ was zero. These parameters and probe counts were synthetic.

At the Dec. 2 evidence pin, the existing synthetic two-point reference and reconciliation tests check the empirical model's support and rejection of unverified grades.

```sh
python -m pytest -q tests/test_v25_hosted_support_gap.py \
    tests/test_v25_shadow_reconcile.py tests/test_v25_freeze_pipeline.py
```

The evidence-pin suite passed 47 tests and eight subtests. Both commands use fixture data and require no archive reopening.
