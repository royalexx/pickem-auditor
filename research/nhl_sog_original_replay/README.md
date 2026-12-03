# Original NHL SOG Poisson replay

Historical research check under PA-V25-MASTER-2026-11-09 v1.1, P1-01 and P1-04. The later full-slate integration used the #201 P2 source format and the #202 P4 count family. The exact producer pin was `56b6cb9b33d257b34130f2238d2d610fde137c6f`. The separately versioned scenario was `v25_nhl_sog_plugin_poisson_signed_own_history_v1`. No new forecast was issued.

For official event `2026020378` (CBJ at NJD) and goalie-independent skater SOG player `8475745`, the replay starts with 19 original derived observation bodies. Their SHA-256 values, SOG, TOI, game and player IDs and prefreeze clocks matched. Both original roster bodies and the official scoreboard body matched their P0 source receipts. The deterministic reducer reproduced the 8,021-byte model and the 3,445-byte forecast byte-for-byte. The original cutoff was 2026-11-19 20:26:48.323309 UTC. The freeze, issue and event start were 2026-11-23 23:40:00 UTC, 23:54:05.169218 UTC, and 2026-11-24 00:00:00 UTC. The model is conditional on playing, with participation probability unavailable. Historical raw HTTP and collector HMACs were outside the local replay.

| Record | SHA-256 |
| --- | --- |
| P2 bundle | `8f335b5297690dff491348c597365dd908de42995f92ddd4e678e449033fdfcd` |
| P0 features | `ca2046661172f8921a4d81de13919a452de18d81a73c2cd3e95c36e2c590e1b6` |
| P4 model | `9a04b2ae251687f4f49101cb9ec0b83b2e68765498d7725ff6624ebec8e01721` |
| P0 forecast | `3a93585e3a97798572fd55f06a575cb32f30c0ac3c679e66bd4a8df3c1f6b5a1` |
| Game receipt | `bb5794b78ad94b9ab1cd2fd393425e5e77a83adebdc79ca26a0cbe92f65807fa` |
| Actual late abstention for player 8478500 | `6d82670901fdb21343bd80c96d6630a3ec2202ae9f1ca0b263884af25a577f90` |
| Earlier #201 Nov 21 source rejection, event 2026020361 | `32dc09130d3d670592ca39e1e652e671c935842f8bf5eb6a08f0b8361973a104` |

## Reproduce the local check

1. Use authorized read-only access to Deepnote project `9cc31536-93be-44db-bdeb-06fba3f61410`. Copy the named records as original bytes to an isolated local archive, preserving their project-relative paths. The constants in `verify_replay.py` identify each path and required completion marker. From the game receipt use all six forecast SHA-256 values. The model's `source_manifest` and `history_pool_relative_path` locate the 19 derived observations. The P2 bundle references three P0 source records in `research/p0_integrity_store/sources`, whose `archive_path` values locate the original scoreboard and two roster bodies. The original readback run `c53e3758-c31b-46b0-8056-c5b33091eac0` provides the six `PHASE15_PREGAME` factors. Save its `factors` array as the readback input to the numerical check.
2. Set `REPLAY_CODE` to this research checkout, `ORIGINAL_CODE` to an isolated checkout of the producer pin above, and `ARCHIVE_ROOT`, `OUTPUT_DIR`, and `READBACK_FACTORS` to your local inputs and output directory. Use Python 3.12 and SciPy (the recorded reference used 1.18.1). Create the output directory before running.

```sh
(
    cd "$ORIGINAL_CODE"
    PYTHONPATH="$ORIGINAL_CODE" python "$REPLAY_CODE/research/nhl_sog_original_replay/verify_replay.py" \
        "$ARCHIVE_ROOT" > "$OUTPUT_DIR/replay.json"
)
(
    cd "$REPLAY_CODE"
    PYTHONPATH="$REPLAY_CODE" python research/nhl_sog_original_replay/verify_tail.py \
        "$OUTPUT_DIR/replay.json" "$READBACK_FACTORS" > "$OUTPUT_DIR/tail.json"
)
```

The historical forecast and model hashes should match the table. The numerical script compares all six Poisson rates with SciPy at 36 integer and half-integer probes covering the stored-mass boundary and distant tail. The recorded maximum relative errors were `9.89e-13` for Over and `8.55e-14` for positive Push. The probe lines carry no offer semantics.

The November 13 Gamma–Poisson archive is a distinct original predecessor. Its manifest SHA is `5b406eeb22e22c8637ae0731e35567b8eb9216b590cbd768b0c6174c6e916689`. The Deepnote connector's 64 KiB single-line read limit blocked its model and snapshot bytes. The compact archive audit lacks the exposure probability vector. This leaves the original Gamma mixture replay and its tail check open.
