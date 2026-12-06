# Ungated long stress results

Both required duration runs passed on native reference fix v2 + core reuse v2. These are correctness runs in the existing Linux container, not performance measurements. Four application threads per process performed shared object-array updates, weak reads, strong publication, drops, bounded graph/self-cycle mutations and allocation pressure. No scheduling gate or explicit collection was used.

| Profile | Actual duration (s) | Master seed | Passed tracing cycles | Failed cycles | Pass / fail per 1,000 | RC pauses | Initial | Final | Full |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| release | 28808.713045 | 1837649152041 | 54,141 | 0 | 1000 / 0 | 216,571 | 50,243 | 50,243 | 3,898 |
| debug | 7202.025171 | 835029184671 | 2,939 | 0 | 1000 / 0 | 11,734 | 2,725 | 2,725 | 214 |

Completed tracing cycles = Final + Full; every such cycle had a nonempty native sanity traversal. RC pauses and Initial pauses are separately reported.

The checker accepted every completed tracing cycle and the actual duration endpoint. The native consistency checks were enabled throughout; the two profiles ran concurrently as separate processes. No armed/parked scheduling-gate events, explicit user-triggered collections, fixture failures or native errors were accepted.

## release

Allocation trigger counts: `{"allocation_policy_poll": 320955}`. Concurrent packets with observed mutator progress: 66,039 of 2,110,193 total packets. These counters establish exercised activity, not speed.

Raw stdout: `<WORKSPACE>/results/lxr-concurrent-stress-s7yyir93/closeout/ungated-reuse-v2-long-release-native/stdout.jsonl`
Raw native log: `<WORKSPACE>/results/lxr-concurrent-stress-s7yyir93/closeout/ungated-reuse-v2-long-release-native/stderr.log`
Run receipt: `<WORKSPACE>/results/lxr-concurrent-stress-s7yyir93/closeout/ungated-reuse-v2-long-release-native/run.json`

Collector SHA-256: `2caf45d6c3a79ab5c3f91dbfc1ef674e49230f19b659f83b121c6b135f3b71a7`

## debug

Allocation trigger counts: `{"allocation_policy_poll": 17398}`. Concurrent packets with observed mutator progress: 3,348 of 114,450 total packets. These counters establish exercised activity, not speed.

Raw stdout: `<WORKSPACE>/results/lxr-concurrent-stress-s7yyir93/closeout/ungated-reuse-v2-long-debug-native/stdout.jsonl`
Raw native log: `<WORKSPACE>/results/lxr-concurrent-stress-s7yyir93/closeout/ungated-reuse-v2-long-debug-native/stderr.log`
Run receipt: `<WORKSPACE>/results/lxr-concurrent-stress-s7yyir93/closeout/ungated-reuse-v2-long-debug-native/run.json`

Collector SHA-256: `a7945e4030ac283ab7a804fe00a45ca0435555cf31e899d77db27b21cd7c419c`

## Interpretation

There were 57,080 passed completed tracing cycles across the two required runs and zero observed failures. This is finite evidence for the declared configuration and workload, not a proof of all schedules or production readiness. The earlier failed pilots are not included in this clean-candidate rate and remain disclosed in CORRECTIONS.md and the ledger.

Four mutators per process, one GC worker, nonmoving x86_64 LXR; restricted compiled single/clearSource array stores, other Java interpreted. Seeds reproduce random choices, not operating-system schedules. No performance or exhaustive correctness claim.

Protocol and provenance: long-run-inputs.json, long-run-driver-snapshot/, native-fix-v2-receipt.json, collector-profiles-reuse-v2/, build-v1/receipt.json, ungated-reuse-v2-long-pair.json.
