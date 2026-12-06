# Bounded-round harness preparation

Prepared only: no Docker/native execution or build. Baseline artifacts are immutable. Candidate receipt/context examples contain REQUIRED placeholders and cannot select the baseline silently.

## Accepted harnesses and requirements

- Accepted Phase 1 controls: original closeout/run_reuse_fix_controls_v2.py and launch_reuse_controls_v2.py, using original run_stress_case.py + validate_stress_case.py. Exact 48 diagnostic controls: 24 per debug/release profile; clean cases plus intentional compiled-SATB/Java-weak/JNI-weak omission controls. New harness-record/closeout/run_candidate_controls.py preserves the enumeration and fixed seed 835029184671. Copied driver/validator provenance is in harness-origins.json.
- True ungated randomized multimutator stress: original closeout/run_fixture.py + closeout/build-v1/sources/FreeRunningStress.java. Four mutators, one collector, no armed gate, no forced collections; master/derived seeds and worker endpoints retained. Native validator requires nonempty sanity traversal for each completed Final/Full tracing cycle, checks counters, rejects gates/explicit collection, and proves overlap with mutator progress. The copied run_fixture.py is unchanged.
- Diagnostic Rust features: headless_host_trial, headless_concurrent, headless_audit, headless_sanity in both profiles; concurrent native ART/JNI support, audited collection log APIs, and profile-matched wrappers required. run_fixture sets ART_LXR_CONCURRENT_AUDIT=1, ART_LXR_COLLECTION_LOG=1, ART_LXR_AUDIT_MUTATION=none; controls intentionally vary mutation mode. Restricted compiled fixture stores require ART_ARC_COMPILED_OWNERSHIP/FAST_LOG/DEX_CHECKSUM, already set by accepted drivers.
- Measurement release must disable sanity/audit and headless_measurement_detail. Benchmark-v4, fixed MS runtime and helper, and old boot overlay are reused read-only. New LXR metrics helper must match the new ART layout/API.

The original run_pair.py enforces eight-hour release plus two-hour debug together. The new launcher deliberately does not use that pair: requested stress is one **release diagnostic** process with --seconds 7200, outer timeout 7800s. Legacy Java receives profile label pilot because it otherwise requires 28800s for release; this changes only the duration acceptance label. The unchanged fixture still verifies requested elapsed duration, worker operation classes, compiled prewrite activity and unarmed gate; native checker still verifies every completed tracing cycle. This is a two-hour bounded stress result, not eight-hour release acceptance.

## Candidate correctness selection

Fill candidate-selection.example.json into a new selection file. It requires explicit new art_host, output_host, native_receipt_host, collector_profiles_host, and stage. New receipts/profiles must reside under this round directory and reference new artifacts via /round paths. The native ART output stays mounted at /src/out/mmtk-headless-v2; baseline O is /baseline read-only; writable test output is this round's harness-record at /record. Original dex/build fixtures and boot images are mounted read-only.

After root review/authorization:

    python3 launch_correctness.py --selection SELECTION.json --case controls --label LABEL
    python3 launch_correctness.py --selection SELECTION.json --case stress --profile release --seed SEED --controls-summary harness-record/closeout/LABEL/summary.json --label NEW_LABEL

Stress requires stage final_combined and a passed 48-control summary with exactly matching candidate native/profile hashes. It must therefore run on the final combined dirty-owner + metadata candidate. No automatic retry or overwrite; unique labels retain all failures. The controls are diagnostic Phase 1 coverage, **not a new measurement 48-control claim**. Measurement hook limitations remain unchanged.

## Same 120 fresh processes

campaign/planned-order.json retains all old collector/workload/ratio/replicate/seed/order/work fields and exact caps 8.234375/16.46875 MiB (8634368/17268736 bytes), basis 4317184. Only labels change to bounded-round-*. No recalibration to ease the gate.

Fill runtime-context-candidate.example.json with the new LXR ART/output, measurement receipt, and compatible metrics library; leave all MS and global settings unchanged. freeze_reused_campaign.py --candidate-context FILE writes runtime-context-candidate.json and freezes campaign/manifest.json only if absent; source hashes and baseline benchmark receipt hash are retained. run_campaign_pooled_v4.py then uses two owned pools, fresh Python/ART process and unique cleaned ANDROID_DATA per sample, same serial/no-retry behavior. Shared layout adds only /round alias, read-only original benchmark-v4, and read-only stock helper to the prior mounts. Candidate helper/collector files must be new round artifacts. No contexts/receipts are auto-selected.

## Gate supplement

After measurement, summarize_campaign.py produces the standard raw-derived summary. evaluate_rc_gate.py --output FILE separately reads only manifest-selected LXR runs and filters lxr_pause_phases kind=1. It does not edit any run.json or existing raw metric. It reports each successful run's RC count/p50 and pooled cell count/p50 using nearest rank. Minimum RC count is exactly one per successful process; every successful process and each nonempty pooled cell must have p50 strictly below 10 ms. Separately all three 2x cells must be 10/10 complete. Missing evidence cannot pass. Overall go still requires root review of correctness, two-hour stress and remaining protocol gates.

Static checks passed: Python parses; copied accepted checker hashes match; control enumeration totals 48; all 120 ordered sample fields/caps match baseline except new labels. Native tests/builds remain unstarted pending root authorization.
