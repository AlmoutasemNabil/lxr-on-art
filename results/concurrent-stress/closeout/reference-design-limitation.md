# GAP-REF-001: documented design limitation

Reference processing occurs during tracing cycles: the Final pause of concurrent tracing and Full collection. RC pauses retain referents until tracing processes them. Weak/soft/phantom clearing, enqueueing and finalization may therefore be delayed through RC-only pauses. No RC-time reference processor is planned.

The tracing-time kept-referent correction repairs a separate premature-reclamation defect; it does not change that policy. The one added reference testcase is SoftBeforeOom, run in both profiles on native fix v2 + core reuse v2. It builds 64 soft-only referents, retains strong allocation pressure, and checks every soft reference immediately upon the first allocation-thrown OutOfMemoryError, before freeing ballast or requesting a collection.

## debug

Raw stdout: `soft-debug-reuse-v2-native/stdout.jsonl`

```json
{"event":"soft_pressure_start","initial_present":64}
{"event":"soft_oom_endpoint","caught":true,"uncleared_at_first_oom":0,"retained_allocations":1655,"rc":2,"initial":0,"final":0,"full":5}
{"event":"fixture_result","case":"soft_before_oom","status":"passed"}
```

Completed native collections: {"RefCount": 2, "Initial": 0, "Final": 0, "Full": 6}. Nonempty sanity-checked tracing cycles: 6.

## release

Raw stdout: `soft-release-reuse-v2-native/stdout.jsonl`

```json
{"event":"soft_pressure_start","initial_present":64}
{"event":"soft_oom_endpoint","caught":true,"uncleared_at_first_oom":0,"retained_allocations":1655,"rc":2,"initial":0,"final":0,"full":5}
{"event":"fixture_result","case":"soft_before_oom","status":"passed"}
```

Completed native collections: {"RefCount": 2, "Initial": 0, "Final": 0, "Full": 6}. Nonempty sanity-checked tracing cycles: 6.

Both executions observed 0 uncleared referents at the first OOME. This finite pressure test supports the required soft-before-OOME behavior for this configuration; it does not establish every finalization/resurrection/reference-policy behavior. Earlier baseline/native-only runs remain preserved separately.
