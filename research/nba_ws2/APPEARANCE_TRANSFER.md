# NBA newcomer appearance transfer

This shrinkage rule addresses only existing frozen appearance candidates with no settled positive minutes for their current club. Candidate identities, baseline probabilities and original challenger probabilities come from the exact frozen 75a6e45 forecast stream. The shared appearance-and-assist research shadow at a4ab7665 remains unchanged.

## Fixed design before scoring

Choose the club of the player's last earlier positive-minute observation, provided it was a different club and at most 365 calendar days earlier. Use at most ten of that club's explicit appearance outcomes for the same ESPN player ID observed in the last 365 days. If the old club cohort has played count `s` over `n` explicit results, define its smoothed rate as `(s + 2*p0)/(n+2)`, where `p0` is the frozen current-club recent-availability baseline. The challenger is the convex combination of `p0` and the old-club smoothed rate. Use transfer weight grid `0, .25, .5, .75`. Choose lowest mean Brier on common labeled eligible rows from the 2013–14 through 2015–16 initialization seasons. Differences at most 1e-10 tie, selecting the smaller weight. Keep the chosen weight fixed in the 2016–17 through 2025–26 evaluation and publish it before that scoring stage.

Established candidates already have positive minutes for the same current club. Newcomers with recent former-club evidence can receive a transfer forecast; newcomers with stale former-club play and those with no observed positive minutes anywhere get explicit transfer abstentions. Never generate a player from the target box. A missing target row is unresolved. DNP and played use the original explicit labels. Histories are evaluated against the original pinned static box and calendar inputs, with all updates delayed to the second subsequent Toronto midnight. Use the last observed calendar date only. No target starter or position is used. No points, assists or other count law is transferred because this design provides no current-club count role evidence.

Report the prior-only cohort denominators, no-prior/stale abstentions and unresolved rows. Compare matched Brier and log loss for the transfer choice against both frozen appearance controls; use the established cohort as a separately reported reference, with no adjustment. Paired intervals use the same descriptive 1,000 date-block bootstrap (seed 20261203). This is a retrospective development evaluation on reconstructed clocks with prior candidate exposure, with no conclusion about roster-wide applicability or as-of contract confidence.

## Results

The initialization-only comparison used 271 labeled recent-former-club forecasts. Brier at weights 0, 0.25, 0.5 and 0.75 was 0.27835, 0.26026, 0.26286 and 0.28614. GitHub verified the locked 0.25 selection commit `daaae25224e8d2581db9896a034f7c90b215eb2d` before the decade evaluation. [Selection and early ledger](APPEARANCE_TRANSFER_SELECTION.json)

| Frozen test candidate cohort | Named | Explicitly labeled | Unresolved | Appearance transfer |
| --- | ---: | ---: | ---: | --- |
| Established with positive current-club minutes | 327,280 | 291,589 | 35,691 | Outside scope |
| Newcomer with recent former-club play | 1,661 | 1,169 | 492 | Issued |
| Newcomer with stale former-club play | 332 | 204 | 128 | Abstained |
| Newcomer with no observed positive minutes | 1,753 | 970 | 783 | Abstained |

The transfer covered 44.34% of the 3,746 frozen newcomer candidates. No candidates were added. Another 13,829 explicit box labels and 241 unresolved box rows fell outside the frozen forecast proxy. Missing same-team rows, including any changed-team match, remain unresolved. First career appearance, a debut for a known player on a new team, and prior history outside this archive are distinct situations the proxy cannot always distinguish.

On the 1,169 matched recent-former-club appearances across 587 dates, transfer reduced Brier from 0.26200 to 0.24462 versus the frozen baseline, a paired change of −0.01738 with a descriptive date interval of [−0.02319, −0.01174]. Log loss went from 0.72553 to 0.68388. Compared with the original learned appearance challenger, Brier went from 0.27697 to 0.24462 and log loss from 0.77015 to 0.68388. Mean transfer probability was 34.75% against 42.09% observed, so underprediction remains. The original learned challenger retained its established-cohort Brier advantage (0.09926 → 0.09786). The frozen newcomer controls remained weak for the no-prior group (0.25739 → 0.27127); this rule abstains there. These are within-cohort comparisons of identical candidates and outcomes.

```bash
python -m research.nba_ws2.appearance_transfer freeze STATIC_ROOT research/nba_ws2/APPEARANCE_STATIC_MANIFEST.json PRIVATE_FEATURES.gz --appearance FROZEN_APPEARANCE.gz --appearance-report research/nba_ws2/APPEARANCE_REPLAY_RESULTS.json > PRIVATE_FEATURE_REPORT.json
python -m research.nba_ws2.appearance_transfer select STATIC_ROOT research/nba_ws2/APPEARANCE_STATIC_MANIFEST.json PRIVATE_FEATURES.gz --frame-report PRIVATE_FEATURE_REPORT.json
python -m research.nba_ws2.appearance_transfer evaluate STATIC_ROOT research/nba_ws2/APPEARANCE_STATIC_MANIFEST.json PRIVATE_FEATURES.gz --frame-report PRIVATE_FEATURE_REPORT.json --selection research/nba_ws2/APPEARANCE_TRANSFER_SELECTION.json --selected-output PRIVATE_TRANSFER.gz
```

Forty-nine focused tests passed. The selected forecast's SHA-256 was independently read back. Raw sources and private forecast files remain outside Git. [Exact metrics, denominators and hashes](APPEARANCE_TRANSFER_RESULTS.json)
