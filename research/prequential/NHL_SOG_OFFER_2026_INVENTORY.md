# NHL SOG line-backed feasibility · November 2026

The chosen research contrast is **archived Engine B versus archived Engine A on NHL skater shots on goal, Over side only**. Both frozen model versions and their recorded probabilities must come from the same original forecast row. No other sport, alternate market, side, candidate scoring or outcome labels were opened for this pass. This is separate from the December 3 SOG pilot, the SOG mixture, and the historical decade.

Local readonly access at Git pin `6610adf56ad62c1e786aeaa7f3190a77eedb421f` covered 19 original afternoon bundle objects, including eight sharded manifests. Use the earliest frozen afternoon capture per Toronto date. The aggregate cutoff is the earliest archived start across NHL quotes and frozen forecasts for that date. It is an upper bound on an independently complete NHL-slate cutoff, since the archive's cited games need not cover every game. Rows with no archived collector quote clock stay outside pre-cutoff counts. A provider update field by itself is insufficient.

The quote filter requires an explicit collector observed time strictly before cutoff, market update no later than that observation, the slate date, nonempty event namespace, event/team/opponent/player identity, a numeric line and both numeric side fields. Quote keys collapse duplicate books on the same identity and line. The forecast-screen count additionally requires matching line, event start, namespace, normalized player name and teams, a forecast strictly before cutoff, a compatible quote observed by forecast time and both archived win probabilities. Candidate-key duplicates are excluded. The result is a **potential** pairing inventory. Full official schedule, stable player-ID linkage and exact provider settlement rules are later prerequisites for a scored cohort.

| Measure | Count |
| --- | ---: |
| Archived first-afternoon dates | 8 |
| Raw NHL SOG quote rows in those batches | 3,054 |
| SOG rows in explicit collector-clock quote archives | 1,296 |
| SOG quote rows clocked before earliest covered start | 765 |
| Unique pre-cutoff player/team/event/line keys across date | 303 |
| Dates with any such quotes | 3 |
| Potential exact-line pre-cutoff frozen Over A/B pairs | 205 |
| Dates with any such pairs | 2 |
| Rankable forecasts under at least 20 prior legs on five prior dates | 0 |

Potential pairs occurred on November 10 (118) and November 11 (87). Earlier November 9 contributes 117 pre-cutoff quote rows, 57 line keys and zero frozen pairs under the same rule. The other dates contribute no collector-clock rows before the covered cutoff. The two-date bound excludes a five-prior-date calibration cell even in the optimistic case that every screened pair would settle. The walk-forward score stage was not entered, and no finals, pushes, missing outcomes, calibration curve, Brier/NLPD, or top-ranked picks were derived. Unopened outcomes are unknown.

Reproduce locally from the existing authorized Git object store. The command uses the existing provider normalizers and never accesses a provider. It decodes original afternoon objects and emits only aggregate information.

```sh
PYTHONPATH=.:scripts python -m research.prequential.nhl_sog_offer_inventory
```

The next useful prerequisite is a locked NHL SOG line-backed calendar with at least five eligible prior dates **per calibration cell**, at least 20 earlier paired settled legs per cell, and a distinct later evaluation date. Confirm the full date cutoff and settlement semantics before using any such cohort. Preserve push and missing statuses. The current November archive is too thin even before those checks. [Aggregate output](NHL_SOG_OFFER_2026_INVENTORY.json)
