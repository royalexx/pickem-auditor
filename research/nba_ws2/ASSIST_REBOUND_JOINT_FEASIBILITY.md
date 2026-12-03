# NBA Phase 7 assist–rebound joint feasibility

**Decision: no-go for an exact-margin-preserving, physically conserved game-pool coupling of the frozen marginal forecasts.** Assists remain pinned at `a26eb794b48396741216dc8b1ee6e07e72c9c7c3` and rebounds at `77bbc4a5562489a57002df4ff372192272b0f44b`.

## What native J already provides

At [#193](https://github.com/royalexx/pickem-auditor/pull/193), head `7ed800d86b6f3f3e97314d2339dd8016f104d744`, the shared event path assigns assists only to a teammate of a made field-goal shooter and assigns rebounds against live misses. Combo RA is computed as assists plus rebounds on that same path. This is an event-level dependence mechanism. Its tied G/O/J laws are separate from the archive-derived count marginals. The frozen event bundle's accounting checks and same-scenario combos do not establish comparable predictive outcomes or compatibility with these replacement marginals.

## Why the proposed common-game coupling fails

Let `T` be the frozen forecast game rebound pool and `s_i` each independently estimated prior rebound share. The univariate law gives each player's expected rebound count `s_i E[T]`. If the shared draw conserves credits, `sum_i R_i <= T` in every scenario. Taking expectations gives the necessary condition `sum_i s_i <= 1` for games with a positive expected pool. Dependence cannot repair this mean deficit. Independently smoothed prior shares are not a simplex. This can occur even for a fixed roster with identical history windows, because the separate half-count numerator smoothing is applied once per player.

The read-only forecast-parameter replay found **584 of 1,231** development games over the cap among the matched player rows alone. Component pool intensities agreed within every game. Across 24,710 played matches and 164 dates, the largest summed share was **1.37562335** at archived game `401705594` on March 22, 2025 (26 matched rows, fixed expected pool 88.3, summed player expectation about 121.47). The archive retains 1,521 insufficient-history and 44 non-franchise target rows outside this comparison. A missing player cannot repair an overcommitment. The history replay orders observations by date, with reconstructed rather than contemporaneous availability.

```bash
python - <<'PY'
from collections import defaultdict
from pathlib import Path
from research.nba_ws2.prior_assist_pool import load, replay
from research.nba_ws2.prior_rebound_pool import PINS

pairs, excluded = replay(load(Path("/tmp/nba-rebound-pool-20261203"), PINS), stat="rebounds")
games = defaultdict(list)
for day, game, _, _, share, rates in pairs:
    games[day, game].append((share, tuple(sorted(rates))))
assert all(len({rates for _, rates in rows}) == 1 for rows in games.values())
over = [(sum(share for share, _ in rows), key, len(rows), sum(rows[0][1]) / len(rows[0][1]))
        for key, rows in games.items() if sum(share for share, _ in rows) > 1 + 1e-12]
print(len(pairs), len(games), len({day for day, _ in games}), excluded, len(over), max(over))
PY
```

A single-player rank copula could couple the two count laws and preserve their marginal probabilities. It would not establish same-draw team credit conservation, allocation eligibility or assignment of made field goals and live misses. No Energy, Variogram or combo CRPS comparison was run on that basis. Normalizing the shares or enlarging the pool changes the proposed law and falls outside this frozen comparison.

## Smallest next experiment

On one independently fixed pregame roster, compare the native J whole-game pool and player marginals with a predeclared normalized allocation law that explicitly includes uncredited and absent-player residuals. Report the exact change in each marginal and prove per-draw credit constraints before evaluating RA. Use a conservation-compatible independence reference at the same level of analysis and preserve the distinction between a native whole-game forecast and a one-player marginal diagnostic. This requires a separate decision permitting marginal changes and a matched joint outcome cohort. Keep the existing assist/rebound marginals as stand-alone development benchmarks.
