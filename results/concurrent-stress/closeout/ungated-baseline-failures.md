# Ungated stress: baseline failures and correction

The original hypothesis was falsified on the accepted stress-v4 ART / stress-v7 Rust baseline. Two debug pilots with master seed 835029184671 aborted after roughly 11–13 seconds. Neither counts toward the required two hours.

- `free-debug-pilot-v1-native/stderr.log`: after Final 3 (RC27, Initial3, Full1), Reference.get encountered a poisoned 0xdead object; native exit 134.
- `free-debug-pilot-v1-r2-native/stderr.log`: after Final 3 (RC24, Initial3, Full0), the next RC pause failed in RefreshNative/ProcessIncs: VO bit not set; native exit 134.

Final/Full removes the temporary RC edges used to defer Java reference processing. The old native discovery path skipped already-marked referents. Marking alone did not protect those values from a zero-count decrement, leaving a retained weak pointer to retired memory. The v1 native patch queues every nonnull referent and gives every value kept by tracing policy a deduplicated, balanced LateTracer lease. White weak/phantom referents still clear. RC processing is unchanged.

The corrected v1 debug pilot completed 121.657 seconds: 45 sanity-checked tracing cycles (39 Final, 6 Full), 211 RC pauses, and 57 packets overlapping mutator progress. All 48 existing reference/barrier controls passed their expected outcomes on v1: 26 clean, 22 deliberate omission failures. This short pilot is not the required long stress.

Source review then identified the analogous counted-lease omission for system weak values (JNI weak globals and interpreter caches). No individual crash has yet been uniquely attributed to that path. v2 adds a marked-only retention pass at tracing closure, followed by one drain round before the existing terminal weak sweep. It does not add RC-time reference processing. Final v2 validation and long stress are pending.

The 48,000 accepted gated runs remain evidence for the original binary, not for the corrected candidate. Every failure and fix is appended to the ledger; old raw results remain intact.

## Native v2 result

All 48 existing regression controls again passed their expected outcomes (26 clean,22 detected omissions), and soft-before-OOME passed both profiles. The new v2 ungated debug pilot failed after about75 seconds: `VO bit already set` in post-allocation at0x2428070, after Initial26; 27 completed tracing cycles had passed sanity (25 Final,2 Full). This is an allocation/reuse investigation, distinct from the earlier Java referent defect. Neither required long run has started. See `allocator-failure-excerpt.log` and the preserved full native log.
