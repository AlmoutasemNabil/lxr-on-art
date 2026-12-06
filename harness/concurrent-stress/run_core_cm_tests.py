"""Run isolated core selectors and reject successful commands that select no tests."""
import argparse
import json
import re
from pathlib import Path

import runner

O = runner.O
SOURCE = O / "core-cm-staging"
FEATURES = {
    "cm": "side_metadata_32bit,mock_test,vo_bit,vm_space,non_moving_root,"
          "object_pinning,single_worker,lxr_no_lazy,lxr_no_evac,"
          "immix_non_moving,set_unlog_bits_vm_space",
    "stw": "side_metadata_32bit,mock_test,vo_bit,vm_space,non_moving_root,"
           "object_pinning,single_worker,lxr_stw,lxr_no_evac,"
           "immix_non_moving,set_unlog_bits_vm_space",
}
SNAPSHOT = "plan::lxr::full_references::native_snapshot_tests"
SPECS = {
    "snapshot": ("cm", SNAPSHOT, 3, None),
    "cycle": ("cm", "plan::lxr::mock_test_lxr_rc_checkpoint::mock_test_lxr_initial_interrupted_rc_final_native_and_weak_order", 1, None),
    "stw_rc": ("stw", "plan::lxr::mock_test_lxr_rc_checkpoint::mock_test_lxr_rc_acyclic_cycle_native_and_deferred_referent", 1, None),
    "stw_full": ("stw", "plan::lxr::mock_test_lxr_full_references::mock_test_lxr_full_reference_retention_and_native_owners", 1, None),
    "stw_image_rc": ("stw", "plan::lxr::mock_test_lxr_image_roots::mock_test_lxr_image_root_accounting", 1, "rc"),
    "stw_image_full": ("stw", "plan::lxr::mock_test_lxr_image_roots::mock_test_lxr_image_root_accounting", 1, "full"),
    "stw_atomic": ("stw", "plan::lxr::barrier::atomic_log_tests::mock_test_lxr_atomic_log_contention_and_adjacent_rearm", 1, None),
    "image_startup_cm": ("cm", "mmtk::mock_test_always_live_vm_space::mock_test_concurrent_image_root_startup_policy", 1, None),
    "image_startup_stw": ("stw", "mmtk::mock_test_always_live_vm_space::mock_test_stopped_image_root_startup_policy", 1, None),
    "image_cycle_cm": ("cm", "plan::lxr::mock_test_lxr_image_roots::mock_test_lxr_concurrent_image_strong_and_counted_only_edges", 1, None),
}
SNAPSHOT_NAMES = {
    SNAPSHOT + "::counted_referent_is_not_a_strong_mark_edge_and_duplicates_survive",
    SNAPSHOT + "::full_rejects_counted_only_referent",
    SNAPSHOT + "::rejects_strong_duplicate_missing_from_counted_edges",
}


def verify_source(manifest_name):
    manifest = json.loads((O / manifest_name).read_text())
    for relative, expected in manifest.items():
        assert runner.sha(SOURCE / relative) == expected, relative


def validate(name, key):
    profile, selector, count, _ = SPECS[key]
    receipt = json.loads((O / (name + ".json")).read_text())
    log = (O / (name + ".log")).read_text()
    lines = log.splitlines()
    selected = [int(value) for value in re.findall(r"^running (\d+) tests?$", log, re.M)]
    results = [(int(passed), int(failed)) for passed, failed in
               re.findall(r"^test result: ok\. (\d+) passed; (\d+) failed;", log, re.M)]
    names = set()
    for line in lines:
        if line.startswith("test ") and " ..." in line:
            names.add(line[5:].split(" ...", 1)[0].removesuffix(" - should panic"))
    expected_names = SNAPSHOT_NAMES if count == 3 else {selector}
    ok = (receipt.get("exit_code") == 0 and selected == [count]
          and results == [(count, 0)] and names == expected_names)
    return {"run": name, "profile": profile, "selector": selector,
            "expected": count, "selected": selected, "results": results,
            "names": sorted(names), "valid": ok}


def run(name, key, source_manifest):
    verify_source(source_manifest)
    profile, selector, count, image_pause = SPECS[key]
    env = ["env",
           "PATH=/work/experimental/lxr-art/toolchain/rust-1.92.0/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
           "CARGO_HOME=/work/experimental/lxr-art/cargo-home",
           "CARGO_TARGET_DIR=/record/core-cm-target-v1",
           "CARGO_NET_OFFLINE=true", "CC=/usr/bin/cc", "CXX=/usr/bin/c++",
           "GIT_DIR=/work/experimental/lxr-art/upstream/mmtk-core/.git/worktrees/mmtk-core-lxr-atomic-log",
           "GIT_WORK_TREE=/record/core-cm-staging"]
    if image_pause:
        env.append("ART_IMAGE_TEST_PAUSE=" + image_pause)
    args = env + ["cargo", "test", "--manifest-path", "/record/core-cm-staging/Cargo.toml",
                  "-p", "mmtk", "--lib", "--no-default-features", "--features", FEATURES[profile],
                  "--locked", "--offline", "--jobs", "2", selector, "--"]
    if count == 1:
        args.append("--exact")
    args += ["--test-threads=1", "--nocapture"]
    runner.run(name, args, seconds=300, rust=True)
    result = validate(name, key)
    runner.save(O / (name + "-validated.json"), result)
    if not result["valid"]:
        runner.failure(name + "-selection", "Selector/count mismatch; see validated receipt")
        raise RuntimeError("selector/count mismatch: " + name)
    verify_source(source_manifest)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", metavar="NAME")
    parser.add_argument("--key", choices=sorted(SPECS))
    parser.add_argument("--manifest")
    parser.add_argument("--audit-existing", action="store_true")
    args = parser.parse_args()
    if args.audit_existing:
        existing = {
            "core-cm-snapshot-v3": "snapshot",
            "core-cm-cycle-v3": "cycle",
            "core-cm-stw-rc-v3": "stw_rc",
            "core-cm-stw-full-v3": "stw_full",
            "core-cm-stw-image-rc-v3": "stw_image_rc",
            "core-cm-stw-image-full-v3": "stw_image_full",
            "core-cm-stw-atomic-v3": "stw_atomic",
        }
        results = [validate(name, key) for name, key in existing.items()]
        # This legacy command deliberately selects zero tests and is retained
        # as a negative validation receipt, never as a passing selector.
        bad = validate("core-cm-atomic-v3", "stw_atomic")
        results.append(bad)
        runner.save(O / "core-cm-test-audit-v3.json", results)
        print(json.dumps(results, indent=2))
    else:
        assert args.run and args.key and args.manifest
        print(json.dumps(run(args.run, args.key, args.manifest), indent=2))
