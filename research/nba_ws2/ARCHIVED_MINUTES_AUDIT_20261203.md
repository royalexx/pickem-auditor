# Phase 7 read-only audit of archived NBA minutes

**Research only · PA-V25-MASTER-2026-11-09 v1.1, §6 and Phase 7 minutes/rotation**

The bounded source is `NBA-WS2-20261115-v1` at [draft #138](https://github.com/royalexx/pickem-auditor/pull/138), head `02426dd1b9c2b0cca28eaf69888adadc0021afa5`. The saved report identifies scoring code `df22657d0ee51005e0d7417a4a61468939217736`. The audit streamed the previously scored matched-appearance CSV and rebuilt inclusive 90% coverage from the stored quantiles and observed minutes. No model fit, forecast reconstruction, or report replacement was involved.

The compressed archive SHA-256 is `0bec8ff5b547e1feead4428c501790bd74e81db7f241cdb9691a1be9e9264541`. The saved score report SHA-256 is `0c35d53a1c7b82477b3cb47e15153ec64ecc5dd4894a27ba04e64e1c266d4a2d`.

The 2024-10-22 to 2025-04-13 holdout contains 25,641 unique played appearances, 1,231 franchise games and 164 dates. There are no game IDs assigned to multiple dates or records whose last feature appearance date equals or exceeds the target. The recorded training window ends 2024-04-14. These are date-resolution checks of the archived diagnostic split.

| Model | All appearances covered | Low minutes covered (of 2,154) | Low minutes below interval | Low minutes above interval |
| --- | ---: | ---: | ---: | ---: |
| M0 | 23,226 | 1,739 | 397 | 18 |
| M1 | 22,812 | 1,665 | 489 | 0 |
| M2 | 22,868 | 1,558 | 586 | 10 |

Every rebuilt coverage flag matched. For M2, the 181 fewer low-minute appearances covered relative to M0 arose from 189 more observations below the interval and eight fewer above it. That diagnostic localizes the loss to the lower bound in this outcome-selected cohort. Preserve M0 as benchmark and the draft's no-adoption decision.

```bash
python -m unittest discover -s tests -p 'test_nba_ws2_archived_minutes_audit.py' -v
```

Both tests passed with Python 3.12.14 and standard-library dependencies. The original result files remain intact. The low-minute cohort is defined by realized minutes. The archive has no authenticated pregame availability/rotation clock, a complete independently observed eligible roster, or explicit DNP labels for the denominator. It also lacks full team-minute denominators needed to independently derive the inferred-overtime subset from this CSV. The next Phase 7 prerequisite is a hash-pinned, untouched minute/rotation sample with pregame source clocks and eligible roster and official team/player minutes, overtime period count, DNP and correction lineage. That evidence can distinguish lower-tail interval failure from participation uncertainty on a prespecified cohort.

## Overtime population follow-up

Recovered the exact 2025 played-points population at `97a8bb566826afe5a3e5a7b8c632043d8a1dca24`, Git blob `19cc088126c1e4111fda606306b1b68b8a6ef431` and gzip SHA-256 `c129a51b37fe3ef2eb4771ab02a9897342fd90eb80ed3bb510fce06412b30f6d`. An independent team-minute accounting check uses exact decimal minutes from the archive. Of 26,275 played rows, 44 non-franchise rows were excluded and 26,231 were retained. All scored appearances matched exact game, player, team, date and minutes. The published one-team threshold (257.5 minutes) and a two-team sensitivity rule yielded identical membership for this archive. The sensitivity requires both teams to infer the same nearest number of overtime periods and to be within six minutes of 240 + 25 × periods, mirroring the archived training-time tolerance. No change to the published cohort definition is implied.

The retained source covers 1,171 inferred regulation games, 56 inferred single-overtime and four inferred double-overtime games. The scored overtime subset contains **1,129 appearances, 60 games and 52 dates**. Coverage rebuilt from frozen endpoints was **870/1,129 for M0, 767/1,129 for M1 and 768/1,129 for M2**. M2 had 310 outcomes above its interval versus 212 for M0, which accounts for 98 of its 102 additional misses. This is an outcome-selected workload diagnostic. The game clocks and period counts needed to verify actual overtime are still missing.

```bash
source_path=data/bayesian_warehouse/populations/nba/points/2025.jsonl.gz
archive_dir=$(mktemp -d)
blob=$(gh api "repos/royalexx/pickem-auditor/contents/$source_path?ref=97a8bb566826afe5a3e5a7b8c632043d8a1dca24" --jq .sha)
gh api "repos/royalexx/pickem-auditor/git/blobs/$blob" --jq .content | base64 -d > "$archive_dir/2025.jsonl.gz"
NBA_WS2_PLAYED_POPULATION="$archive_dir/2025.jsonl.gz" python -m unittest discover -s tests -p 'test_nba_ws2_archived_minutes_audit.py' -v
```

All three archive checks passed. The archive test skips its source-backed overtime check when no external source path is provided. The three existing fixture controls for unknown availability, exclusion of DNP from played history and unresolved underfilled rotations also passed. The recovered dataset is appearance-only. It supplies no usable DNP or roster-eligibility denominator and no pregame rotation clock, so those Phase 7 requirements remain blocked pending authentic source receipts. Preserve M0 and the no-adoption decision until an untouched cohort with those fields can test participation and workload separately.
