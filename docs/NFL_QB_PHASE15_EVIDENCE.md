# NFL QB attempt-allocation evidence checkpoint

**December 3, 2026 • PA-V25-MASTER-2026-11-09 v1.1 • P1.5-01/02/03/04/08/09.** This checkpoint covers the original 2024 passing-attempts diagnostic, its historical timing and the P1-02/P1-03 comparison dependency. Its code is based on GitHub `main` at `237331c113049326e2d8945f8ea2c17bc5f36486`. The source forecast producer was `e957dc52052a5dcb483ddad0bfe85a7f9e9c5eb6`, as recorded in its archived execution.

## What the archived evidence establishes

| Evidence | Verified finding |
| --- | --- |
| QB diagnostic receipt in Deepnote project `9cc31536-93be-44db-bdeb-06fba3f61410` | Recomputed byte SHA-256 `19492f00d2d428e31a0d8a2db321337ded8a1be96d06f5e5acc9befc73b0ebb5` for `pickem_runs/phase15_20261110/qb_volume_allocation_receipt.json`. Independently reconciled 868 frozen QB contracts across 527 team-games from the multiplicity counts: 230 × 1 + 255 × 2 + 40 × 3 + 2 × 4 = 868. This equals 547 graded + 321 ungraded. Both Shapley gains sum exactly to the reported base minus oracle mean squared error at the receipt's stored precision. |
| Original producer | Notebook `27c7d296022047f4aef8b981cdc32629`, successful run `271a2928-a5ce-4297-a57c-3e9f6a270ce7`. It declares historical `forecast_asof` dates and training/reveal boundaries by week. The archived source records the oracle reveal after each SHA lock. It supplies simulated chronology with known research exposure. |
| Existing independent replay | Successful November 24 run `fb0cde5f-e126-41bf-8013-aebf716b24e9`, notebook `d56dfb0a90c74f7d8373ec24f78090e9`, block `dcfd2c08e8914ed2b43d37555db3faec`, source hash `977f04a0cfa69f41b55b147346ca6bcea7aa0d195332f9c4ddcf8123f07c070d` matched between the run and notebook. It verified original frozen/revealed hashes for all 18 weeks and the oracle, reproduced 547 graded, 321 ungraded and zero frozen QB rows without a reveal, and reproduced the game/week bootstrap intervals. Means were 107.96011463508566 squared attempts for the QB share substitution and 45.03384209800393 for team volume. Original diagnostic notebook `59313460e2b64f16ad258d97ae73ac33`, run `47cef69a-b4a2-4e58-823a-deff2c4cd3cd`. |
| Settlement identity red team | Historical run `ce6d4db3-5781-4692-82b6-9990d9ab2130`, notebook `7b533750923b4b73912593970331b6f8`, block `24c982124eea4b8d9423d6917194b366` found 23 wrong-team joins in the 38,832-row all-market historical scoring. None of the 23 flagged rows had the pass-attempts stat. The offline checker explicitly joins the QB outcome by event, team and player. |

The 321 ungraded reveal rows are unresolved outcomes in this receipt. The evidence supplies no DNP or participation labels for them. The allocation factor is the ratio of the predicted QB mean to predicted team mean. Actual QB and team attempts are allowed only in postgame diagnostics. The volume and share substitutions measure historical error sensitivity, with coverage limited to graded rows. The archive uses a simulated week boundary and lacks authenticated intraday source availability, model training completion, input freeze, forecast and kickoff timestamps for this cohort.

## Baseline comparison

The [approved Phase 1 baseline manifest](../config/directional_research_baseline_20261108.json) identifies run `1aa25d72-9e3d-57d0-a513-b648269ae942`, November 8, 2026 18:00 UTC, and code `e0652cacaea90b81869ebbaa4dd55079e3e35028`. The archived comparison header corroborates the day, run, code and 60/40 weights. Git independently corroborates the policy blob `2031bfe3d6740d1a459d215dc354cfbed90c1721` at both the original forecast revision and this branch's base. The manifest pins comparison SHA-256 `78983420bd4b7b08044a840d23168714b9ffc31ecd8e574c66dad72a18f27960` and official settlement SHA-256 `5838b4854763f078c150829708ed6440da71ef3b62cbfd56bb4645a21f617f99`. The header and policy were checked in this session. The full baseline files' SHA-256 values are manifest references. The manifest covers 257 NFL contracts with 68 consensus forecasts, 67 settled and one unresolved. Its settlement header shows seven pass-attempts consensus outcomes. Its 2026 event and contract universe is disjoint from the 2024 QB cohort.

The historical 2024 archive already stores a **same-line research comparator**, `p_over_static_player`, based on a player prior before 2024. Missing prior player evidence remains an exclusion. The archived run `9cf2a270-2711-4ee1-b51e-0b1348e5fb0f` in notebook `c0e559053bd446308c5ff2318ba229aa` separately reports pass-attempt Brier on 547 graded rows for the online hurdle probability (0.320174), frozen-parameters comparator (0.317079) and *rolling* player prior (0.258834). The rolling player prior and static prior are distinct archived fields. The online hurdle probability and the simulated mean used for the mechanism audit also come from separate forecast calculations in the producer. The reported Brier compares synthetic thresholds. The official Phase 1 frozen 60/40 comparison remains unavailable for the exact 2024 QB cohort.

The [November 10 Phase 1.5 findings](PHASE_1_5_FINDINGS_2026-11-10.md) document a second 2024 archive, the hybrid synthetic-line CSV SHA-256 `617b8693b6dbd17923c88b461789bfa7a3c50ec67b3b10783ce1e51f8526ff9b` with 107,319 contracts and 71,009 matched. Its `baseline_p_over` cannot be imported into the QB denominator without a separately proven exact event/team/player/stat/line and timing join.

## Offline evidence check

Run on an authorized byte-preserving copy of the hosted project files:

```bash
python scripts/nfl_qb_phase15_evidence.py \
  "$archive/pickem_runs/2024_walkforward_expanding_online_v2" \
  "$archive/pickem_runs/2024_walkforward_expanding_online_v2__PRIVATE_2024_ORACLE/oracle_2024.json" \
  "$archive/pickem_runs/phase15_20261110/qb_volume_allocation_receipt.json"
```

The receipt pins every original `FROZEN/week_01.json` through `FROZEN/week_18.json`, every corresponding `REVEALED/week_XX.json`, and oracle SHA-256 `978637383e6bfc8f9795ca102a358259e20753ea1ddb2ca4d78001f5e0849efa`. The check validates the original bytes before parsing, validates strictly advancing weekly as-of dates and reveal locks, reconstructs the postgame substitutions with independent arithmetic and counts every frozen QB contract. Its two-way synthetic Brier and log loss compare the archived hurdle probability to the archived static prior on exact matched non-push rows. Pushes and missing control on a non-push are separate coverage categories. A matching report records historical date-level replay. The script prints JSON and leaves the archive untouched.

This session independently verified the **receipt bytes and aggregate arithmetic** and inspected the earlier raw replay. A fresh local replay was blocked. The Deepnote file reader returned its 64 KiB ceiling even for line 1 of the first frozen/revealed files and oracle. The project inventory call returned an internal error, and the Cloud browser could not reach Deepnote (`ERR_TUNNEL_CONNECTION_FAILED`). The primary reproducibility blocker is an authorized export of the original single-line JSON files or their availability on a local read-only mount. The exact transfer requirement is all 36 weekly files plus the oracle and pinned diagnostic receipt. A newly formatted JSON export will fail the byte checks.

```bash
python -m pytest -q tests/test_nfl_qb_phase15_evidence.py tests/test_phase15_qb_archive_bridge.py tests/test_phase15_diagnostics.py tests/test_directional_phase1_validation.py
```

77 tests passed, including seven new synthetic tests for frozen-denominator coverage, exact team identity, duplicate reveals, frozen comparator mutation, date and training order, exact file hashes, and comparator coverage. These fixtures provide engineering evidence.

## Next bounded research step

First, run the checker against the original bytes and save its canonical output hash. For the model-family gate, establish a separately locked, same-event and same-contract Phase 1 evaluation on time-ordered games. It should retain every eligible QB and stratify no prior, unknown starter, no appearance, missing actual and changed-team cases. Bind training artifact cutoff and source availability/observation to the exact input freeze and immutable forecast, with forecast before kickoff and official final observed after the game. Capture an explicit pregame participation forecast and a team-attempt distribution with player shares plus an unassigned category. Then test whether a predeclared QB participation and constrained-attempt hypothesis improves a simple single-QB prior on matched, game/week-clustered proper scores and coverage. The Phase 1.5 disposition remains **defer model-family selection** pending P1.5-09 review and an approved experiment card. This checkpoint has no live certification or Phase 2 investment authority.
