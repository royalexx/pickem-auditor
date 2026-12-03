# NHL early-only grids

Frozen under PA-V25-MASTER-2026-11-09 v1.1 before calculating these grids.
Reuse the exact candidates and native count laws from 41e69f8 with a
Toronto two-date availability embargo and season reset. For goalie
initialization first run the same frozen joint model on 2013–15 boxes,
from earlier released starts and team SOG. Never select on 2016–25.

Use convex predictive-law weights [0, 0.5, 1] on the second component.
The 0 and 1 endpoints are the exact frozen laws. A mixture allows
partial influence without averaging parameters or removing count support.

| Stat | First endpoint (weight 0) | Second endpoint (weight 1) | Selection criterion |
| --- | --- | --- | --- |
| Blocks | Opponent-neutral Gamma–Poisson | Frozen full Gamma–Poisson | Mean count CRPS |
| Hits | Frozen position-count law | Prior-TOI law, marked prior no-go | Mean count CRPS |
| Goalie | Frozen starter history | Frozen starter-history matchup | Mean joint count log loss |

Exact ties choose the smaller weight. Require at least 500 identical
valid matched outcomes per initialization season per family. Keep all
endpoints and candidate statuses. The 0.5 goalie weight is applied to
the joint law using a single shared component for shots and saves.
The two endpoints already use the same conditional save conversion,
so joint NLL is mixture shots NLL plus common conditional binomial NLL.
The untouched blocks empirical and same-mean Poisson controls remain
in the linked 41e69f8 frozen decade report.

Freeze selected weights and input manifest hashes before scoring the
later decade. Report full count CRPS/log loss and predicted/observed
P(0) and P(3+) for skaters, P(30+) shots and P(25+) saves for goalies,
as well as joint goalie log loss. Use the same paired candidates,
one-game and one-date bootstrap blocks with 1,000 replicates and seed
782, and explicit exclusions. Forecast rows have no authentic offer or
rank. The eight previously viewed test seasons remain marked exposed
and reconstructed. Some older archived cohorts also informed prior
variant design. This is a fixed-rule research comparison with no
release or change to tonight's SOG pilot.
