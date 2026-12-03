# NHL Phase 7 goalie scenario conformance

The V2.5 master plan `PA-V25-MASTER-2026-11-09 / v1.1` §4.2.3, §4.4 and Phase 7 prioritize named starter evidence, goalie exposure, shots against and conditional saves. The base for this branch is `237331c113049326e2d8945f8ea2c17bc5f36486`. Status is **implemented and tested on fixtures, research only**.

The existing [NHL context challenger](../../scripts/nhl_context_model.py) already projects goalie workload and uses a negative-binomial law for shots faced with conditional beta-binomial saves. Its forecast exposes a saves marginal and an expected shots-faced value. The [local campaign audit](https://github.com/royalexx/pickem-auditor/blob/13e2bf27110f4fc5c69f2c6f46f59401817e2632/docs/NHL_CONTEXT_CAMPAIGN_AUDIT.md) records synthetic or limited smoke results. The [older saves shadow](../../docs/NHL_SAVES_POSTERIOR_DAILY_SHADOW.md) is a frozen single-season comparator with an exclusive 2026-10-29 training cutoff. The deadline shadow's NHL input covers skater SOG. These sources leave the new joint goalie scenario boundary without an original pregame packet tying starter evidence to a pinned exposure projection and paired outcomes.

The C03 verification rules require independent roster membership and a named NHL starting-goalie claim. `check_frozen_scenarios` reuses the C03 receipt and claim verifier for those distinct facts. Exact packet and source-body digests, event/team/player binding, the source freeze and scenario generation clocks are checked. Every fixture draw uses positive starter ice time bounded by the simulated game, with a separate on-ice goalie shots-against count that excludes empty-net shots. The support check requires saves plus goals allowed to equal shots against. A short start and an on-ice zero-shot scenario are valid. Unknown starter evidence yields abstention. The result leaves start probability unspecified.

The conformance interface accepts the `v25_nhl_goalie_frozen_fixture_v1` schema for already sampled synthetic count draws. Its success status is `FIXTURE_CONFORMS`. Strict packet and draw fields reject injected outcome fields. Synthetic data carries fixture authority only.

## Frozen predictive scenario bank

`load_goalie_distribution` accepts the separate `v25_nhl_goalie_predictive_scenario_bank_v1` schema for synthetic paired parameters at the `nhl-context-challenger-v1` count-likelihood boundary. It checks the externally pinned SHA-256 and event, team, opponent and goalie identity. It applies the same starter, source and time checks as the conformance interface. Both interfaces abstain on original inputs with `ORIGINAL_SCENARIOS_NOT_ADMITTED`.

Each of up to 4,000 equally weighted components preserves its game length, projected goalie exposure, on-ice shot rate, negative-binomial dispersion and the save probability already drawn from the context model's beta law. The adapter multiplies goalie minutes by shots per minute. For each component it evaluates the joint mass as the negative-binomial probability of shots faced times the conditional binomial probability of saves. It evaluates marginal saves through the context engine's negative-binomial thinning identity and uses SciPy's survival function directly for the upper tail. The original posterior remains outside this adapter. The bank contains future predictive parameters for a synthetic event and supplies neither actual game values nor a start probability.

The fixture bank SHA-256 is `20d9452a127cd8bd9ce7d6a52dc31951045f3e777a7f2d050828e85b78e1a84d`. Its full and shortened start produce means of 2.000 shots faced and 1.375 saves. At a research probe of 2 saves, the calculation returns Over 0.1974495658, Under 0.6724110636 and Push 0.1301393706. The direct reference sums joint masses from closed-form integer-shape negative-binomial coefficients and binomial counts. A separate test passes the same synthetic paired draws through the existing context engine and compares the saves marginal and the shots-faced mean.

```sh
python -m pytest -q tests/test_nhl_goalie_phase7_conformance.py tests/test_nhl_goalie_phase7_distribution.py \
    tests/test_c03_context_cohorts.py tests/test_nhl_saves_posterior_shadow.py
```

The next dependency is one authorized, immutable pregame packet for exact game/team/goalie IDs, C03 starter and roster receipts, and the existing model's frozen version, cutoff and jointly generated goalie components. The original scenario exporter and its provenance remain to be verified before original-bank admission. A future team-level check also needs empty-net and relief-goalie shot accounting. Rollback consists of leaving the standalone research modules unused.

## Prespecified earlier-date matchup pilot

Use the 47 original normalized official box scores archived at main pin
`237331c113049326e2d8945f8ea2c17bc5f36486`, October 25–31, 2026. This
reconstructs conditions from earlier Toronto dates. It evaluates verified
historical starters and has no original pregame starter or source-availability
claim. Form forecast candidates from prior starts and their latest teams
before matching results. Require at least one prior start and two prior games
per team within this input archive. Use at most ten prior games per team and
ten prior starts per goalie. Team counts are sums of explicit skater-attributed
SOG from the earlier final boxes. They can differ from goalie shots faced.

Both laws use the goalie’s average previous starter TOI, prior starter
shots per minute shrunk toward the earlier pooled goalie rate by 60 minutes,
save conversion shrunk with 9 saves in 10 prior shots, and NB shape 60.
The challenger multiplies the control shot rate by the average of the goalie
team’s allowed-shot ratio and opponent’s shot-for ratio. Each team rate uses
five games of shrinkage toward the earlier league mean. These fixed choices
precede scoring. The same existing NB/binomial joint law enforces saves at
most equal to shots faced. Actual starter labels select the retrospective
scoring population only. Target workload and xG are absent from the predictors.
Hold the shots-faced ≥30 and saves ≥25 calibration thresholds fixed.

### Paired result

The rule was pinned in `b8f88bd` before scoring. Of 94 archived starters,
13 had both forecasts across nine games and three dates. Fifty-eight had no
earlier start for that goalie in this archive. Twenty-three lacked enough
previous team or opponent games. Proper scores are paired on the identical
known-starter outcomes.

| Target | Metric | Starter-history control | Matchup |
|---|---|---:|---:|
| Shots faced | CRPS | 3.096851 | 3.164286 |
| Shots faced | Log loss | 3.109695 | 3.123303 |
| Saves | CRPS | 3.268033 | 3.305012 |
| Saves | Log loss | 3.181776 | 3.196759 |

Observed shots faced averaged 23.538. The control and matchup means were
26.278 and 26.118. The observed 30+ rate was 7.69%, versus predictions of
29.91% and 29.51%. Observed saves averaged 20.769, versus 23.616 and 23.472.
The observed 25+ rate was 15.38%, versus 42.15% and 41.44%. Both models
overpredicted the upper thresholds. The matchup lost on both proper scores
for both targets in this slice. Three dates are too few for a meaningful
date-cluster interval. Keep the starter-history control as the reference.
The broader published 2025 saves warehouse lacks explicit starter and
shots-faced fields, so it cannot expand this exact scored cohort on its own.

```sh
python -m research.nhl_goalie_phase7.matchup_replay
python -m pytest -q tests/test_nhl_goalie_phase7*.py
```
