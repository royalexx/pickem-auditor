# Original NBA P5 C-family outcome witness audit

**Research only · PA-V25-MASTER-2026-11-09 v1.1, §§6.1–6.2, P1-03 and NBA Phase 7**

This audit covers the original [P5 owner draft #204](https://github.com/royalexx/pickem-auditor/pull/204) at `25c3a3900f8617f5aa71c5cfcfc98a8132dc1dac`, the [selective integration #206](https://github.com/royalexx/pickem-auditor/pull/206) at `4b5629bedd255b658422785456963a3fb441a52e`, and the local P5 chronology fix `1966b7b2a53594bb6c98317ee16dfd117c921ad0`. The December 1 replacement is a separate path.

## Frozen interface and held-out eligibility

P5's registered complete inputs are `S_ONLY`, `S_PLUS_O` and `S_O_J`. The grouped evaluator checks pregame identity, common event start, verified flags and equal observed count. Its W2/W3 admission cutoff checks every selected receipt clock. The row interface has no authenticated mapping from a native G0/C prediction and result witness to the immutable P0 outcome ID, revision, source bytes or settlement computation. None of the three complete pipelines can be shown through this interface to use the same version of an official outcome. The separate P0 settlement workflow does bind the forecast and outcome IDs/hashes and includes both outcome availability and source collection in its settled clock. Its verified correction selection is a prerequisite for a future bridge. The [P5 handoff](P5_INTEGRATION_P6_HANDOFF_20261121.md) expressly records the bridge as unavailable.

| Inspected archive | Evidence |
| --- | --- |
| [Native C outcome receipt at #193](https://github.com/royalexx/pickem-auditor/blob/7ed800d86b6f3f3e97314d2339dd8016f104d744/docs/nba_architecture/complete_predictive_20261120/independent_c_implementation/native_outcomes.json) | 698 rows across 20 historical games, with 459 played-positive, 68 explicit DNP, 5 unknown and 166 source-listed inactive. Publication clock and correction completeness are unknown. The historical new-model PIT-eligible count is **0**. Receipt byte SHA-256 `d592db5bceb0c48d56e60749c3babdc3be231ebc6de5bd238784f355b10bf817`. |
| [Native issuance and C status at #193](https://github.com/royalexx/pickem-auditor/blob/7ed800d86b6f3f3e97314d2339dd8016f104d744/docs/nba_architecture/coherent_opportunity_20261120/STATUS.json) | The illustrated target retains 140 primitive attempts, 56 supported and 84 abstained, plus 280 market requests, 112 supported and 168 abstained. All 280 outcomes pending, **0 actual scores**. Requires the dated native ID crosswalk and admitted target FINAL. Receipt byte SHA-256 `e2ac21c56dd88f06b93dccd12f0c0154c31c9d3b660f84f2ca7f7d990066d9b6`. |
| NBA original S0 and WS4 | The 16 S0 settlements reported by #208 are a single-pipeline checkpoint. The reproduced 250 original WS4 contracts cover one date and different forecast families. Neither cohort contains the three native complete witnesses for this gate. |

There are **zero eligible held-out complete-pipeline pairs in the inspected packets**. A full live-store inventory was outside this audit. The native C 2023–24 quarantine is a separate experiment boundary and remains closed.

## Negative controls

- **Split revision, same observed count.** On the original P5 branch, `matched_pipeline_rows` returns one complete group when v1 and v2 have the same observed count. Prior clock checks prevent early use of the later receipt but do not prove that the version matches. The reproducer below preserves this unresolved interface gap.
- **Stale versus corrected.** With a synthetic, ordered official vault, `choose_official` returned v1 at its availability and v2 at the correction availability. The original evaluator does not consume that as-of resolution. Native transport tests separately rejected an orphaned/corrupted predecessor and a resealed correction with inconsistent source clock, team or stats.
- **Absent clocks.** Removing `official_available_at` from a P5 row rejected it with `KeyError` before matching. The native vault reader leaves publication and correction clocks unknown and refuses invented fields. The genuine archived-target reader replay returned zero scored rows.
- **Temporal holdout.** Native C tests rejected re-dating a quarantined holdout and excluded a training candidate whose outcome release post-dated the test freeze. The tests used existing frozen/synthetic inputs without fitting.

```bash
PYTHONPATH=tests python - <<'PY'
from research.p5_daily.complete_pipelines import matched_pipeline_rows
from test_p5_nba_complete_pipeline_pairing import receipt, EARLY, LATE

names = ("S_ONLY", "S_PLUS_O", "S_O_J")
rows = [dict(receipt(name, EARLY), outcome_id="official-v1", result_version=1)
        for name in names]
rows[1].update(outcome_id="official-v2", result_version=2, official_available_at=LATE)
assert len(matched_pipeline_rows(rows, names)) == 1  # Reproduces the unbound revision.
PY
```

Seven pinned native tests passed in an isolated export of #193. Five exercised raw ancestors/orphan revisions, resealed corrections, missing clocks, holdout backdating and chronology. Two read the genuine native population and replayed the existing issued forecast in pending mode with new issuance forbidden. No archived scores or outcome records were rewritten.

## Next ready evidence

The P0/P5 and native C owners need to review the bridge on a bounded existing archive. Supply the exact original prediction manifests and freeze identities for each selected pipeline, verified native↔P0 event/team/player/stat/period mapping, and the immutable outcome ID, raw source receipt, revision ancestry and official result/collection clocks at a locked scoring as-of time. Retain the full missing/rejection ledger. Verify the latest eligible correction as of the locked time and compare every pipeline's witness against that same outcome hash. Keep old archived reports tied to their originally selected version. An authentic later complete holdout remains required for performance evidence. A P5 validator for the native join depends on this reviewed witness interface.
