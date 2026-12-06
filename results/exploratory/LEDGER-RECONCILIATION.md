# Ledger reconciliation

The recovered stress-v7 ledger contains **22,240 rows**. Its source SHA-256 is `2cbe4e63bb95f53525dd543d0883f8395549be44ea6db3dbe23936e5355b1289`. Source ledgers are preserved; the companion JSON records each reclassification with its original fields and one-based source line.

## Independently recounted archive ledger

| Category | Original | Updated |
|---|---:|---:|
| agent_execution | 1 | 1 |
| artifact_packaging | 1 | 1 |
| build_harness | 1 | 1 |
| correctness_coverage | 1 | 1 |
| execution | 19 | 21 |
| fixture_defect | 1 | 1 |
| historical_failure_classification | 20 | 20 |
| infrastructure | 5 | 5 |
| inspection_race | 1 | 1 |
| intentional_marking_omission | 22,069 | 22,069 |
| native_collector_correctness | 2 | 3 |
| offline_validator_mutation | 8 | 8 |
| offline_validator_selfcheck | 62 | 62 |
| open_correctness_gap | 1 | 1 |
| read_only_lookup | 1 | 1 |
| report_review | 4 | 4 |
| review_correction | 5 | 5 |
| review_defect | 1 | 1 |
| sanity-coverage | 1 | 1 |
| seeded_concurrent_correctness | 8 | 8 |
| setup | 1 | 1 |
| source-preflight | 1 | 1 |
| source_lookup | 4 | 4 |
| source_review | 1 | 1 |
| test_coverage | 1 | 1 |
| test_harness | 1 | 3 |
| test_instrumentation | 1 | 2 |
| test_validator | 7 | 7 |
| test_validity | 1 | 2 |
| tool_dispatch | 1 | 1 |
| uncategorized | 7 | 0 |
| validation | 1 | 1 |
| validator_coverage | 1 | 1 |

**22,240 = 22,069 collector controls + 70 offline-validator controls + 101 non-controls.** The 70 offline-validator controls are 62 `offline_validator_selfcheck` plus 8 `offline_validator_mutation`. Collector controls are `intentional_marking_omission`. All seven missing-category records are non-controls, so their reclassification changes category totals without changing that partition. There are no uncategorized records after applying the mapping.

## Seven classifications

| Source line | ID | New category | Reason |
|---:|---|---|---|
| 19 | STRESS-INCREMENTAL-001 | execution | Records completed execution and distinguishes interrupted or stalled runs from passes. |
| 24 | SANITY-NATIVE-SEED113110-FINAL-SWEEP | native_collector_correctness | Documents a native reproduction and ordering fix in final-mark sanity traversal, with regression behavior. |
| 27 | CONTROL-SETUP-SEED113200-FULL | test_harness | Controlled fixture setup selects emergency Full before marking; no marking mutation ran. |
| 33 | CONTROL-SETUP-SEED113200-FULL | test_harness | Follow-up falsifies the fixture setup drain hypothesis; controlled setup still selects Full before Initial and no mutation executes. |
| 34 | RUN-policy-profile-isolation-v1 | execution | Driver import path prevented ART execution; corrected driver subsequently ran the diagnostic processes. |
| 38 | SANITY-EMPTY-LXR-ROOTS | test_validity | Earlier sanity completion logs could represent zero visited objects, invalidating their claimed nonempty sanity evidence. |
| 42 | AUDIT-GATE-DESCENDANT-DRAIN | test_instrumentation | Audit-only gate instrumentation used stale drain state; a descendant-trace break fixes the observation gate. |

## Separate older ledger

The older `lxr-concurrent-phase1/evidence/failures.jsonl` is a separate **70-row non-control ledger**, not the 70 offline-validator controls embedded in stress-v7. Its SHA-256 is `3e4e2c02417d67507e6ebafac489c523183856113a5b479aa7cd542b25813ab7`. Its independently recounted category totals are included in the companion JSON.

## Later totals: reverified after drive reconnection

The reconnected current ledger was recounted at 22,367 rows: 22,227 planned controls and 140 other rows. The 127-row closeout increment therefore reconciles with its previously reported 88 controls and 39 other rows.

- Closeout increment: **127 = 88 planned controls + 39 non-controls**.
- Later current ledger: **22,367 = 22,227 controls + 140 non-controls** (22,240 + 127; 22,139 + 88 controls; 101 + 39 non-controls).
- Across the separate older baseline plus later current ledger: **22,437 = 22,227 controls + 210 non-controls** (70 + 22,367; 70 + 140 non-controls).

The current ledger totals were reverified after reconnection; these remain journal/history rows, not unique bug counts.
