# Locally pre-registered hypothesis and stopping criteria

Copied verbatim from `bounded-round/protocol.json`; the saved protocol is the authority. Registration was local, not independently notarized.

> The large, workload-insensitive RC pause is dominated by avoidable native-owner rescan and other fixed integration work. A sound dirty-owner remembered set and removal of unused forwarding-metadata charges can achieve RC pause p50 below10ms and completion of all three workloads at the original2x cap.

> Any workload fails completion at the original2x cap in the final10-process cells.

> RC-only pause p50 is10ms or higher in any final LXR cell (evaluate per-run and pooled; require everyrun below10ms).

> Correctness regressions unresolved, required two-hour ungated stress incomplete/failed, or insufficient RC samples: no-go, never performance pass.

> One week elapsed: stop optimization and report blockers; no extension without new user instruction.
