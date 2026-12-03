# NFL deadline shadow source acceptance

PA-V25-MASTER-2026-11-09 / v1.1, Phase 0R, tickets P0R-02, P0R-05 and the offline portion of P0R-08. The [December 1 input decision](architecture_decisions/ADR-20261201-v25-freeze-pipeline.md) governs this shadow. Its inputs are the official schedule and a prepared artifact from earlier official FINAL boxes. Participation is unknown. Market, roster, injury, depth-chart and signed-history receipts are outside this shadow's input contract.

## Exact revisions

GitHub `main` was `237331c113049326e2d8945f8ea2c17bc5f36486` when inspected on December 3. The reviewed PRs were open drafts.

| PR | Head | Relevance |
| --- | --- | --- |
| [#211](https://github.com/royalexx/pickem-auditor/pull/211) | `97814cf2590b9dd0ab0433290b4327ab8d21b921` | Older game-active roster audit. Its evidence requirements apply to its own cohort. |
| [#212](https://github.com/royalexx/pickem-auditor/pull/212) | `fed8f3ae9a0b77040c9d2c03ebca71ea74ed301c` | Older projected-starter research runners. |
| [#213](https://github.com/royalexx/pickem-auditor/pull/213) | `95a724640b5e8a3be8fe172c7593948576d7c68a` | Atomic NFL event settlement in the earlier forward scorer. |
| [#215](https://github.com/royalexx/pickem-auditor/pull/215) | `e3d4050f1b7a95a4361ff2b00ab9017bb1ce5236` | Earlier forward collector binds each snapshot to fresh archived scoreboard bytes. Its positive fixture changes unrelated provider metadata. |
| [#216](https://github.com/royalexx/pickem-auditor/pull/216) | `bae2acef3f168f662456af70a71495cca49f90f3` | December 1 deadline shadow and approved input decision. |
| [#217](https://github.com/royalexx/pickem-auditor/pull/217) | `4df20e5097b6671221f9030d4629478e5bbbc99d` | Hosted deadline receipts. This audit branches from this head because it reads that format. The hosted coordinator's embedded archive declares the same revision. |

## Read-only acceptance

Copy the original evidence from the authorized hosted archive at `/work/reports/v25_deadline_hosted_v1`. Preserve filenames and bytes. Use the Toronto plan date and official ESPN event ID from the original plan.

```bash
python -m scripts.nfl_deadline_source_readiness /path/to/evidence YYYY-MM-DD ESPN_EVENT_ID
```

1. Supply `days/<date>.json` and its planned `sources/<ref>.json`. Verify the raw scoreboard SHA-256 and the receipt's content address. Match exactly one pregame event ID, kickoff, and home and away teams on the Toronto date. Record each side's ESPN team ID from the raw competitors and recompute the event plan from the scoreboard.
2. Supply `claims/<key>.json`, `stages/<key>/<event>.json`, `stages/<key>/<event>.ready.json`, and the recheck's `sources/<ref>.json`. The claim and stage identify the same plan. The ready receipt identifies the exact staged packet. Reparse the recheck and corroborate the same pregame event, including the official team ID for each side. Provider metadata and unrelated NFL games may change the raw hash.
3. Schedule evidence passes when the same event is corroborated and the clocks satisfy `planned ≤ T−60 ≤ claim ≤ recheck observation ≤ stage ≤ ready < T−47`. The command prints both source hashes, the plan and stage hashes, and the worker's status. It exits 1 with the first failed check when the original chain is incomplete or inconsistent. Keep blocked events in the plan denominator.
4. To establish live NFL seal eligibility, also retain the original model artifact and linked prior FINAL receipts, the exact hosted run IDs and revision, and `seals/<key>.json` and `seals/<key>.check.json`. Confirm at least four explicit played observations for each forecast's latest supported team, the model prepared by T−60 and at most two days old, independent finalization at or after T−45, and matching seal readback strictly before T−30. Reconcile each planned event and each row as forecast, explicit abstention, or failure. Record a separate official FINAL result and grade once available through the cross-sport audit. A schedule check with `NO_QUALIFIED_CANDIDATES` corroborates source identity and still supplies zero forecasts.

The checker trusts the provenance of the archive supplied by its operator. Its SHA checks establish byte and reference consistency within that archive. Preserve independent run and storage evidence for live validation. All requests in the offline replay are intercepted locally. To roll back, stop using the standalone checker and retain the original evidence.

## Evidence checkpoint

**Fixture-tested.** Nine NFL tests exercise a valid UTC-midnight rollover, changed raw metadata and unrelated games, reordered competitors, a moved kickoff, missing or substituted event ID, duplicated event ID, postponement, absent source bytes, mutated bytes with a refreshed outer hash, and two invalid receipt clocks. Independent QA also found that changing BUF's home team ID from `2` to `999` in a freshly archived recheck passed the original checker at `ce74a772c77094f4969eb799f4261ca11ef2d16e`. The added regression reproduces that failure on the original checker and rejects the mismatch after the fix. The pinned hosted worker still stages the changed team ID and the two clock mutations. These findings are source gate diagnostics for the coordinator owner.

```bash
python -m unittest discover -s tests -p test_nfl_deadline_source_readiness.py -v
python -m pytest -q tests/test_nfl_deadline_source_readiness.py tests/test_v25_freeze_pipeline.py tests/test_v25_deadline_hosted.py
python -m pytest -q tests/test_nfl_deadline_source_readiness.py tests/test_v25_*.py
```

The focused run passed 9 tests. The wider V2.5 run passed 220 tests and 90 subtests.

Positive fixture cohort is one planned synthetic NFL event and zero candidate rows. One unrelated game appears only in the recheck, and the selected game's competitors are reordered. Raw planning SHA-256 is `b304b58f9ce856cc399fcd0faa9081748afe35c2791d54e3d633a3e1f2821c3d`. Raw recheck SHA-256 is `a062964990906ca0f52212678bfc61822fb56e75773a8f8d96f182922f73a4bc`. The canonical check document SHA-256 is `2fd99d1707fdf99ed0a97fbce0e5d0a98d4ac781a46cf1514874c4a7f0da3ed3`.

**Live NFL eligibility blocked by evidence.** Read-only Deepnote inspection on December 3 found zero NFL events and zero NFL plans in both completed December 1 and 2 daily bundles. Their independently recomputed canonical body SHA-256 values were `5d2e654eb9c8504b4a43cdfd753e1985fabeb4b70cb0fe2d034ce98877ad6b93` and `e1a368f90c9e04022c2786cbce3b2c8cc9d48497d624faa6c803006d35db57d5`, respectively. The December 3 daily bundle was unavailable at inspection. The next ready step is read-only replay of the existing coordinator's first accessible genuine NFL plan, in-window recheck, staged result, and on-time seal receipts, followed by the separate official FINAL join.

## NFL model-family gate

The NFL source-readiness workstream owns the P0R-02/P0R-05 source check and its P0R-08 replay. The shared seal-to-grade workstream owns the prospective seal and settlement verification. The December 1 played-conditional baseline is part of Phase 1 and makes no Phase 2 investment decision.

The [Phase 1.5 findings](PHASE_1_5_FINDINGS_2026-11-10.md) prioritize a bounded starting-QB and role-allocation challenger related to P2-02. The original Deepnote report `pickem_runs/phase15_20261110/qb_volume_allocation_receipt.json` was readable on December 3. It reports 547 graded and 321 ungraded QB rows across 270 games and 18 weeks. Reported two-factor retrospective Shapley squared-error reductions were 107.96 for QB share and 45.03 for team pass volume. This is a date-frozen synthetic-line cohort with possible model-design exposure. Its QB share is calculated from predicted means, and the receipt covers neither receiver-role, RB-workload nor defensive-snap attribution.

Before selecting an NFL model family, independently replay the exact QB frozen/revealed and oracle source bytes against the receipt manifest (P1.5-01/08). Verify genuinely frozen pregame components and their settled identities for the mechanism being funded, including the data-availability ledger and explicit unmeasured categories (P1.5-03/04/07). Reconcile matched proper-score and side-bias diagnostics, game/week-clustered effects, selection coverage, and dependence-aware power assumptions (P1.5-02/05/06). Record the signed P1.5-09 invest/defer/retain decision, with an approved experiment card, a Phase 1 chronological evaluator, and a simple matched baseline. For the QB hypothesis, the card should specify start/participation and finite attempt allocation versus a simple single-QB baseline. Receiver-share logistic-normal work (P2-03) additionally needs credible evidence of material receiver allocation error. Outcome-likelihood work in Phase 3 needs versioned opportunity forecasts or a validated simple alternative. This review establishes a concrete QB lead and leaves those investment decisions open.
