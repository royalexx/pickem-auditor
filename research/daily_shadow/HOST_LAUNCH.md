# Owner-review packet for the detached daily pool

This packet uses a separate checkout and execution attachment. Both existing
automations, the current Deepnote block, its bundled runner ZIP and the private
December 3 pilot are outside its write path. The proposed attachment consumes
ordinary on-time seal readbacks and completed grade references. There is no
new collector or provider call and no dependency from the ordinary 06:00 job
to either sidecar.

## NBA handoff and current gate

The published assist adapter at `5740c98bbea9737779b4ad10ffb8c47da00443db`
can use the already-normalized assists. The two laws need a target and past
regular-season event IDs, complete five-game team assist totals and histories
available by the common slate opening, and the ordinary scheduled game IDs.
The worker must run inside `[opens_at, stop_at)`. The current detached reader
runs after normal seal readback and cannot meet that worker window.

The actual `4df20e5` planner stores the schedule reference and projected events.
The projection in `freeze_sources.all_events` omits season phase.
`prepare` reads normalized FINALs across 60 days and builds per-player
observations, which omit season classification and are not a complete
team-total export. Past scoreboard source files may exist. The supported
daily attachment has no verified, pre-opening season classification mapping
for the target and selected historical FINALs, including Cup-final exclusions.
An NBA seal alone cannot supply one. No phase field is inferred from date,
event ID or status. NBA remains `NO_VERIFIED_REGULAR_SEASON_BUNDLE`.

To enable NBA on a later reviewed revision, first obtain a bounded read-only
pre-opening export from already-existing archived NBA schedule and normalized
FINAL products. Pin the phase evidence and clocks, exact native slate plan and
worker-window quote-independent candidate universe. Pass that verified bundle
to the published `predict(bundle, generated_at)` as a separate worker
attachment. Keep its packet outside the incumbent grader. Bind the packet,
spec digests and readback before deadline. In the separate morning attachment,
use the ordinary FINAL for the exact event and intersect candidate and
incumbent scores by event, player, team and stat. Preserve all unmatched and
abstained denominators. The adapter's six-game archived simulation supplies
120 common rows. Its reconstructed clocks do not verify live compatibility.
NFL remains disabled pending verified weekly/as-of input.

## Synthetic storage canary

Only an owner-approved isolated Basic CPU attachment should run this. Use
the pinned source revision, already installed dependencies, no production
mount, and a dedicated private persistent directory with basename
`shadow-sidecar-canaries`. Both independently detached executions must see
that same directory. Export a fresh 32-character random lowercase hex token
to both executions. Record immutable run IDs outside the production archive.

```sh
umask 077
python -m research.daily_shadow.storage_canary write --root "$CANARY_ROOT" --token "$CANARY_TOKEN"
# In a second independent invocation, on the same isolated persistent mount
python -m research.daily_shadow.storage_canary read --root "$CANARY_ROOT" --token "$CANARY_TOKEN"
```

Both commands must emit the same six canonical body hashes below. Writer
requires conflict rejection, reader requires all three envelopes per family.
A repeated write token must fail. This tests cross-invocation visibility and
the storage primitives. The NBA-shaped data are synthetic storage markers,
with no claim of NBA data or model integration.

| Family | Pair | Ready | Comparison |
|---|---|---|---|
| NHL SOG | `348de9c3eaef892afcc7f534e2f2e7c9eb3a61c7a783aec042f6c65843cceafa` | `5dfa17bc9cb68114139f85356b6235cd531f2b2dd1ca434c796dd0008ae1f8dc` | `9eb22de9d897efce72f7cb95b2b5ad16356ec8fb719c7cd6af9392f3dff85b04` |
| NBA assist | `43dba0b3c818895451b6223fe8edc4e8441326288ca01f9d842a00a18591a925` | `c5aaf77d58fa2267109159c852d974ee6f2bed66667f9a7a0148aefd162b9a59` | `90a23e2475c9e7fe2473e44893a91950bda6616bde319b177f3a477e72c105cb` |

Retain the six hashes and run IDs. After verification, the owner can remove
only the exact token directory from the isolated mount.

## Gate, activation and rollback

1. Wait until the current slate, every scheduled or detached STAGE, and any
   overlapping ordinary activity have finished. Have a second reviewer
   confirm the quiet window and the unchanged deployed runner identity.
2. Privately export the exact current block source, embedded ZIP bytes, and
   both current automation prompts as `block.source`, `runner.zip`,
   `morning.prompt` and `stage.prompt`. Save byte-for-byte rollback copies.
   Record the platform's IDs, revision tokens, schedule and enabled state
   separately, plus the runner block pin present in both prompts. Verify
   that both prompts reference the same observed approved block pin. Export
   raw source/prompt content without pretty printing or newline conversion.
3. Run the two isolated canary invocations after separate authorization.
   Check independent QA and attachment read-only access to ordinary artifacts,
   same-mount sidecar visibility and end-to-end time budget. Leave NBA and NFL
   disabled. If the host can only support execution by changing the existing
   runner, leave the attachment disabled pending a separately reviewed release.
4. Candidate change is only the independently pinned attachment and a
   separate private pool. Use the CLI in [the coordinator README](README.md).
   Before and after attaching, independently export the four original assets
   and verify that all four hashes are exactly the values captured in step 2.
   The expected after hash equals the before hash for each asset. There is no
   new runner block or revised automation prompt to install. Actual live
   values must come from the current authorized export.

```sh
python -m research.daily_shadow.verify_host_pins "$PRIVATE_BEFORE_EXPORT" > "$PRIVATE_EXPECTED_PINS"
python -m research.daily_shadow.verify_host_pins "$PRIVATE_AFTER_EXPORT" --expect "$PRIVATE_EXPECTED_PINS"
```

Rollback the attachment by disabling its invocation, retaining immutable
shadow evidence and leaving the ordinary jobs in place. If anyone observes
drift in the original block, ZIP or either prompt, freeze activation. A host
owner should compare revision tokens and confirm the quiet window before
restoring the exact backed-up ZIP/block and both prompts as one reviewed
restore. Preserve the saved schedule and enabled state. Avoid blind overwrite
if a concurrent owner changed any asset. Re-export restored assets and verify
all four hashes, both automation references, and their saved schedule/state
before resuming any stopped task. Never publish new shadow records for past
deadlines.
