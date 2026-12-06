# LXR Phase 1 Concurrent Stress Checkpoint — v6 audit

> Generated from the v3 combined audit after two-prefix revalidation and tail completion. Correctness evidence only.

This LXR prototype combines deferred coalescing reference counting with a concurrent tracing backup. This report covers the declared ART integration fixtures and their mutation controls; it does not qualify arbitrary Android applications or the full upstream ART/MMTk test suites.

## Hypothesis and falsifiers

Restricted compiler-integrated LXR preserves reachable objects when compiled stores and Java/JNI weak exposure occur during actual concurrent marking, and its tests detect omission of the relevant marking barriers. FinalMark processes reference closure without requiring Full.

The protocol falsifiers are: A controlled mid-mark barrier omission does not produce observable premature reclamation while the clean paired test survives; Live target is retired after weak exposure into a proven already-scanned owner; FinalMark cannot clear/enqueue references and discover finalizers without Full; Any clean seeded stress run fails, deadlocks, lacks required overlap/ordering proof, or lacks actual selected test execution

## Candidate and method

The native ART candidate is stress-v4 with LXR audit, concurrent marking, and sanity enabled. V7 Rust release and debug receipts use the same source manifest as this ART build; the supplemental test receipt records 20 contracts, 55 concurrent-sanity tests, and 1 stopped-gate test. The v7 core receipt reports 12/12 selected tests passed.

The seeded campaign ran the release collector from the ART build receipt (/src/out/mmtk-headless-v2/host/linux-x86/lib64/libmmtk_art_headless_host.so, SHA-256 `276580f155f9e18125bea64c3fb86d30c622a552f236e9479d3091b6d57cbf40`) for its release profile, and the separately linked v7 debug DSO at `/record/collector-profiles-stress-v7/debug/libmmtk_art_headless_host.so` (SHA-256 `c157fa00a19656ee20a5b74d647385c9e58520c6dab6ee93c01fdef6490860b1`) for its debug profile. The debug DSO hash matches its link receipt and debug Rust archive; the release Rust archive hash matches the ART build receipt. Java inputs remain fixtures-candidate-v5. The frozen harness-v7 adds only the tail-driver dependency-provenance guard; validator v6 and native/Java inputs are unchanged. The legacy-v7 suite's recorded profile note is: `Legacy suite uses ART debug/release with the release Rust collector; seeded campaign uses matched ART/Rust profiles.`.

The seed manifest is `planned-stress-seeds-v2.json` (SHA-256 `19798950a23c1bf3a1e48fb88bc4f3f57f1eb8dba27aca72814cc8fbf42ffbc8`), with 48 groups and 48000 planned runs. There are 26 clean groups and 22 deliberate marking-omission groups, each with 1,000 distinct seeds, spanning debug/release ART and the recorded modes. Cycle/reference groups have no omission control; the remaining cases have paired clean/omission seeds. Current ART execution scope is x86_64 Linux in Docker, one GC worker, nonmoving heap.

Each repetition starts a fresh ART process with a 64 MiB heap. The harness runs up to eight independent processes concurrently; each process still has only one GC worker. Recorded seeds select yields, spins and short parks. They reproduce those timing choices, not the operating system's exact schedule. The controlled marking gate parks the worker after scanning the destination while the target remains white, then permits the store/exposure before tracing resumes. These are repeated constrained litmus tests; separate cycle/reference fixtures verify nonempty concurrent packets overlapping mutator progress.

The controlled native matrix has 48/48 validated outcomes (26 clean and 22 expected omission detections); its evidence validation verifies nonempty sanity traversals for all 26 clean controls. The validator-v6 cycle self-check passed 67 checks, including 17 intentionally corrupted evidence cases. The legacy verification receipt covers 38 positive runs, 7 expected rejections, and 10 diagnostics. These are separate correctness checks, not substitutes for the 48,000 combined audit.

## Seeded campaign outcome

Combined audit status: **passed_with_documented_validator_correction** — 48000/48000 outcomes validated, with 0 collector correctness failures. The two original segments stopped at 25380/48000 and 8513/22620; each stopped after one harness validator false positive. Offline v6 revalidation confirmed 18360 clean and 15533 expected omission outcomes across their 33893 unique rows. The exact unused-seed tail passed 14107/14107. Both harness failures remain separate from collector outcomes.

| Case | Mode | Build | Collector correctness failures / 1,000 | Deliberate faults detected / 1,000 | Original harness failures |
|---|---|---:|---:|---:|---:|
| cycle | interpreted | debug | 0/1000 | n/a (no mutation planned) | 0 |
| cycle | interpreted | release | 0/1000 | n/a (no mutation planned) | 1 |
| references | interpreted | debug | 0/1000 | n/a (no mutation planned) | 0 |
| references | interpreted | release | 0/1000 | n/a (no mutation planned) | 0 |
| satb | conservative | debug | 0/1000 | 1000/1000 | 0 |
| satb | conservative | release | 0/1000 | 1000/1000 | 0 |
| satb | inline | debug | 0/1000 | 1000/1000 | 0 |
| satb | inline | release | 0/1000 | 1000/1000 | 0 |
| satb | optimized | debug | 0/1000 | 1000/1000 | 0 |
| satb | optimized | release | 0/1000 | 1000/1000 | 0 |
| weak-java | conservative | debug | 0/1000 | 1000/1000 | 0 |
| weak-java | conservative | release | 0/1000 | 1000/1000 | 0 |
| weak-java | inline | debug | 0/1000 | 1000/1000 | 0 |
| weak-java | inline | release | 0/1000 | 1000/1000 | 0 |
| weak-java | interpreted | debug | 0/1000 | 1000/1000 | 0 |
| weak-java | interpreted | release | 0/1000 | 1000/1000 | 0 |
| weak-java | optimized | debug | 0/1000 | 1000/1000 | 0 |
| weak-java | optimized | release | 0/1000 | 1000/1000 | 0 |
| weak-jni | conservative | debug | 0/1000 | 1000/1000 | 0 |
| weak-jni | conservative | release | 0/1000 | 1000/1000 | 1 |
| weak-jni | inline | debug | 0/1000 | 1000/1000 | 0 |
| weak-jni | inline | release | 0/1000 | 1000/1000 | 0 |
| weak-jni | interpreted | debug | 0/1000 | 1000/1000 | 0 |
| weak-jni | interpreted | release | 0/1000 | 1000/1000 | 0 |
| weak-jni | optimized | debug | 0/1000 | 1000/1000 | 0 |
| weak-jni | optimized | release | 0/1000 | 1000/1000 | 0 |

The first original harness failure was a validator log-order false positive in the weak-JNI conservative release clean run (iteration 528, seed 7331744187912558326). ART exited 0, the exact strongly published target survived, and sanity completed. Its parked flag is atomically published before the parked note; validator v5 removed the unsupported note-before-snapshot predicate.

The second was a cycle interpreted release clean run (iteration 706, seed 6583112403117397093). The fixture's Java endpoint observed completed counters `[4,2,1,0]`; native execution later completed a second cycle and ended at `[4,2,2,0]`. Native logs show both watched identities retired during the first FinalMark (pause 6), with nonempty sanity traversals after that Final and the later Final (pause 8). The validator v6 timeline accepts the Java observation in program order without requiring a global quiescent endpoint. This corrects the validator's endpoint assumption; it is not a collector correctness failure.

First original failed-run log excerpt (verbatim):

```text
LXR_COLLECTION {"RefCount":1,"Initial":0,"Final":0,"Full":0}
LXR_COLLECTION {"RefCount":2,"Initial":0,"Final":0,"Full":0}
LXR_COLLECTION {"RefCount":2,"Initial":1,"Final":0,"Full":0}
LXR_AUDIT {"pause":3,"event":"stress_owner_scanned"}
LXR_GATE_SNAPSHOT {"stage":0,"gate":7,"target":8268160,"target_status":7,"destination":0,"temporary_source":0,"compiled_prewrites":2,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":3,"event":"stress_worker_parked"}
LXR_WEAK_EXPOSURE {"path":"jni","target":8268160,"gate":7,"target_status":7,"suppressed":false}
LXR_GATE_SNAPSHOT {"stage":1,"gate":7,"target":8268160,"target_status":7,"destination":8268160,"temporary_source":0,"compiled_prewrites":4,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":3,"event":"stress_gate_released"}
LXR_AUDIT {"pause":4,"event":"sanity_traversal_scanned","root_slots":0,"root_nodes":29198,"visited_objects":41188,"native_edges":48943}
LXR_COLLECTION {"RefCount":2,"Initial":1,"Final":1,"Full":0}
```

Second original endpoint evidence — [Java stdout](seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093/stdout.jsonl) and [native stderr](seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093/stderr.log):

Java endpoint:

```text
{"event":"cycle_final_endpoint","counts":[4,2,1,0],"first_state":3,"second_state":3,"pressure_bytes":198770688}
```

Ordered native timeline:

```text
LXR_AUDIT {"pause":5,"event":"pause_selected","kind":"InitialMark","user":false,"emergency":false,"hint_cycle":true,"hint_emergency":false}
LXR_COLLECTION {"RefCount":4,"Initial":1,"Final":0,"Full":0}
LXR_AUDIT {"pause":6,"event":"pause_selected","kind":"FinalMark","user":false,"emergency":false,"hint_cycle":true,"hint_emergency":false}
LXR_AUDIT {"pause":6,"event":"identity_retired","watch":0,"address":8294328,"before":1,"after":0,"first_at_address":true}
LXR_AUDIT {"pause":6,"event":"identity_retired","watch":1,"address":8294344,"before":1,"after":0,"first_at_address":true}
LXR_AUDIT {"pause":6,"event":"sanity_traversal_scanned","root_slots":0,"root_nodes":29168,"visited_objects":45215,"native_edges":48786}
LXR_COLLECTION {"RefCount":4,"Initial":1,"Final":1,"Full":0}
LXR_AUDIT {"pause":7,"event":"pause_selected","kind":"InitialMark","user":false,"emergency":false,"hint_cycle":true,"hint_emergency":false}
LXR_COLLECTION {"RefCount":4,"Initial":2,"Final":1,"Full":0}
LXR_AUDIT {"pause":8,"event":"pause_selected","kind":"FinalMark","user":false,"emergency":false,"hint_cycle":true,"hint_emergency":false}
LXR_AUDIT {"pause":8,"event":"sanity_traversal_scanned","root_slots":0,"root_nodes":29147,"visited_objects":45210,"native_edges":48797}
LXR_COLLECTION {"RefCount":4,"Initial":2,"Final":2,"Full":0}
```

Fault-injection controls omit the selected SATB or weak-exposure marking effect while retaining the normal RC mechanism; they are diagnostic positive controls for the test suite, not behavior attributed to the clean collector.

Each run retains its seed, raw stdout/stderr, selected collection-kind counts and completed collection-kind counts. Intentional faults can abort inside FinalMark when sanity detects the retired object; a selected Final is therefore distinguished from a completed Final. Every clean completed Final/Full requires a nonempty sanity traversal. The v3 combined audit verifies every archived record; both historical prefixes were revalidated offline with validator v6.
The offline combined audit reuses the corrected v6 validators and independently reconciles the seed manifest, unchanged raw-file hashes, native/Java/profile receipts, and failure ledger. It is an evidence-consistency audit, not a separate collector implementation or proof of all concurrent interleavings.

## Verbatim control-matrix excerpts

The following lines are copied verbatim from the listed `control-matrix-v7-native` stdout/stderr files. Within each stderr block, the original order shows gate activation, mid-mark mutation/exposure, later snapshot, and retirement or sanity outcome:

**Compiled SATB clean ordering** — `debug-satb-conservative-none/stderr.log`

```text
LXR_AUDIT {"pause":1,"event":"stress_gate_armed"}
LXR_AUDIT {"pause":3,"event":"stress_owner_scanned"}
LXR_AUDIT {"pause":3,"event":"stress_worker_parked"}
LXR_GATE_SNAPSHOT {"stage":0,"gate":7,"target":8268064,"target_status":7,"destination":0,"temporary_source":0,"compiled_prewrites":2,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":3,"event":"compiled_store_old_value_observed","slot":8268020,"target":8268064}
LXR_GATE_SNAPSHOT {"stage":1,"gate":263,"target":8268064,"target_status":7,"destination":8268064,"temporary_source":0,"compiled_prewrites":4,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":3,"event":"stress_gate_released"}
```

**Compiled SATB clean endpoint** — `debug-satb-conservative-none/stdout.jsonl`

```text
{"event":"mutation_final_endpoint","case":"satb","mode":"conservative","first_state":1,"second_state":1,"first_status":2,"second_status":2,"destination":8268064,"target":8268064,"gate_state":287,"counts":[2,1,1,0]}
```

**Compiled SATB omission and sanity failure** — `debug-satb-conservative-compiled-satb/stderr.log`

```text
LXR_GATE_SNAPSHOT {"stage":0,"gate":7,"target":8268224,"target_status":7,"destination":0,"temporary_source":0,"compiled_prewrites":2,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":3,"event":"compiled_store_old_value_observed","slot":8268180,"target":8268224}
LXR_AUDIT {"pause":3,"event":"compiled_store_old_value_selected","slot":8268180,"target":8268224}
LXR_GATE_SNAPSHOT {"stage":1,"gate":327,"target":8268224,"target_status":7,"destination":8268224,"temporary_source":0,"compiled_prewrites":4,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":4,"event":"compiled_satb_packet_suppressed"}
LXR_AUDIT {"pause":4,"event":"identity_retired","watch":0,"address":8268224,"before":3,"after":0,"first_at_address":true}
VMObjectModel::is_object_sane(object) returned false. object: 0x7e29c0
```

**Java weak clean exposure order** — `debug-weak-java-optimized-none/stderr.log`

```text
LXR_AUDIT {"pause":1,"event":"stress_gate_armed"}
LXR_GATE_SNAPSHOT {"stage":0,"gate":7,"target":8268080,"target_status":7,"destination":0,"temporary_source":0,"compiled_prewrites":2,"rc":2,"initial":1,"final":0,"full":0}
LXR_WEAK_EXPOSURE {"path":"java","target":8268080,"gate":7,"target_status":7,"suppressed":false}
LXR_GATE_SNAPSHOT {"stage":1,"gate":7,"target":8268080,"target_status":7,"destination":8268080,"temporary_source":0,"compiled_prewrites":4,"rc":2,"initial":1,"final":0,"full":0}
```

**Java weak clean publication endpoint** — `debug-weak-java-optimized-none/stdout.jsonl`

```text
{"event":"mutation_final_endpoint","case":"weak-java","mode":"optimized","first_state":1,"second_state":1,"first_status":2,"second_status":2,"destination":8268080,"target":8268080,"gate_state":23,"counts":[2,1,1,0]}
```

**Java weak omission order and retirement** — `debug-weak-java-optimized-java-weak/stderr.log`

```text
LXR_AUDIT {"pause":1,"event":"stress_gate_armed"}
LXR_GATE_SNAPSHOT {"stage":0,"gate":7,"target":8268176,"target_status":7,"destination":0,"temporary_source":0,"compiled_prewrites":2,"rc":2,"initial":1,"final":0,"full":0}
LXR_WEAK_EXPOSURE {"path":"java","target":8268176,"gate":7,"target_status":7,"suppressed":true}
LXR_GATE_SNAPSHOT {"stage":1,"gate":7,"target":8268176,"target_status":7,"destination":8268176,"temporary_source":0,"compiled_prewrites":4,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":4,"event":"identity_retired","watch":0,"address":8268176,"before":3,"after":0,"first_at_address":true}
```

**JNI weak clean exposure order** — `debug-weak-jni-optimized-none/stderr.log`

```text
LXR_AUDIT {"pause":1,"event":"stress_gate_armed"}
LXR_GATE_SNAPSHOT {"stage":0,"gate":7,"target":8268104,"target_status":7,"destination":0,"temporary_source":0,"compiled_prewrites":2,"rc":2,"initial":1,"final":0,"full":0}
LXR_WEAK_EXPOSURE {"path":"jni","target":8268104,"gate":7,"target_status":7,"suppressed":false}
LXR_GATE_SNAPSHOT {"stage":1,"gate":7,"target":8268104,"target_status":7,"destination":8268104,"temporary_source":0,"compiled_prewrites":4,"rc":2,"initial":1,"final":0,"full":0}
```

**JNI weak clean publication endpoint** — `debug-weak-jni-optimized-none/stdout.jsonl`

```text
{"event":"mutation_final_endpoint","case":"weak-jni","mode":"optimized","first_state":1,"second_state":1,"first_status":2,"second_status":2,"destination":8268104,"target":8268104,"gate_state":23,"counts":[2,1,1,0]}
```

**JNI weak omission order and retirement** — `debug-weak-jni-optimized-jni-weak/stderr.log`

```text
LXR_AUDIT {"pause":1,"event":"stress_gate_armed"}
LXR_GATE_SNAPSHOT {"stage":0,"gate":7,"target":8268192,"target_status":7,"destination":0,"temporary_source":0,"compiled_prewrites":2,"rc":2,"initial":1,"final":0,"full":0}
LXR_WEAK_EXPOSURE {"path":"jni","target":8268192,"gate":7,"target_status":7,"suppressed":true}
LXR_GATE_SNAPSHOT {"stage":1,"gate":7,"target":8268192,"target_status":7,"destination":8268192,"temporary_source":0,"compiled_prewrites":4,"rc":2,"initial":1,"final":0,"full":0}
LXR_AUDIT {"pause":4,"event":"identity_retired","watch":0,"address":8268192,"before":3,"after":0,"first_at_address":true}
```

**Final-only reference endpoint** — `debug-references-interpreted-none/stdout.jsonl`

```text
{"event":"references_final_only_endpoint","rc":1,"initial":1,"final":1,"full":0,"weak_present":false,"soft_present":true,"ordinary_phantom_enqueued":true,"finalized":1,"child_seen":20903}
```

**Nonempty native sanity counts** — `debug-references-interpreted-none/stderr.log`

```text
LXR_AUDIT {"pause":3,"event":"sanity_traversal_scanned","root_slots":0,"root_nodes":29183,"visited_objects":45230,"native_edges":48816}
```

## Corrected issues recorded in the failure ledger

- `AUDIT-GATE-DESCENDANT-DRAIN` (ledger row 46, `fixed_native_validated`): V7 yields outer descendant drain at watched owner. Native conservative SATB clean/omitted pair proves owner scanned and worker parked while source unscanned, target white, then strong publication and source removal.
- `SANITY-EMPTY-LXR-ROOTS` (ledger row 45, `fixed_native_validated`): V7 rescans stopped post-closure strong roots and follows native strong edges. Native cycle visited 45,215 objects. Clean compiled SATB run visited 57,571 objects; paired omission retired the published target and actual sanity rejected that exact address. Earlier empty-root runs remain invalid as sanity evidence.
- `SANITY-NATIVE-SEED113110-FINAL-SWEEP` (ledger row 448, `resolved_native_reproduction`): Header-poison ordering crash fixed and same seed passed in v5. Correction to earlier resolution wording: v5 sanity traversal was empty and was NOT genuine heap-validation evidence. V7 nonempty-sanity-cycle-v7-native same seed subsequently visited45,215 objects, with RC4 Initial1 Final1 Full0. v7 control matrix and seed pilots also validate nonempty sanity.

## Feature status and remaining gap

See the current [feature matrix](feature-matrix-stress-final.json) for feature-by-feature status. The RC-only Java weak/soft/phantom/finalization semantics gap **GAP-REF-001 remains OPEN**; concurrent marking controls and FinalMark behavior do not close it.

At the current nonemergency Final-only reference endpoint, soft references are retained, weak references are cleared, ordinary phantom references are enqueued, and finalization runs. Later explicit Full collections are positive controls for the phantom reference to a finalized object. This does not establish soft-reference clearing under pressure. `Reference.get` itself is interpreted in these fixtures; publication and source clearing use the restricted `single` and `clearSource` array-store methods. General allocation, field stores and calls are outside this compiled subset. The audit gate controls the tested schedule and does not establish arbitrary interleavings.

In the six-RC-pause diagnostic, weak and soft `get()` remained nonnull, the reference queue was empty, and no finalizers ran. This observation does not establish that the RC-only semantics are correct. Closing GAP-REF-001 requires a zero-count retention fixpoint respecting ART's soft, weak, finalizer and phantom ordering, including recursive decrements and late retention before freeing. Coverage must include memory pressure, explicit clear/enqueue, holder death, resurrection and exactly-once finalization, phantom ordering, JNI weak references and cycles.

## Limits

- Correctness evidence is limited to the x86_64 Docker environment, one GC worker, and a nonmoving heap.
- Evacuation and parallel GC workers are required before performance evaluation; any earlier comparison must be labeled explicitly handicapped.
- FinalMark reference discovery enumerates all allocated objects while stopped, an O(heap) pause cost that must be optimized or disclosed.
- No performance conclusion is supported. Phase 2 has not started.

## Required before any performance claim

- Enable and validate evacuation and parallel GC workers, or explicitly label the evaluated LXR configuration as handicapped. Resolve or explicitly constrain any remaining semantic gap, including GAP-REF-001.
- Establish production ART CMC and mark-sweep baselines at equal heap sizes on bare-metal Linux with controlled CPU affinity and frequency. ARM64 remains unvalidated; this work only establishes the x86_64 container path.
- Widen the compiled subset to allocation, field stores and calls. Measure allocation-heavy churn, linked structures, eviction caches and a real suite with GC inside the timed region, across the requested heap-size sweep.
- Include total wall and CPU time, pause p50/p99/p99.9/max, peak and average RSS, mutator/GC time split, and dynamic fast/slow barrier counts. Account for or remove audit and sanity instrumentation in separately identified performance builds.
- Only then compare compiler/barrier optimizations individually with before/after evidence. This checkpoint supplies correctness evidence and no estimate of a throughput, pause or memory advantage.

## Receipts and ledgers

- Protocol/hypothesis: [protocol.json](protocol.json)
- Native ART build: [build-receipt.json](build-receipt.json)
- Rust release build: [rust-build-receipt-stress-v7.json](rust-build-receipt-stress-v7.json); debug build: [rust-build-receipt-stress-v7-debug.json](rust-build-receipt-stress-v7-debug.json); supplemental tests: [rust-test-receipt-stress-v7.json](rust-test-receipt-stress-v7.json)
- Java fixture receipt: [receipt.json](fixtures-candidate-v5/receipt.json)
- Core tests: [core-cm-test-summary-stress-v7.json](core-cm-test-summary-stress-v7.json)
- Controlled matrix: [summary.json](control-matrix-v7-native/summary.json); evidence validation: [revalidation.json](validator-v4-evidence-check/revalidation.json)
- Legacy compatibility verification: [legacy-v7-verified.json](legacy-v7-verified.json)
- Original stopped campaign protocol and summary: [protocol.json](seed-stress-v7-native/protocol.json), [summary.json](seed-stress-v7-native/summary.json)
- Validator-v6 cycle self-check: [summary.json](validator-v6-cycle-selfcheck-v3/summary.json) (67 checks, 17 corrupted evidence cases)
- Original validator-v5 gate-order self-check: [summary.json](validator-v5-order-selfcheck/summary.json)
- Same-seed clean/omission pair: [summary.json](gate-order-v5-pair-native/summary.json)
- Cycle endpoint investigation: [cycle-endpoint-investigation-v1.json](cycle-endpoint-investigation-v1.json); passing debug/release correction pair: [summary.json](cycle-endpoint-v6-pair-native/summary.json)
- Combined validator-v6 prefix revalidation: [summary.json](partial-v7-revalidation-v6/summary.json); raw record archive: [records.jsonl](partial-v7-revalidation-v6/records.jsonl)
- Unused-seed tail plan, protocol, and summary: [tail-plan-v7-validator-v6.json](tail-plan-v7-validator-v6.json), [protocol.json](seed-tail-v7-v6-native/protocol.json), [summary.json](seed-tail-v7-v6-native/summary.json)
- Middle stopped segment: [summary.json](seed-remainder-v7-v5-native/summary.json); combined v6 prefix revalidation: [summary.json](partial-v7-revalidation-v6/summary.json)
- Combined v3 audit: [summary.json](campaign-combined-audit-v3/summary.json); source/binary and harness-v7 integrity: [integrity-v7-final.json](integrity-v7-final.json); v6 validator dependency guard: [v6-validator-integrity-after-replay.json](v6-validator-integrity-after-replay.json)
- First historical harness-failure raw log: [stderr.log](seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326/stderr.log); second: [stderr.log](seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093/stderr.log) and [stdout.jsonl](seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093/stdout.jsonl)
- Seed manifest: [planned-stress-seeds-v2.json](planned-stress-seeds-v2.json)
- Current feature matrix: [feature-matrix-stress-final.json](feature-matrix-stress-final.json)
- Failure history index: [failure-index-stress-final.json](failure-index-stress-final.json); current historical review: [ledger-history-review-v1.json](ledger-history-review-v1.json); baseline cross-references: [ledger-baseline-crossrefs-v1.json](ledger-baseline-crossrefs-v1.json)
- Current failure ledger: [failures.jsonl](failures.jsonl) (SHA-256 `6361ef1dbf9536fc4cd8cf98400d35a07a3f386f898984cb4abea62a2fcce071`, 22239 rows)
- Baseline failure ledger: [failures.jsonl](<WORKSPACE>/results/lxr-concurrent-7wfxhngl/failures.jsonl) (SHA-256 `3e4e2c02417d67507e6ebafac489c523183856113a5b479aa7cd542b25813ab7`, 70 rows)
