# NHL SOG paired shadow · narrow prospective protocol

**Scope locked before outcome matching.** Separate unpriced research cohort under the owner waiver of repeated admission review. The estimand is full-game official SOG conditional on an explicit played observation. The Phase 5 and C10 cohorts, criteria and historical audit statuses retain their original scope. This study covers SOG only and estimates no participation probability.

Both arms use exactly the published #217 worker's empirical histogram after screening its original dated count history. The comparator preserves the histogram and its zeros. The challenger is the fixed 80/20 empirical and Gamma–Poisson mixture, with the original half-count/half-exposure prior from `ba5bb1a56c8d8b87f71f9fff5183fe796f4abb32`. The weight was selected on the 2013–15 historical seasons at `41e69f8`, and applies only to this narrow pilot. The original C10 model keeps its 90/10 default. The adapter does not refit, expand the candidate universe or replace any historical count.

## Locked eligibility and clocks

- Use every NHL scope in the existing official #217 Toronto-date plan for the chosen date. Keep absent seals, missing worker outputs and explicit upstream abstentions in the attempt ledger. For an available seal, accept the scope and worker rows from that seal only.
- Require at least five and at most eight unique historical played events on the same team, an earlier Toronto date, a source observation after the historical start and available by worker time, and a historical start within 60 days of worker time. The latest played date must be within 21 days of target date. The complete admitted count multiset must reproduce the worker histogram exactly. If any part fails, abstain for the entire row so the comparator keeps the exact baseline semantics. An integral histogram can identify the count multiset, while dated eligibility remains unknown without original per-event history or equivalent dated membership. Histogram-only input therefore abstains.
- The worker time must fit the upstream plan. Issue only after the upstream seal is visible and before its hard freeze, normally from T−30 to T−15. The CLI takes its issuance clock from the system. Before an authorized run the caller must supply the already admitted on-time seal, confirm availability and record its normal check path. The adapter performs eligibility checks and emits an input digest for identification. Upstream admission and persistence checks remain the existing owner's responsibility.

## First-date smoke plan

Before seeing outcomes, pin the code revision, first unused date, all planned NHL game IDs and a separate private output location. The exact missing inputs are the selected future date's original day-plan list and each already admitted #217 NHL seal envelope containing its plan, seal/worker clocks, event, worker row dispositions and the complete dated `history` of each forecast. The normal seal check supplies the upstream on-time availability disposition. Source FINALs, odds, Phase 5 admission artifacts and any other outcome files are outside forecast input. An unreadable scope stays missing and a row lacking dated evidence stays abstained.

```sh
python -m research.nhl_sog_narrow.forecast --day "$LOCKED_TORONTO_DATE" \
  --locked-plan "$LOCKED_PLAN" --locked-plan-sha256 "$PINNED_PLAN_SHA256" "$ORIGINAL_NHL_SEAL"
```

Run once per available planned game within the existing pregame window. Privately retain the output pairs and issuance time before the deadline, with the input digests and an event-level missing/late/abstained ledger for the entire slate. This first date tests issuance and coverage. For an efficacy decision, freeze a separate consecutive 60-date horizon before seeing results and evaluate once at its end. After official settlement, a separate read-only scorer would need exact event/team/player results with explicit played SOG, plus separately observed DNP or unknown dispositions. Use matched CRPS, full and common-finite log loss with explicit infinities, and calibration at zero and 5+. Use the pinned emitter's 2,000 whole-game or seven-date-block resamples at seed 782. Advancement requires favorable paired CRPS intervals under both choices, no common-finite log-loss increase and absolute calibration errors within 3 pp at zero and 2 pp at 5+. Retain the comparator on inconclusive evidence.

Local verification uses synthetic fixtures only.

```sh
python -m pytest -q tests/test_v25_nhl_sog_narrow.py tests/test_v25_deadline_hosted.py
```
