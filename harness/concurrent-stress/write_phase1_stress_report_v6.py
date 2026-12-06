#!/usr/bin/env python3
"""Write the v6 Phase 1 stress checkpoint only after the v3 combined audit passes.

This generator is intentionally not run during campaign execution. It refuses to
write a report unless both revalidated prefixes and the unused seed tail jointly
cover all 48 manifest groups and the v3 combined audit validates every outcome.
"""
import hashlib
import json
from pathlib import Path

O = Path(__file__).resolve().parent
OUT = O / "REPORT-STRESS.md"
BULK = O / "seed-stress-v7-native"
MIDDLE = O / "seed-remainder-v7-v5-native"
TAIL = O / "seed-tail-v7-v6-native"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(ok, message):
    if not ok:
        raise SystemExit("Refusing to write REPORT-STRESS.md: " + message)


def raw_events(run_name, filename, predicates):
    path = O / "control-matrix-v7-native" / run_name / filename
    require(path.is_file(), "missing control excerpt source " + str(path))
    lines = path.read_text(errors="replace").splitlines()
    selected = []
    for predicate in predicates:
        index = next((i for i, line in enumerate(lines) if predicate(line)), None)
        if index is None:
            raise SystemExit("Refusing to write REPORT-STRESS.md: required raw event absent in " + str(path))
        selected.append((index, lines[index]))
    # Keep source-file ordering when excerpts come from one raw stream.
    return [line for _, line in sorted(set(selected))]


def link(path, label=None):
    p = Path(path)
    try:
        rel = p.resolve().relative_to(O.resolve())
        target = rel.as_posix()
    except ValueError:
        target = p.as_posix()
    return f"[{label or p.name}]({target})"


def control_excerpts():
    # Raw excerpts preserve the event order within each selected control log.
    def has(fragment):
        return lambda line: fragment in line

    return [
        ("Compiled SATB clean ordering", "debug-satb-conservative-none", "stderr.log", [
            has('"event":"stress_gate_armed"'), has('LXR_GATE_SNAPSHOT {"stage":0'),
            has('"event":"stress_owner_scanned"'), has('"event":"stress_worker_parked"'),
            has('"event":"compiled_store_old_value_observed"'),
            has('LXR_GATE_SNAPSHOT {"stage":1'), has('"event":"stress_gate_released"')]),
        ("Compiled SATB clean endpoint", "debug-satb-conservative-none", "stdout.jsonl", [
            lambda x: '"event":"mutation_final_endpoint"' in x and '"case":"satb"' in x]),
        ("Compiled SATB omission and sanity failure", "debug-satb-conservative-compiled-satb", "stderr.log", [
            has('LXR_GATE_SNAPSHOT {"stage":0'), has('"event":"compiled_store_old_value_observed"'),
            has('"event":"compiled_store_old_value_selected"'), has('LXR_GATE_SNAPSHOT {"stage":1'),
            has('"event":"compiled_satb_packet_suppressed"'),
            lambda x: '"event":"identity_retired"' in x and '"watch":0' in x,
            has('VMObjectModel::is_object_sane(object) returned false.')]),
        ("Java weak clean exposure order", "debug-weak-java-optimized-none", "stderr.log", [
            has('"event":"stress_gate_armed"'), has('LXR_GATE_SNAPSHOT {"stage":0'),
            has('LXR_WEAK_EXPOSURE {"path":"java"'), has('"suppressed":false'),
            has('LXR_GATE_SNAPSHOT {"stage":1')]),
        ("Java weak clean publication endpoint", "debug-weak-java-optimized-none", "stdout.jsonl", [
            lambda x: '"event":"mutation_final_endpoint"' in x and '"case":"weak-java"' in x]),
        ("Java weak omission order and retirement", "debug-weak-java-optimized-java-weak", "stderr.log", [
            has('"event":"stress_gate_armed"'), has('LXR_GATE_SNAPSHOT {"stage":0'),
            has('LXR_WEAK_EXPOSURE {"path":"java"'), has('"suppressed":true'),
            has('LXR_GATE_SNAPSHOT {"stage":1'),
            lambda x: '"event":"identity_retired"' in x and '"watch":0' in x]),
        ("JNI weak clean exposure order", "debug-weak-jni-optimized-none", "stderr.log", [
            has('"event":"stress_gate_armed"'), has('LXR_GATE_SNAPSHOT {"stage":0'),
            has('LXR_WEAK_EXPOSURE {"path":"jni"'), has('"suppressed":false'),
            has('LXR_GATE_SNAPSHOT {"stage":1')]),
        ("JNI weak clean publication endpoint", "debug-weak-jni-optimized-none", "stdout.jsonl", [
            lambda x: '"event":"mutation_final_endpoint"' in x and '"case":"weak-jni"' in x]),
        ("JNI weak omission order and retirement", "debug-weak-jni-optimized-jni-weak", "stderr.log", [
            has('"event":"stress_gate_armed"'), has('LXR_GATE_SNAPSHOT {"stage":0'),
            has('LXR_WEAK_EXPOSURE {"path":"jni"'), has('"suppressed":true'),
            has('LXR_GATE_SNAPSHOT {"stage":1'),
            lambda x: '"event":"identity_retired"' in x and '"watch":0' in x]),
        ("Final-only reference endpoint", "debug-references-interpreted-none", "stdout.jsonl", [
            has('"event":"references_final_only_endpoint"')]),
        ("Nonempty native sanity counts", "debug-references-interpreted-none", "stderr.log", [
            has('"event":"sanity_traversal_scanned"')]),
    ]


def cycle_endpoint_excerpts(investigation):
    run_ref = investigation.get("known_failure")
    require(isinstance(run_ref, str) and run_ref.startswith("seed-remainder-v7-v5-native/"),
            "cycle endpoint investigation does not identify the retained middle-segment run")
    run_dir = O / run_ref
    stdout_path = run_dir / "stdout.jsonl"
    stderr_path = run_dir / "stderr.log"
    run_path = run_dir / "run.json"
    for path in (stdout_path, stderr_path, run_path):
        require(path.is_file(), "missing cycle endpoint source " + str(path))
    raw_run = read_json(run_path)
    observed = investigation.get("observed", {})
    require(raw_run.get("exit_code") == observed.get("native_exit") == 0,
            "retained cycle endpoint run did not exit successfully")
    require(observed.get("java_endpoint_counts") == [4, 2, 1, 0]
            and observed.get("final_native_counts") == [4, 2, 2, 0]
            and observed.get("retirement_pause") == 6
            and observed.get("sanity_visited") == [45215, 45210],
            "cycle endpoint investigation values changed")

    java_lines = stdout_path.read_text(errors="replace").splitlines()
    java_index = next((i for i, line in enumerate(java_lines)
                       if '"event":"cycle_final_endpoint"' in line), None)
    require(java_index is not None, "Java cycle endpoint event is missing")
    java_record = json.loads(java_lines[java_index])
    require(java_record.get("counts") == observed["java_endpoint_counts"],
            "Java endpoint raw event differs from investigation")

    native_lines = stderr_path.read_text(errors="replace").splitlines()
    predicates = [
        lambda x: '"pause":5,"event":"pause_selected","kind":"InitialMark"' in x,
        lambda x: 'LXR_COLLECTION {"RefCount":4,"Initial":1,"Final":0,"Full":0}' in x,
        lambda x: '"pause":6,"event":"pause_selected","kind":"FinalMark"' in x,
        lambda x: '"pause":6,"event":"identity_retired","watch":0' in x,
        lambda x: '"pause":6,"event":"identity_retired","watch":1' in x,
        lambda x: '"pause":6,"event":"sanity_traversal_scanned"' in x,
        lambda x: 'LXR_COLLECTION {"RefCount":4,"Initial":1,"Final":1,"Full":0}' in x,
        lambda x: '"pause":7,"event":"pause_selected","kind":"InitialMark"' in x,
        lambda x: 'LXR_COLLECTION {"RefCount":4,"Initial":2,"Final":1,"Full":0}' in x,
        lambda x: '"pause":8,"event":"pause_selected","kind":"FinalMark"' in x,
        lambda x: '"pause":8,"event":"sanity_traversal_scanned"' in x,
        lambda x: 'LXR_COLLECTION {"RefCount":4,"Initial":2,"Final":2,"Full":0}' in x,
    ]
    indices = []
    for predicate in predicates:
        index = next((i for i, line in enumerate(native_lines) if predicate(line)), None)
        require(index is not None, "required ordered native endpoint event is missing")
        indices.append(index)
    require(indices == sorted(indices), "native Initial/Final/retirement/sanity evidence is out of order")
    selected = "\n".join(native_lines[i] for i in indices)
    return (run_ref, stdout_path, stderr_path,
            java_lines[java_index], selected)


def main():
    require(not OUT.exists(), "target report already exists; preserve it for review")

    protocol_path = O / "protocol.json"
    build_path = O / "build-receipt.json"
    rust_release_path = O / "rust-build-receipt-stress-v7.json"
    rust_debug_path = O / "rust-build-receipt-stress-v7-debug.json"
    rust_test_path = O / "rust-test-receipt-stress-v7.json"
    java_receipt_path = O / "fixtures-candidate-v5" / "receipt.json"
    core_path = O / "core-cm-test-summary-stress-v7.json"
    control_path = O / "control-matrix-v7-native" / "summary.json"
    control_validation_path = O / "validator-v4-evidence-check" / "revalidation.json"
    legacy_path = O / "legacy-v7-verified.json"
    feature_path = O / "feature-matrix-stress-final.json"
    revalidation_path = O / "partial-v7-revalidation-v6" / "summary.json"
    revalidation_records_path = O / "partial-v7-revalidation-v6" / "records.jsonl"
    tail_plan_path = O / "tail-plan-v7-validator-v6.json"
    tail_protocol_path = TAIL / "protocol.json"
    tail_summary_path = TAIL / "summary.json"
    final_audit_path = O / "campaign-combined-audit-v3" / "summary.json"
    final_integrity_path = O / "integrity-v7-final.json"
    validator_integrity_path = O / "v6-validator-integrity-after-replay.json"
    harness_dir = O / "harness-candidate-v7"
    active_validator_path = O / "validate_stress_case.py"
    active_tail_driver_path = O / "run_seed_tail_v7_v6.py"
    selfcheck_path = O / "validator-v6-cycle-selfcheck-v3" / "summary.json"
    endpoint_investigation_path = O / "cycle-endpoint-investigation-v1.json"
    endpoint_pair_path = O / "cycle-endpoint-v6-pair-native" / "summary.json"
    ledger_path = O / "failures.jsonl"
    baseline_ledger_path = O.parent / "lxr-concurrent-7wfxhngl" / "failures.jsonl"
    manifest_path = O / "planned-stress-seeds-v2.json"
    campaign_protocol_path = BULK / "protocol.json"
    bulk_summary_path = BULK / "summary.json"
    middle_summary_path = MIDDLE / "summary.json"
    for p in (protocol_path, build_path, rust_release_path, rust_debug_path,
              rust_test_path, java_receipt_path, core_path, control_path,
              control_validation_path, legacy_path, feature_path, ledger_path,
              manifest_path, campaign_protocol_path, bulk_summary_path,
              revalidation_path, tail_protocol_path, tail_summary_path,
              revalidation_records_path, tail_plan_path, middle_summary_path,
              final_audit_path, final_integrity_path, validator_integrity_path, active_validator_path,
              active_tail_driver_path, harness_dir / "run_stress_case.py",
              harness_dir / "run_seed_tail_v7_v6.py", selfcheck_path,
              endpoint_investigation_path, endpoint_pair_path):
        require(p.is_file(), "missing required receipt " + str(p))

    protocol = read_json(protocol_path)
    build = read_json(build_path)
    rust_release = read_json(rust_release_path)
    rust_debug = read_json(rust_debug_path)
    rust_tests = read_json(rust_test_path)
    java_receipt = read_json(java_receipt_path)
    core = read_json(core_path)
    control = read_json(control_path)
    control_validation = read_json(control_validation_path)
    legacy = read_json(legacy_path)
    feature = read_json(feature_path)
    manifest = read_json(manifest_path)
    campaign_protocol = read_json(campaign_protocol_path)
    bulk = read_json(bulk_summary_path)
    revalidation = read_json(revalidation_path)
    tail_protocol = read_json(tail_protocol_path)
    tail = read_json(tail_summary_path)
    final_audit = read_json(final_audit_path)
    final_integrity = read_json(final_integrity_path)
    validator_integrity = read_json(validator_integrity_path)
    harness_manifest = read_json(harness_dir / "manifest.json")
    selfcheck = read_json(selfcheck_path)
    require(selfcheck.get("status") == "passed"
            and selfcheck.get("checks") == 67
            and selfcheck.get("controls") == 48
            and selfcheck.get("intentional_invalid_evidence") == 17
            and len(selfcheck.get("results", [])) == selfcheck.get("checks")
            and all(row.get("passed") is True for row in selfcheck["results"])
            and not selfcheck.get("unexpected"),
            "validator-v6 cycle selfchecks are incomplete")
    gate_selfcheck = read_json(O / "validator-v5-order-selfcheck/summary.json")
    require(gate_selfcheck.get("status") == "passed" and gate_selfcheck.get("checks") == 67
            and all(row.get("passed") is True for row in gate_selfcheck["results"]),
            "earlier gate-order selfchecks are incomplete")
    diagnostic_pair = read_json(O / "gate-order-v5-pair-native/summary.json")
    require(diagnostic_pair.get("status") == "passed" and diagnostic_pair.get("completed") == 2
            and [(r["mutation"], r["status"]) for r in diagnostic_pair.get("results", [])]
            == [("none", "passed"), ("jni-weak", "expected_premature_reclamation")],
            "explicit original-seed clean/omission pair is incomplete")
    endpoint_pair = read_json(endpoint_pair_path)
    require(endpoint_pair.get("status") == "passed" and endpoint_pair.get("expected") == 2
            and endpoint_pair.get("completed") == 2
            and {r.get("variant") for r in endpoint_pair.get("results", [])} == {"debug", "release"}
            and all(r.get("status") == "passed" for r in endpoint_pair.get("results", [])),
            "cycle-endpoint correction pair has not passed in debug and release")
    endpoint_investigation = read_json(endpoint_investigation_path)
    endpoint_run_ref, endpoint_stdout_path, endpoint_stderr_path, java_endpoint_line, native_endpoint_excerpt = \
        cycle_endpoint_excerpts(endpoint_investigation)

    require(final_audit.get('status') == 'passed_with_documented_validator_correction'
            and final_audit.get('records') == final_audit.get('completed') == final_audit.get('expected') == 48000
            and final_audit.get('validated_outcomes') == 48000
            and final_audit.get('clean') == final_audit.get('clean_passes') == 26000
            and final_audit.get('detected_omissions') == 22000
            and final_audit.get('original_harness_failures') == 2
            and final_audit.get('collector_correctness_failures') == 0,
            'combined audit does not validate the documented 48,000 outcomes')
    require(final_integrity.get('status') == 'passed'
            and final_integrity.get('native_receipt_sha256') == sha256(build_path),
            'final source/binary identity verification is incomplete')

    # Preserve both stopped runs as history, then require the combined offline
    # v6 revalidation and exact unused-seed tail to pass independently.
    require(bulk.get("status") == "failed_partial" and bulk.get("expected") == 48000
            and bulk.get("completed") == 25380 and bulk.get("matched_expected") == 25379,
            "original campaign history no longer matches the stopped 25,380-row run")
    require(bulk.get("expected") == 48000 and bulk.get("completed") == 25380
            and bulk.get("matched_expected") == 25379,
            "original prefix history changed")
    middle = read_json(middle_summary_path)
    require(middle.get("status") == "failed_partial" and middle.get("expected") == 22620
            and middle.get("completed") == 8513 and middle.get("matched_expected") == 8512,
            "second prefix history does not match the stopped 8,513-row run")
    require(revalidation.get("status") == "passed"
            and revalidation.get("records") == 33893
            and revalidation.get("validated_clean") == 18360
            and revalidation.get("detected_omissions") == 15533
            and revalidation.get("original_validator_failures") == 2
            and revalidation.get("reclassified_instrumentation_failures") == 2,
            "partial-v7 combined prefix revalidation is incomplete or changed")
    require(revalidation.get("records_sha256") == sha256(revalidation_records_path),
            "combined prefix revalidation record archive hash mismatch")
    revalidation_results = revalidation.get("original_results_sha256", {})
    require(set(revalidation_results) == {BULK.name, MIDDLE.name}
            and revalidation_results[BULK.name] == sha256(BULK / "results.jsonl")
            and revalidation_results[MIDDLE.name] == sha256(MIDDLE / "results.jsonl"),
            "combined prefix revalidation input result hashes mismatch")
    failed_prefix_runs = []
    for campaign in (BULK, MIDDLE):
        with (campaign / "results.jsonl").open() as stream:
            for line in stream:
                if line.strip():
                    result = json.loads(line)
                    if result.get("status") == "failed":
                        failed_prefix_runs.append(result.get("run"))
    require(set(failed_prefix_runs) == {
        "seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326",
        "seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093",
    } and len(failed_prefix_runs) == 2,
        "prefix raw results do not contain exactly the two diagnosed validator failures")
    tail_plan = read_json(tail_plan_path)
    require(tail_plan.get("groups") == 48 and tail_plan.get("remaining") == 14107
            and tail_plan.get("completed_prefix") == 33893
            and tail_plan.get("revalidation_summary_sha256") == sha256(revalidation_path),
            "v6 tail plan does not match the prefix revalidation")
    require(tail.get("status") == "passed" and tail.get("scope") == "tail_only"
            and tail.get("expected") == tail.get("completed") == tail.get("matched_expected") == 14107
            and tail.get("completed_prefix_rows") == 33893,
            "unused seed tail is not fully passed")
    require(tail.get("tail_plan_sha256") == sha256(tail_plan_path)
            and tail_protocol.get("tail_plan_sha256") == sha256(tail_plan_path),
            "tail protocol or summary does not bind the frozen v6 plan")
    require(revalidation.get("native_receipt_sha256") == sha256(build_path)
            and revalidation.get("java_receipt_sha256") == sha256(java_receipt_path)
            and revalidation.get("validator_sha256") == sha256(active_validator_path)
            and tail.get("revalidation_summary_sha256") == sha256(revalidation_path)
            and tail.get("validator_sha256") == sha256(active_validator_path)
            and tail.get("native_receipt_sha256") == sha256(build_path)
            and tail.get("java_receipt_sha256") == sha256(java_receipt_path),
            "prefixes, tail, and active validator v6 identities do not match")
    require(tail_protocol.get("candidate", {}).get("driver_sha256")
            == sha256(harness_dir / "run_stress_case.py")
            and sha256(active_tail_driver_path)
            == sha256(harness_dir / "run_seed_tail_v7_v6.py"),
            "active harness v7 does not match the tail execution record")
    require(final_integrity.get("harness") == "harness-candidate-v7"
            and final_integrity.get("frozen_harness_matches") is True
            and final_integrity.get("source_snapshot_matches") is True
            and final_integrity.get("tracked_art_matches_tree") is True
            and final_integrity.get("native_artifact_hashes_match") is True
            and final_integrity.get("debug_collector_hash_matches") is True,
            "final integrity does not verify the active provenance-only v7 harness and source/binary identity")
    require(validator_integrity.get("status") == "passed",
            "v6 validator dependency start/end/current/frozen integrity guard has not passed")
    validator_module_names = (
        "validate_stress_case.py", "validate_stress_case_v6.py",
        "validate_cm_cycle_v6.py", "cm_reference_validator.py",
    )
    active_validator_modules = {name: sha256(O / name) for name in validator_module_names}
    frozen_validator_modules = {name: harness_manifest.get(name) for name in validator_module_names}
    require(all(value is not None for value in frozen_validator_modules.values())
            and active_validator_modules == frozen_validator_modules
            and tail_protocol.get("validator_modules_sha256") == active_validator_modules
            and tail.get("validator_modules_sha256") == active_validator_modules
            and validator_integrity.get("validator_modules_sha256") == active_validator_modules
            and final_audit.get("validator_modules_sha256") == active_validator_modules
            and revalidation.get("validator_sha256") == active_validator_modules["validate_stress_case.py"]
            and revalidation.get("cycle_validator_sha256") == active_validator_modules["validate_cm_cycle_v6.py"],
            "active, campaign-start, campaign-end and frozen validator modules differ")
    require(harness_manifest.get("validate_stress_case.py") == sha256(active_validator_path)
            and harness_manifest.get("run_stress_case.py") == sha256(harness_dir / "run_stress_case.py")
            and harness_manifest.get("run_seed_tail_v7_v6.py") == sha256(active_tail_driver_path)
            and sha256(active_tail_driver_path) == sha256(harness_dir / "run_seed_tail_v7_v6.py"),
            "active validator or tail driver differs from frozen harness-v7 manifest")
    require(manifest.get("groups") == 48 and manifest.get("total_planned") == 48000,
            "seed manifest is not the 48 x 1,000 plan")
    require(campaign_protocol.get("minimum_per_group") == 1000,
            "campaign protocol does not record 1,000 trials per group")
    planned_groups = {}
    planned_status = {}
    for row in manifest.get("rows", []):
        key = "/".join((row["case"], row["mode"], row["variant"], row["mutation"]))
        planned_groups[key] = planned_groups.get(key, 0) + 1
        planned_status[key] = row["expected_status"]
    require(len(planned_groups) == 48 and all(count == 1000 for count in planned_groups.values()),
            "seed manifest does not contain 1,000 entries in each of 48 groups")
    require(bulk.get("manifest_sha256") == sha256(manifest_path)
            and bulk.get("manifest_sha256") == campaign_protocol.get("manifest_sha256"),
            "original campaign manifest hash differs from the frozen seed manifest")
    require(tail.get("original_manifest_sha256") == sha256(manifest_path)
            and tail_protocol.get("original_manifest_sha256") == sha256(manifest_path),
            "tail does not identify the original frozen manifest")
    require(bulk.get("native_receipt_sha256") == sha256(build_path)
            and bulk.get("java_receipt_sha256") == sha256(java_receipt_path)
            and tail.get("native_receipt_sha256") == sha256(build_path)
            and tail.get("java_receipt_sha256") == sha256(java_receipt_path),
            "campaign native or Java candidate identity changed")
    campaign_candidate = campaign_protocol.get("candidate", {})
    require(campaign_candidate.get("native", {}).get("rust_source_manifest_sha256")
            == build.get("rust_source_manifest_sha256"),
            "campaign embeds a different Rust source manifest than the ART receipt")
    require(campaign_candidate.get("java", {}).get("dex_sha256") == java_receipt.get("dex_sha256"),
            "campaign DEX hash differs from the candidate-v5 Java receipt")

    require(final_audit.get("manifest_sha256") == sha256(manifest_path)
            and final_audit.get("native_receipt_sha256") == sha256(build_path)
            and final_audit.get("java_receipt_sha256") == sha256(java_receipt_path)
            and final_audit.get("validator_sha256") == sha256(active_validator_path),
            "combined audit hashes do not match active campaign inputs")
    groups = final_audit.get("groups", {})
    require(len(groups) == 48, "combined audit does not contain exactly 48 groups")
    require(set(planned_groups) == set(groups),
            "combined audit group keys differ from the frozen seed manifest")
    parsed = {}
    aggregate = {}
    for key, source_group in groups.items():
        parts = key.split("/")
        require(len(parts) == 4, "unexpected combined-audit group key " + key)
        case, mode, variant, mutation = parts
        require(source_group.get("planned") == source_group.get("completed")
                == source_group.get("validated_outcomes") == 1000,
                "combined-audit group is not validated at 1,000 outcomes: " + key)
        collector_failures = source_group.get("collector_failures", 0)
        original_harness_failures = source_group.get("original_harness_failures", 0)
        require(collector_failures == 0, "collector correctness failure in " + key)
        expected_harness_failures = 1 if key in {
            "weak-jni/conservative/release/none",
            "cycle/interpreted/release/none",
        } else 0
        require(original_harness_failures == expected_harness_failures,
                "original harness-failure classification differs for " + key)
        expected_status = "passed" if mutation == "none" else "expected_premature_reclamation"
        require(source_group.get("expected_status") == expected_status,
                "combined audit expectation differs for " + key)
        clean_passes = source_group.get("clean_passes", 0)
        detected = source_group.get("detected_omissions", 0)
        require(planned_status.get(key) == expected_status,
                "frozen manifest expectation differs for " + key)
        if mutation == "none":
            require(clean_passes == 1000 and detected == 0,
                    "combined clean outcomes mismatch: " + key)
        else:
            require(detected == 1000 and clean_passes == 0,
                    "combined omission controls were not all detected: " + key)
        group = {**source_group, "expected_status": expected_status,
                 "clean_passes": clean_passes, "detected_omissions": detected,
                 "collector_correctness_failures": collector_failures,
                 "original_harness_failures": original_harness_failures}
        parsed[(case, mode, variant, mutation)] = group
        aggregate.setdefault((case, mode, variant), {})[mutation] = group
    require(sum(g.get("clean_passes", 0) for g in groups.values()) == 26000,
            "aggregate clean count is not 26,000")
    require(sum(g.get("detected_omissions", 0) for g in groups.values()) == 22000,
            "aggregate deliberate-omission count is not 22,000")
    require(sum(g["collector_failures"] for g in groups.values()) == 0
            and sum(g.get("original_harness_failures", 0) for g in groups.values()) == 2,
            "combined failure classification totals mismatch")
    require(len(aggregate) == 26, "expected 26 case/mode/build report rows")

    # Do not turn a partial component receipt into a campaign pass.
    require(build.get("label") == "stress-v4" and build.get("lxr_audit") is True
            and build.get("concurrent_enabled") is True and build.get("sanity_enabled") is True,
            "ART build receipt does not describe the required stress-v4 candidate")
    rust_manifest = build.get("rust_source_manifest_sha256")
    require(rust_release.get("profile") == "release" and rust_debug.get("profile") == "debug",
            "missing matched v7 release/debug Rust build receipts")
    require(rust_release.get("sanity_enabled") is True and rust_debug.get("sanity_enabled") is True,
            "v7 Rust profile receipts do not enable sanity")
    require(all(x.get("source_manifest_sha256") == rust_manifest
                for x in (rust_release, rust_debug, rust_tests)),
            "v7 Rust test/profile source manifest differs from the ART build")
    require(rust_release.get("archive_sha256") == build.get("rust_archive_sha256"),
            "ART build did not link the v7 release Rust archive")
    require(rust_tests.get("all_passed") is True and rust_tests.get("contracts") == 20
            and rust_tests.get("binding_concurrent_sanity") == 55
            and rust_tests.get("binding_stopped_gate") == 1
            and rust_tests.get("release_receipt_sha256") == sha256(rust_release_path),
            "supplemental v7 Rust test receipt or release receipt hash mismatch")
    debug_link_receipt_path = O / "collector-profiles-stress-v7" / "debug" / "receipt.json"
    debug_dso_path = O / "collector-profiles-stress-v7" / "debug" / "libmmtk_art_headless_host.so"
    require(debug_link_receipt_path.is_file() and debug_dso_path.is_file(),
            "linked debug-profile collector DSO or link receipt is missing")
    debug_link = read_json(debug_link_receipt_path)
    require(debug_link.get("profile") == "debug"
            and debug_link.get("archive_sha256") == rust_debug.get("archive_sha256")
            and debug_link.get("source_manifest_sha256") == rust_manifest
            and debug_link.get("rust_receipt_sha256") == sha256(rust_debug_path)
            and debug_link.get("sha256") == sha256(debug_dso_path),
            "debug-profile DSO does not match its v7 Rust archive/source receipt")
    collectors = campaign_candidate.get("collectors", {})
    require(collectors.get("debug", {}).get("profile") == "debug"
            and collectors.get("debug", {}).get("source_manifest_sha256") == rust_manifest
            and collectors.get("debug", {}).get("sha256") == sha256(debug_dso_path)
            and collectors.get("debug", {}).get("sha256") == debug_link.get("sha256"),
            "campaign debug collector is not the linked v7 debug-profile DSO")
    require(collectors.get("release", {}).get("path") == build.get("collector", {}).get("path")
            and collectors.get("release", {}).get("sha256") == build.get("collector", {}).get("sha256"),
            "campaign release collector does not match the ART build DSO")
    require(core.get("tests_selected") == 12 and core.get("tests_passed") == 12,
            "stress-v7 core test receipt is incomplete")
    require(control.get("status") == "passed" and control.get("expected") == 48
            and control.get("completed") == 48,
            "native control matrix is not 48/48")
    require(control_validation.get("status") == "passed"
            and len(control_validation.get("cases", [])) == 48,
            "control evidence validator is not 48/48")
    control_statuses = {}
    for case_record in control_validation["cases"]:
        status = case_record.get("status")
        control_statuses[status] = control_statuses.get(status, 0) + 1
    require(control_statuses == {"passed": 26, "expected_premature_reclamation": 22},
            "control evidence outcomes do not match 26 clean + 22 expected omissions")
    require(legacy.get("status") == "passed" and legacy.get("positive_count") == 38
            and legacy.get("expected_rejections") == 7 and legacy.get("diagnostics") == 10,
            "legacy-v7 verified receipt is incomplete")
    require(feature.get("schema_version") is not None,
            "feature matrix lacks a schema version")

    # Check that each clean control has a genuine nonempty native sanity record.
    clean_control_count = 0
    sanity_events = 0
    for row in control_validation["cases"]:
        evidence = row.get("evidence", {})
        if row.get("status") == "passed":
            clean_control_count += 1
            sanity = evidence.get("sanity", [])
            require(bool(sanity), "clean control lacks native sanity evidence: " + row.get("run", "?"))
            for record in sanity:
                counts = record.get("counts", {})
                require(counts.get("visited_objects", 0) > 0 and counts.get("native_edges", 0) > 0,
                        "sanity record is empty: " + row.get("run", "?"))
                sanity_events += 1
    require(clean_control_count == 26, "expected 26 validated clean controls")

    excerpts = control_excerpts()
    raw = []
    for label, run_name, filename, predicates in excerpts:
        text = "\n".join(raw_events(run_name, filename, predicates))
        raw.append((label, run_name + "/" + filename, text))

    # Use only explicit fix/resolution records in the immutable ledger.
    ledger_rows = []
    for line_no, line in enumerate((O / "failures.jsonl").read_text().splitlines(), 1):
        if line.strip():
            ledger_rows.append((line_no, json.loads(line)))
    bug_ids = {"SANITY-NATIVE-SEED113110-FINAL-SWEEP", "SANITY-EMPTY-LXR-ROOTS",
               "AUDIT-GATE-DESCENDANT-DRAIN"}
    corrections = []
    for bug_id in sorted(bug_ids):
        rows_for_id = [(n, r) for n, r in ledger_rows if r.get("id") == bug_id]
        resolution = next(((n, r) for n, r in reversed(rows_for_id)
                           if r.get("status") in ("resolved_native_reproduction", "fixed_native_validated")), None)
        require(resolution is not None, "missing explicit validated correction for " + bug_id)
        line_no, row = resolution
        corrections.append((bug_id, row.get("status"), line_no, row.get("summary", "")))

    history_run = "0528-weak-jni-conservative-release-none-s7331744187912558326"
    history_path = BULK / history_run / "stderr.log"
    require(history_path.is_file(), "missing original validator-failure raw log")
    history_lines = history_path.read_text(errors="replace").splitlines()
    history_excerpt = "\n".join(line for line in history_lines if
        '"event":"stress_owner_scanned"' in line or
        line.startswith("LXR_GATE_SNAPSHOT ") or
        line.startswith("LXR_WEAK_EXPOSURE ") or
        '"event":"stress_gate_released"' in line or
        '"event":"stress_worker_parked"' in line or
        '"event":"sanity_traversal_scanned"' in line or
        line.startswith("LXR_COLLECTION "))
    require('LXR_COLLECTION {"RefCount":2,"Initial":1,"Final":1,"Full":0}' in history_excerpt,
            "original failure log lacks its completed collection record")

    lines = [
        "# LXR Phase 1 Concurrent Stress Checkpoint — v6 audit",
        "",
        "> Generated from the v3 combined audit after two-prefix revalidation and tail completion. Correctness evidence only.",
        "",
        "This LXR prototype combines deferred coalescing reference counting with a concurrent tracing backup. This report covers the declared ART integration fixtures and their mutation controls; it does not qualify arbitrary Android applications or the full upstream ART/MMTk test suites.",
        "",
        "## Hypothesis and falsifiers",
        "",
        protocol["hypothesis"],
        "",
        "The protocol falsifiers are: " + "; ".join(protocol["falsifiers"]),
        "",
        "## Candidate and method",
        "",
        f"The native ART candidate is {build['label']} with LXR audit, concurrent marking, and sanity enabled. V7 Rust release and debug receipts use the same source manifest as this ART build; the supplemental test receipt records {rust_tests['contracts']} contracts, {rust_tests['binding_concurrent_sanity']} concurrent-sanity tests, and {rust_tests['binding_stopped_gate']} stopped-gate test. The v7 core receipt reports {core['tests_passed']}/{core['tests_selected']} selected tests passed.",
        "",
        f"The seeded campaign ran the release collector from the ART build receipt ({build['collector']['path']}, SHA-256 `{build['collector']['sha256']}`) for its release profile, and the separately linked v7 debug DSO at `{debug_link['path']}` (SHA-256 `{debug_link['sha256']}`) for its debug profile. The debug DSO hash matches its link receipt and debug Rust archive; the release Rust archive hash matches the ART build receipt. Java inputs remain fixtures-candidate-v5. The frozen harness-v7 adds only the tail-driver dependency-provenance guard; validator v6 and native/Java inputs are unchanged. The legacy-v7 suite's recorded profile note is: `{legacy['profile_note']}`.",
        "",
        f"The seed manifest is `{manifest_path.name}` (SHA-256 `{sha256(manifest_path)}`), with {manifest['groups']} groups and {manifest['total_planned']} planned runs. There are 26 clean groups and 22 deliberate marking-omission groups, each with 1,000 distinct seeds, spanning debug/release ART and the recorded modes. Cycle/reference groups have no omission control; the remaining cases have paired clean/omission seeds. Current ART execution scope is x86_64 Linux in Docker, one GC worker, nonmoving heap.",
        "",
        "Each repetition starts a fresh ART process with a 64 MiB heap. The harness runs up to eight independent processes concurrently; each process still has only one GC worker. Recorded seeds select yields, spins and short parks. They reproduce those timing choices, not the operating system's exact schedule. The controlled marking gate parks the worker after scanning the destination while the target remains white, then permits the store/exposure before tracing resumes. These are repeated constrained litmus tests; separate cycle/reference fixtures verify nonempty concurrent packets overlapping mutator progress.",
        "",
        f"The controlled native matrix has 48/48 validated outcomes (26 clean and 22 expected omission detections); its evidence validation verifies nonempty sanity traversals for all 26 clean controls. The validator-v6 cycle self-check passed {selfcheck['checks']} checks, including {selfcheck.get('intentional_invalid_evidence', 0)} intentionally corrupted evidence cases. The legacy verification receipt covers 38 positive runs, 7 expected rejections, and 10 diagnostics. These are separate correctness checks, not substitutes for the 48,000 combined audit.",
        "",
        "## Seeded campaign outcome",
        "",
        f"Combined audit status: **{final_audit['status']}** — {final_audit['validated_outcomes']}/{final_audit['expected']} outcomes validated, with {final_audit['collector_correctness_failures']} collector correctness failures. The two original segments stopped at {bulk['completed']}/{bulk['expected']} and {middle['completed']}/{middle['expected']}; each stopped after one harness validator false positive. Offline v6 revalidation confirmed {revalidation['validated_clean']} clean and {revalidation['detected_omissions']} expected omission outcomes across their {revalidation['records']} unique rows. The exact unused-seed tail passed {tail['completed']}/{tail['expected']}. Both harness failures remain separate from collector outcomes.",
        "",
        "| Case | Mode | Build | Collector correctness failures / 1,000 | Deliberate faults detected / 1,000 | Original harness failures |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for (case, mode, variant), pair in sorted(aggregate.items()):
        clean = pair.get("none")
        require(clean is not None, f"missing clean group for {case}/{mode}/{variant}")
        clean_failures = clean["collector_correctness_failures"]
        mutants = [g for mutation, g in pair.items() if mutation != "none"]
        if mutants:
            require(len(mutants) == 1, f"ambiguous mutant mapping for {case}/{mode}/{variant}")
            detected = f"{mutants[0]['detected_omissions']}/1000"
            mutation_name = next(m for m in pair if m != "none")
            require(mutants[0]["expected_status"] == "expected_premature_reclamation",
                    f"mutation expectation mismatch for {case}/{mode}/{variant}")
        else:
            detected = "n/a (no mutation planned)"
        lines.append(f"| {case} | {mode} | {variant} | {clean_failures}/1000 | {detected} | {clean['original_harness_failures']} |")

    lines += [
        "",
        "The first original harness failure was a validator log-order false positive in the weak-JNI conservative release clean run (iteration 528, seed 7331744187912558326). ART exited 0, the exact strongly published target survived, and sanity completed. Its parked flag is atomically published before the parked note; validator v5 removed the unsupported note-before-snapshot predicate.",
        "",
        "The second was a cycle interpreted release clean run (iteration 706, seed 6583112403117397093). The fixture's Java endpoint observed completed counters `[4,2,1,0]`; native execution later completed a second cycle and ended at `[4,2,2,0]`. Native logs show both watched identities retired during the first FinalMark (pause 6), with nonempty sanity traversals after that Final and the later Final (pause 8). The validator v6 timeline accepts the Java observation in program order without requiring a global quiescent endpoint. This corrects the validator's endpoint assumption; it is not a collector correctness failure.",
        "",
        "First original failed-run log excerpt (verbatim):",
        "",
        "```text",
        history_excerpt,
        "```",
        "",
        f"Second original endpoint evidence — [Java stdout]({endpoint_stdout_path.relative_to(O)}) and [native stderr]({endpoint_stderr_path.relative_to(O)}):",
        "",
        "Java endpoint:",
        "",
        "```text",
        java_endpoint_line,
        "```",
        "",
        "Ordered native timeline:",
        "",
        "```text",
        native_endpoint_excerpt,
        "```",
        "",
        "Fault-injection controls omit the selected SATB or weak-exposure marking effect while retaining the normal RC mechanism; they are diagnostic positive controls for the test suite, not behavior attributed to the clean collector.",
        "",
        "Each run retains its seed, raw stdout/stderr, selected collection-kind counts and completed collection-kind counts. Intentional faults can abort inside FinalMark when sanity detects the retired object; a selected Final is therefore distinguished from a completed Final. Every clean completed Final/Full requires a nonempty sanity traversal. The v3 combined audit verifies every archived record; both historical prefixes were revalidated offline with validator v6.",
        "The offline combined audit reuses the corrected v6 validators and independently reconciles the seed manifest, unchanged raw-file hashes, native/Java/profile receipts, and failure ledger. It is an evidence-consistency audit, not a separate collector implementation or proof of all concurrent interleavings.",
        "",
        "## Verbatim control-matrix excerpts",
        "",
        "The following lines are copied verbatim from the listed `control-matrix-v7-native` stdout/stderr files. Within each stderr block, the original order shows gate activation, mid-mark mutation/exposure, later snapshot, and retirement or sanity outcome:",
        "",
    ]
    for label, path, text in raw:
        lines += [f"**{label}** — `{path}`", "", "```text", text, "```", ""]

    lines += [
        "## Corrected issues recorded in the failure ledger",
        "",
    ]
    for bug_id, status, line_no, summary in corrections:
        lines.append(f"- `{bug_id}` (ledger row {line_no}, `{status}`): {summary}")
    lines += [
        "",
        "## Feature status and remaining gap",
        "",
        f"See the current {link(feature_path, 'feature matrix')} for feature-by-feature status. The RC-only Java weak/soft/phantom/finalization semantics gap **GAP-REF-001 remains OPEN**; concurrent marking controls and FinalMark behavior do not close it.",
        "",
        "At the current nonemergency Final-only reference endpoint, soft references are retained, weak references are cleared, ordinary phantom references are enqueued, and finalization runs. Later explicit Full collections are positive controls for the phantom reference to a finalized object. This does not establish soft-reference clearing under pressure. `Reference.get` itself is interpreted in these fixtures; publication and source clearing use the restricted `single` and `clearSource` array-store methods. General allocation, field stores and calls are outside this compiled subset. The audit gate controls the tested schedule and does not establish arbitrary interleavings.",
        "",
        "In the six-RC-pause diagnostic, weak and soft `get()` remained nonnull, the reference queue was empty, and no finalizers ran. This observation does not establish that the RC-only semantics are correct. Closing GAP-REF-001 requires a zero-count retention fixpoint respecting ART's soft, weak, finalizer and phantom ordering, including recursive decrements and late retention before freeing. Coverage must include memory pressure, explicit clear/enqueue, holder death, resurrection and exactly-once finalization, phantom ordering, JNI weak references and cycles.",
        "",
        "## Limits",
        "",
        "- Correctness evidence is limited to the x86_64 Docker environment, one GC worker, and a nonmoving heap.",
        "- Evacuation and parallel GC workers are required before performance evaluation; any earlier comparison must be labeled explicitly handicapped.",
        "- FinalMark reference discovery enumerates all allocated objects while stopped, an O(heap) pause cost that must be optimized or disclosed.",
        "- No performance conclusion is supported. Phase 2 has not started.",
        "",
        "## Required before any performance claim",
        "",
        "- Enable and validate evacuation and parallel GC workers, or explicitly label the evaluated LXR configuration as handicapped. Resolve or explicitly constrain any remaining semantic gap, including GAP-REF-001.",
        "- Establish production ART CMC and mark-sweep baselines at equal heap sizes on bare-metal Linux with controlled CPU affinity and frequency. ARM64 remains unvalidated; this work only establishes the x86_64 container path.",
        "- Widen the compiled subset to allocation, field stores and calls. Measure allocation-heavy churn, linked structures, eviction caches and a real suite with GC inside the timed region, across the requested heap-size sweep.",
        "- Include total wall and CPU time, pause p50/p99/p99.9/max, peak and average RSS, mutator/GC time split, and dynamic fast/slow barrier counts. Account for or remove audit and sanity instrumentation in separately identified performance builds.",
        "- Only then compare compiler/barrier optimizations individually with before/after evidence. This checkpoint supplies correctness evidence and no estimate of a throughput, pause or memory advantage.",
        "",
        "## Receipts and ledgers",
        "",
        f"- Protocol/hypothesis: {link(protocol_path)}",
        f"- Native ART build: {link(build_path)}",
        f"- Rust release build: {link(rust_release_path)}; debug build: {link(rust_debug_path)}; supplemental tests: {link(rust_test_path)}",
        f"- Java fixture receipt: {link(java_receipt_path)}",
        f"- Core tests: {link(core_path)}",
        f"- Controlled matrix: {link(control_path)}; evidence validation: {link(control_validation_path)}",
        f"- Legacy compatibility verification: {link(legacy_path)}",
        f"- Original stopped campaign protocol and summary: {link(campaign_protocol_path)}, {link(bulk_summary_path)}",
        f"- Validator-v6 cycle self-check: {link(selfcheck_path)} ({selfcheck['checks']} checks, {selfcheck.get('intentional_invalid_evidence', 0)} corrupted evidence cases)",
        f"- Original validator-v5 gate-order self-check: {link(O / 'validator-v5-order-selfcheck' / 'summary.json')}",
        f"- Same-seed clean/omission pair: {link(O / 'gate-order-v5-pair-native' / 'summary.json')}",
        f"- Cycle endpoint investigation: {link(endpoint_investigation_path)}; passing debug/release correction pair: {link(endpoint_pair_path)}",
        f"- Combined validator-v6 prefix revalidation: {link(revalidation_path)}; raw record archive: {link(revalidation_records_path)}",
        f"- Unused-seed tail plan, protocol, and summary: {link(tail_plan_path)}, {link(tail_protocol_path)}, {link(tail_summary_path)}",
        f"- Middle stopped segment: {link(middle_summary_path)}; combined v6 prefix revalidation: {link(revalidation_path)}",
        f"- Combined v3 audit: {link(final_audit_path)}; source/binary and harness-v7 integrity: {link(final_integrity_path)}; v6 validator dependency guard: {link(validator_integrity_path)}",
        f"- First historical harness-failure raw log: {link(history_path)}; second: {link(endpoint_stderr_path)} and {link(endpoint_stdout_path)}",
        f"- Seed manifest: {link(manifest_path)}",
        f"- Current feature matrix: {link(feature_path)}",
        f"- Failure history index: {link(O / 'failure-index-stress-final.json')}; current historical review: {link(O / 'ledger-history-review-v1.json')}; baseline cross-references: {link(O / 'ledger-baseline-crossrefs-v1.json')}",
        f"- Current failure ledger: {link(ledger_path)} (SHA-256 `{sha256(ledger_path)}`, {len(ledger_rows)} rows)",
        f"- Baseline failure ledger: {link(baseline_ledger_path)} (SHA-256 `{sha256(baseline_ledger_path)}`, {sum(1 for x in baseline_ledger_path.read_text().splitlines() if x.strip())} rows)",
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
