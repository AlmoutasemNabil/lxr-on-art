# Closeout issue-ledger addendum

The accepted first 22,240 rows remain frozen in ledger-non-control-table.md. This addendum covers the 127 subsequent journal rows at capture: 39 non-control rows and 88 planned controls. Rows are status/history entries, not distinct bugs. A fixed issue does not turn its original failed run into a pass.

| Category | Recorded status | Rows |
|---|---|---:|
| agent_execution | covered_by_root_and_second_reviewer | 1 |
| collector_correctness | fixed_scoped_long_stress_passed | 9 |
| collector_correctness | investigating | 1 |
| collector_correctness | open | 1 |
| design_limitation | documented_design_limitation | 1 |
| execution | open | 5 |
| native_build | fixed_build_passed | 2 |
| native_build | fixed_pending_rebuild | 1 |
| native_build | open | 1 |
| native_collector_correctness | fix_prepared_unvalidated | 1 |
| reference_policy | documented_design_limitation | 1 |
| regression | open | 1 |
| report_generation | fixed_report_only | 1 |
| report_generation | fixed_rerun | 1 |
| runner_configuration | fixed_native_rerun_passed | 2 |
| soft_before_oom | open | 1 |
| test_harness | fixed_native_rerun_passed | 1 |
| test_instrumentation | fixed_pending_rebuild | 1 |
| test_instrumentation | fixed_rerun_passed | 3 |
| ungated_stress | open | 4 |

## Latest recorded state by issue ID

| ID | Latest status | Latest row | Detail |
|---|---|---:|---|
| CLOSEOUT-AGENT-REVIEW-001 | covered_by_root_and_second_reviewer | 22251 | One helper turn was refused by its provider as possible cybersecurity risk while reviewing ordinary Java GC correctness. No source changes from that turn. Root and another small reviewer completed the code review. |
| CLOSEOUT-ALLOCATOR-VO-REUSE | fixed_scoped_long_stress_passed | 22365 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-CONTROLS-V1 | fixed_native_rerun_passed | 22276 | Missing driver_sha256 context field fixed; reference-fix-controls-v2 completed all 48 cases (26 clean, 22 expected omissions). |
| CLOSEOUT-KEPT-REFERENT-LEASE | fixed_scoped_long_stress_passed | 22361 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-LAUNCH-free-debug-fix-v2-pilot | fixed_scoped_long_stress_passed | 22364 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-LAUNCH-free-debug-pilot-v1 | fixed_scoped_long_stress_passed | 22358 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-LAUNCH-free-debug-pilot-v1-r2 | fixed_scoped_long_stress_passed | 22360 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-LAUNCH-free-release-reuse-v1-pilot | fixed_rerun_passed | 22355 | The old run remains failed due to malformed concurrent diagnostic logging. Core reuse v2 emits complete buffered records; unchanged checker accepted both rerun pilots and48 existing controls. Long-duration validation now running. |
| CLOSEOUT-LAUNCH-soft-debug-v1 | fixed_native_rerun_passed | 22245 | Soft fixture launch erroneously combined Xint with JIT enabled without the restricted compiler gate. VM rejected options before executing Java. Soft case now disables JIT; same build-v1 soft-debug-v2 passed. Native binaries unchanged. |
| CLOSEOUT-NATIVE-FIX-BUILD-V1 | fixed_build_passed | 22353 | This original failure row inherited the literal V1 ID from the build driver, but the failed build was native fix v2 attempt1 (missing lock annotation). v1 build succeeded. v2 rebuild passed; raw failed attempt is preserved. |
| CLOSEOUT-NATIVE-FIX-BUILD-V2 | fixed_build_passed | 22279 | Mutator-lock annotation and exclusive-lock assertion fixed; corrected native-fix-v2 build completed successfully. Runtime validation follows. |
| CLOSEOUT-NATIVE-free-debug-fix-v2-pilot | fixed_scoped_long_stress_passed | 22363 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-NATIVE-free-debug-pilot-v1 | fixed_scoped_long_stress_passed | 22357 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-NATIVE-free-debug-pilot-v1-r2 | fixed_scoped_long_stress_passed | 22359 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| CLOSEOUT-NATIVE-free-release-reuse-v1-pilot | fixed_rerun_passed | 22354 | The old run remains failed due to malformed concurrent diagnostic logging. Core reuse v2 emits complete buffered records; unchanged checker accepted both rerun pilots and48 existing controls. Long-duration validation now running. |
| CLOSEOUT-NATIVE-soft-debug-v1 | fixed_native_rerun_passed | 22244 | Soft fixture launch erroneously combined Xint with JIT enabled without the restricted compiler gate. VM rejected options before executing Java. Soft case now disables JIT; same build-v1 soft-debug-v2 passed. Native binaries unchanged. |
| CLOSEOUT-REPORT-ADDENDUM-CWD | fixed_rerun | 22366 | Close-out reports were written successfully; following addendum command used a relative path from the wrong working directory and did not run. Reinvoked by absolute path. No native results changed. |
| CLOSEOUT-REPORT-STALE-STATUS | fixed_report_only | 22367 | Final report review found inherited feature-matrix status/scope still called GAP-REF-001 open and ACTIVE-STATE retained an old debug-only progress note. Updated to scoped Phase1 closure, documented reference limitation and Phase2 target requirement. CORRECTIONS long-run prerequisite paragraph updated after both runs passed. Original native logs/outcomes unchanged. |
| CLOSEOUT-REUSE-LOG-INTERLEAVING | fixed_rerun_passed | 22356 | The old run remains failed due to malformed concurrent diagnostic logging. Core reuse v2 emits complete buffered records; unchanged checker accepted both rerun pilots and48 existing controls. Long-duration validation now running. |
| CLOSEOUT-SYSTEM-WEAK-LEASE | fixed_scoped_long_stress_passed | 22362 | Original failure/source finding remains preserved. Corrected native reference v2 + core reuse v2 passed both required long runs (8h release,2h debug), all48 existing control outcomes and soft-before-OOME in both profiles. Validation is limited to the documented one-worker nonmoving configuration. |
| GAP-REF-001 | documented_design_limitation | 22285 | RC defers reference processing to Final/Full. Requested single soft-before-OOME fixture passed both corrected native v2 debug/release profiles; no RC-time reference processing added. |

All included original records and their ledger row numbers are in ledger-closeout-addendum.json. The accepted-prefix table separately includes every one of its 101 non-control rows and the older 70-row baseline.
