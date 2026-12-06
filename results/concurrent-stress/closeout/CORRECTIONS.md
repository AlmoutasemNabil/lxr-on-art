# Corrections before the long stress run

The accepted gated checkpoint was insufficient to detect the first free-running failures. Original binaries, logs and failed run statuses are preserved. The final candidate combines native reference fix v2 and core reuse fix v2; the Java fixture and checker are unchanged after their initial setup fixes. No performance result is inferred.

## Native correctness failures

1. Two accepted-baseline debug pilots failed with seed 835029184671: a poisoned weak referent reached Reference.get, and a separate run reached a missing-VO assertion during RefreshNative. Final/Full had removed deferred referent counts while native discovery skipped already-marked referents. The native correction gives every retained referent a balanced current-epoch lease. Source review found the analogous omission for marked system weak values; these now receive leases in an extra tracing-closure drain round. RC-time processing remains absent by design.

2. A later native-v2 debug pilot failed around 75 seconds: post-allocation found a VO bit already set at 0x2428070. The RC allocator can choose newly dead holes from a previously reusable block, where unpromoted garbage still has stale identity bits. The correction clears VO metadata for exactly the already-owned RC-dead range before its payload is overwritten. Diagnostic observations confirmed VO-set starts with count zero inside selected holes; counted identities still cause an assertion. The original set_vo_bit assertion remains.

## Setup and evidence failures

The soft-test launcher initially combined interpreter mode and JIT without the compiler gate; ART rejected its options before Java execution. A control driver omitted a required context key. The first native-v2 build omitted a mutator-lock annotation. Each failed attempt and subsequent correction is in the ledger.

The first core-reuse release pilot printed its native success endpoint, but a temporary eprintln diagnostic interleaved with concurrent logging. The unchanged checker rejected malformed JSON, and that run remains failed. Core reuse v2 formats diagnostic records with the existing buffered emission path. Both pilot reruns passed without repairing logs or relaxing checks.

## Final-candidate prerequisites

| Profile | Pilot duration (seconds) | Completed tracing cycles | RC pauses | Master seed | Outcome |
|---|---:|---:|---:|---:|---|
| debug | 124.262422 | 33 | 152 | 835029184671 | passed |
| release | 120.683408 | 182 | 745 | 1837649152041 | passed |

The final candidate also passed all 48 existing control outcomes (26 clean, 22 correctly detected intentional omissions), and the single soft-before-OOME testcase in both profiles. All completed Final/Full cycles in these pilots had nonempty native sanity traversals. These short pilots do not count toward the requested long durations.

The required long pair is recorded in ungated-reuse-v2-long-pair.json. Both duration runs subsequently passed: release 54,141 completed tracing cycles over 8 hours and debug 2,939 over 2 hours, with zero failures. Phase 1 is closed for the declared configuration; see LONG-STRESS.md and PHASE1-CLOSEOUT.md. The 48,000 earlier gated runs remain evidence for their original binary; they are not claimed as runs of the corrected candidate.

Sources and evidence: retained-reference-fix-v2.patch; core-reuse-fix-v2.patch; ungated-baseline-failures.md; allocator-failure-excerpt.log; vo-bit-reuse-failure-findings.md; reuse-logging-correction.md; pilot-summary.json; reuse-fix-v2-controls-v1/summary.json; soft-before-oom-summary.json.
