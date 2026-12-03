# Artificial count-threshold calibration simulation v1

This experiment measures statistical probability calibration without a historical offer panel. It uses the same cutoff and outcome-availability discipline as the ten-year runner. Its separate outputs carry no official pick confidence, pick rank, book, line or price. Artificial thresholds are never fed to the runner's offer handling.

**Fixed rule.** For each frozen candidate, choose the lower 50th percentile of the frozen incumbent's count distribution, then add one-half. Apply that identical threshold to all arms. Scores are explicit binary events for each side. A push is impossible at this half-integer for an integer outcome. An absent incumbent law or analytically unavailable median leaves the threshold unavailable for every arm. No search over thresholds or optimization against labels occurs.

Each model, stat, side and fixed raw-probability bin uses only earlier frozen prequential outcomes available strictly before the current cutoff. It uses the existing Laplace-smoothed bin estimate and the existing minimum of 20 prior legs across at least five prior dates. Unsupported probabilities remain available for raw scoring while calibration and simulated ranking remain unavailable. DNPs, voids and missing statistics never become count outcomes. Reports include attempted and excluded records, raw and calibrated Brier, fixed five-bin reliability and ECE, and simulated top-k per arm, side and date under the existing conservative rank heuristic. Both sides are reported separately, so the same underlying outcome is not pooled as two independent observations. Top-k is a mathematical sensitivity and supplies no market selection inference.

## Exact inputs and commands

Supply a previously frozen shared-runner directory containing `design.json`, one lock per Toronto date, and the original `score-initial.json` manifest. Supply the exact original `slates.json` and `outcomes.json` arrays described in [the shared contract](README.md). Use a separate private directory for both simulation artifacts. The original locks are read-only to this tool.

```sh
python -m research.prequential.artificial_threshold_sim freeze LOCK_DIRECTORY slates.json private/thresholds.json
python -m research.prequential.artificial_threshold_sim score LOCK_DIRECTORY slates.json private/thresholds.json outcomes.json private/summary.json
```

The freeze command takes no outcome path and writes an immutable threshold and side-probability manifest. The score command requires that manifest to reproduce from frozen forecasts and that both the outcome set and input locks match the original shared-runner score manifest. This is input binding for the mathematical simulation. It does not recertify the underlying historical data.

No authorized real-count study with the compatible dated locks, slate array and outcome-set manifest was available in the local workspace for this turn. The existing November offer inventory and historical aggregate result files do not supply that input bundle. The executable tests therefore use an explicit synthetic fixture and compare results for both sides, delayed releases, the prior-date gate, DNP exclusions and unchanged original locks. A real-count simulation can proceed when a sport owner supplies that completed bundle from the pinned study without exposing the evening pilot.
