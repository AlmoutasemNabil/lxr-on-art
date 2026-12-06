# Fresh ABI 10/11 collector integration preparation

Prepared scripts only: no linking, helper compile, Docker runtime, or additional native source changes. Native build attempt v2 is still agent2's responsibility; do not use failed attempt v1. Every launch below must wait for a successful native-incremental-candidate-pre-metadata-v2-receipt.json and no active build/runtime containers. A first native smoke should precede OOM diagnosis.

## After the native receipt exists and root authorizes

From this round directory, create a diagnostic-harness envelope (new file, no overwrite):

    python3 prepare_native_envelope.py --build-receipt native-incremental-candidate-pre-metadata-v2-receipt.json --release-rust-receipt candidate-pre-metadata-release-v1-receipt.json --output native-candidate-pre-metadata-receipt.json

The adapter verifies the completed build's native artifact/source hashes and the matching release archive hash. It checks header ABI 10/restricted ABI 11 and archive upcall size 200/native_owner_kind offset 192. It emits the receipt shape expected by the accepted correctness harness without rewriting the native build receipt.

Link each diagnostic archive separately, using new output directories:

    python3 launch_profile_link.py --native-receipt native-candidate-pre-metadata-receipt.json --rust-receipt candidate-pre-metadata-release-v1-receipt.json --output-dir candidate-diagnostic-pre-metadata-v1/release --purpose diagnostic
    python3 launch_profile_link.py --native-receipt native-candidate-pre-metadata-receipt.json --rust-receipt candidate-pre-metadata-debug-v1-receipt.json --output-dir candidate-diagnostic-pre-metadata-v1/debug --purpose diagnostic
    python3 launch_candidate_helper.py --native-receipt native-candidate-pre-metadata-receipt.json

The linker replays the proven collector linker command with the **fresh cloned output's** response file, replacing only the archive and output. Native artifacts are hash-checked before and after. It never overwrites the native build's default DSO. Per-profile receipts preserve archive, feature, native/source, ABI and metadata-stage provenance. Diagnostic purpose requires audit+sanity+OOM diagnostics; measurement purpose requires exactly headless_host_trial/headless_concurrent with audit/sanity disabled; sanity purpose requires sanity. This same parameterized pair of link scripts is reusable for later final diagnostic/measurement archives with fresh, uniquely named directories.

The helper sources are copied unchanged from the accepted baseline, but build_candidate_helper.py compiles against fresh candidate ART/generated includes and exact Soong smoke compile/link flags. It does not reuse the old LXR helper binary. Stock's original helper remains read-only. A fresh native API/layout change after this compile requires a newly labeled helper build rather than silently retaining it.

Create explicit selections/context after both links and helper compile:

    python3 prepare_candidate_selections.py --native-receipt native-candidate-pre-metadata-receipt.json --profiles candidate-diagnostic-pre-metadata-v1 --stage diagnostic_candidate --selection-output selection-pre-metadata-v1.json --oom-context-output runtime-context-oom-pre-metadata-v1.json

The selection is **pre-metadata diagnostic_candidate**, so final stress is forbidden. A later final_combined selection requires both selected profiles declare metadata_change_applied=true. The native ART envelope may still bind the same ABI-compatible native build whose default Rust DSO was pre-metadata; the selected wrappers/receipts determine the actual final Rust policy. Do not mistake the default DSO's metadata tag for the selected profile's tag.

## OOM capture, explicitly separate from measurement

After root's native smoke and authorization:

    python3 launch_oom_cases.py --context runtime-context-oom-pre-metadata-v1.json --label-prefix oom-pre-metadata-v1

This creates one owned LXR pool and runs churn/list/cache serially with benchmark-v4, exact original 8634368-byte cap, live32768/payload64, one million operations,100000 warmup, and each original LXR2x replicate-0 seed. It uses sample_runner_oom.py, not the measurement runner: audit, sanity, and OOM diagnostics must be enabled, while metadata changes must be unapplied. The ART environment adds LXR_OOM_DIAGNOSTICS=1 and MMTK_COUNT_LIVE_BYTES_IN_GC=true. It retains raw stdout/stderr and hashes/commands, uses fresh Python/ART plus cleaned ANDROID_DATA per case, and never produces performance metrics.

A diagnosed failure must have Java OOM plus preallocated logging setup and pass validate_oom_evidence.py STDERR --output RUN/oom-evidence.json. The validator supplied by agent2 correlates original sequence/TID/rounded allocation bytes, exact native class/descriptor, heap and metadata/space counters, and native PCs. Results are captured_oom or completed_without_oom, never performance passed. Missing evidence/unexpected process failures stop without retry. No exact failure allocation/liveness claim should be made beyond the correlated evidence; previous-GC live counters can lag or be partial.

## Correctness and final measurement integration

launch_correctness.py now additionally supports --case soft --profile debug|release --seed SEED using the accepted SoftBeforeOom fixture. Soft is one separate regression, not part of the exact48 controls, and has no final-stage stress prerequisite. Final requested stress remains release diagnostic7200s with a matching48-control summary and final_combined selection. Pre-metadata archives must not be used for that final stress.

The prepared campaign still preserves all120 old samples, order/seeds/work and exact 8.234375/16.46875MiB caps, with unchanged MS baseline and failure retention. No recalibration is performed. Measurement sanity/audit enforcement remains unchanged; diagnostic OOM records have distinct labels and are outside its manifest. RC-only p50 remains a separate result supplement and does not rewrite raw metrics. No measurement48-control claim is added.

Integration hazards: never link new ABI archives against old ART; never bypass native-build completion or reuse failed receipts. Both debug and release archives are ABI200/offset192 and currently share source_manifest_sha256. Receipt paths for new artifacts must be /round-visible; wrappers select DSO SONAME via LD_LIBRARY_PATH. Reusing the same native build for later Rust-only metadata policy changes is valid only while native API/source/layout remains unchanged. Fresh JNI helper and boot-image compatibility still need runtime smoke; no compile/link/runtime success is claimed by this preparation.
