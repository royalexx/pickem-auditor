# Integrated NHL starter opportunity law

Phase 7 research under PA-V25-MASTER-2026-11-09 v1.1. This adapter
accepts one already-admitted, outcome-free team/game packet and joins
the frozen count arms by goalie, team and game. It never discovers
today's starters, calls a provider, or admits a schedule.

| Component | Specification |
| --- | --- |
| Opportunity | Frozen recent-start shares from `9552f46`, with a named start category per goalie and the explicit `other` category. |
| History | Frozen prior-starter shots and save conversion from `41e69f8`. The recent-shares start distribution is identical for both count contenders. |
| Opponent | The starter-history count reference uses no matchup adjustment. The optional contender is the frozen 50/50 joint mixture from `cb15090`. A single component supplies both shots and saves. |
| Non-start | For a named goalie, one minus their start probability. Relief remains possible and has no count model here. |
| Unavailable | A named start can lack a count arm. An unknown goalie remains in `other`. Neither mass is removed, renormalized away, or assigned zero counts. A missing outcome is a separate state. |

For a named starter with a usable count arm, the joint log loss is
the start-category log loss plus the conditional shots/saves joint
log loss. The joint count term uses negative-binomial shots and
binomial saves given shots. It has zero mass for saves exceeding
shots. A score on that subset cannot represent full-population
joint accuracy if other or unavailable branches lack count laws.
The conditional diagnostics separately compute CRPS, log loss, zero
mass and upper-event probabilities. Both are verified on synthetic
fixtures, including unavailable and unknown cases.

```sh
python -m research.nhl_goalie_integrated.forecast packet.json --model joint_50_50
python -m pytest -q tests/test_nhl_goalie_integrated.py
```

See the test for a complete packet example. The CLI returns component
parameters and start-and-count probabilities, including 30+ shots
and 25+ saves. It emits no outcome, contract confidence or rank.

## Archived compatibility

The archived schedules and candidate horizons are reconstructed, with
no signed pregame schedule or authenticated pregame candidate set.
Explicit final starter labels support descriptive joins. They cannot
certify which team-day forecast population was known at the time.
This branch reports join coverage and withholds historical joint score,
intervals and calibration claims. Earlier standalone conditional and
start-category scores remain at their original pins.

| Scope | Team-games | Reconstructed complete paths | Other starter | Missing conditional arm | Unknown conditional count |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2013–15 | 7,380 | 6,933 | 375 | 72 | 0 |
| 2016–25 | 24,564 | 22,964 | 1,251 | 265 | 84 |

The decade had 1,704 dates and no missing starter label. Its mean
start probability mass was 90.93% on named goalies with count arms,
1.38% on named goalies without them, and 7.68% on `other`. Old
initialization locks did not persist the categorical forecast rows.
They were deterministically re-emitted from the same static fixtures
with the frozen incumbent alone. No weights were fitted or changed.

```sh
python -m research.nhl_goalie_integrated.compatibility "$ASSETS" "$PRIOR_ARCHIVE" "$START_LOCKS" "$COUNT_LOCKS"
```

For the initialization window use the initial forecast directories
and append `--initial`. No live trial or deployed path was touched.
[Decade inventory](test_compatibility.json) · [Initial inventory](initial_compatibility.json)
