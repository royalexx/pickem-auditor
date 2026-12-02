# V2.5 deadline scheduler and roster-free forecasting shadow

Approved input change on December 1, 2026. Phase 0R operational change and Phase 1 baseline under PA-V25-MASTER-2026-11-09 / v1.1. This decision amends the source requirements for the replacement shadow path. Historical signed evidence and old model contracts remain auditable under their original versions.

## Inputs and model

The forecasting path reads official schedules, prepared parameters, and earlier official FINAL box scores. It makes no roster, injury, depth chart, signed-history, or quote requests. It uses official event, side, and player IDs. A player is associated with the team from the latest supported prior box score. A trade, debut, absence, unexpected deployment, and a player with no earlier appearance are potential coverage gaps.

The PA-V25-FINAL-BOX-EMPIRICAL-1 empirical forecast uses up to eight explicit observations in a trailing 60-day window, with at least four appearances for the candidate's latest observed team. Only archived data genuinely observed by the parameter cutoff enter the artifact. The artifact must be prepared by the dispatch opening and remain at most two days old. All probabilities are conditional on playing and having an explicit stat. Participation is unknown. Missing stats and DNP are accounted for separately from observed zeros. NFL covers explicit passing, rushing, receiving, targets when present, and ESPN total tackles as a research stat. This tackles label carries no independent sportsbook parity claim. Signed yardage remains signed. NBA covers points, rebounds, assists and threes. NHL covers skater shots on goal.

This baseline has finite support. A realized value outside that support has infinite log loss and is labeled explicitly. Report CRPS and the out-of-support denominator. No line or price input exists in this pipeline. Brier, directional price comparisons, payouts, Tier promotion, calibration, and ranking are unavailable for its inputs. Compare matched forecast/actual identities and cluster by game/date before assessing comparative performance.

## One daily plan and local timers

Use one supervised Linux host with a durable local filesystem and synchronized UTC clock. Both supervisor processes share the exact same absolute SQLite WAL file on that host. SQLite WAL requires local process coordination. Separate detached Deepnote runs or network mounts do not qualify as a shared production journal.

A daily job archives one official scoreboard per sport and registers UTC deadlines for the Toronto date. On the documented windows, dispatch opens NBA at T−120 and NFL at T−60. NBA uses the earliest tip of the common slate. NHL opens each job at T−65 as an initial runtime budget, subject to live measurement. The hard freezes are NBA T−60, NFL T−30 and NHL T−15. The worker stops seventeen minutes before hard freeze. The finalizer starts fifteen minutes before hard freeze. NHL and NFL jobs are event scoped.

Dispatch rechecks the official schedule and guards its claim by the precise plan revision and open window. An explicit pre-claim change can register a newer revision with newly computed timers. A missing event cannot silently push a common freeze later. A claimed or sealed revision stays immutable. The timer processes inspect their local journal. They do not poll sports providers outside scheduled work. The finalizer never calls a provider or model. It closes events from persisted results or writes reasoned abstentions. A post-commit readback records whether the seal was actually observable before hard freeze. An absent or late seal remains a failure in the audit and is ineligible for grading. Whole-host, disk, scheduler, or pre-plan outages can still make a deadline physically unachievable.

## Entrypoints

All commands run from the checkout pinned to the tested revision. Configure the host supervisor to restart the independent dispatch and finalizer processes, and route their JSON output into the existing ops sink. Use an operating supervisor rather than running this forever in a detached notebook.

```bash
python -m scripts.v25_freeze_pipeline --db /absolute/local/shadow.db morning YYYY-MM-DD
python -m scripts.v25_freeze_pipeline --db /absolute/local/shadow.db supervise dispatch YYYY-MM-DDTHH:MM:SSZ
python -m scripts.v25_freeze_pipeline --db /absolute/local/shadow.db supervise finalize YYYY-MM-DDTHH:MM:SSZ
```

Choose supervisor expiry after the last expected freeze and restart both from the same journal when the host returns. Register planning ahead of the earliest possible opening. The morning command plans the current Toronto slate, archives prior-day finals, prepares the available prior observations for the next opening, and grades independently verified seals for the prior date. Initial seeding uses the `collect YYYY-MM-DD` and `prepare` commands with genuine earlier finals. The `verify KEY` and `grade KEY` commands audit a single slate or event. A late final can be graded by repeating the latter after its official final is available. A forecast cannot be added after freeze.

## Acceptance and rollback

Run the missed-slate replays, provider timeouts, moved games, duplicate starts, real worker exit, absent worker and late-finalizer tests. Start with a short isolated runtime exercise. Before retiring the legacy coordinator, complete prospective live shadow capture and subsequent official grading on all three sports. Verify coverage, parameters eligible at opening, source identity, deadline margins and worker/finalizer durability under load. Preserve old forecasts, official settlement records, the 06:00 grading path, and the training pause. Rollback is to stop the shadow supervisors and retain their journal and source bytes. Daily scheduling, production publication, and model/Tier promotion have distinct gates.
