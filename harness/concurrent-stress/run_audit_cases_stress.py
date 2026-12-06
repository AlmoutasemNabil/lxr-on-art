"""Correctness-only RC audit. Run inside runner.py's mounted Linux container."""

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, "/tools")
import host_art_boot as boot

O = Path("/record")
H = Path("/src/out/mmtk-headless-v2/host/linux-x86")
SOURCE = Path("/src/art/tools/headless-java-smoke/RcBringupFixture.java")
CASES = ("trace_mature", "trace_original_schedule", "trace_young", "trace_los", "reference_gap")
TRACE_CASES = set(CASES[:-1])


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def require(condition, explanation):
    if not condition:
        raise AssertionError(explanation)


def receipt_inputs():
    receipt_path = O / "build-receipt.json"
    receipt = json.loads(receipt_path.read_text())
    baseline = json.loads((O / "baseline-native-receipt.json").read_text())
    require(receipt.get("lxr_audit") is True, "active build receipt lacks lxr_audit=true")
    require(receipt.get("tree") and receipt["tree"] != baseline["tree"],
            "active build receipt still names the frozen baseline tree")
    inputs = [*receipt["artifacts"].values(), receipt["collector"]]
    for artifact in inputs:
        require(sha(artifact["path"]) == artifact["sha256"],
                "build artifact differs from receipt: " + artifact["path"])
    java = json.loads((O / "rc-java-v5.json").read_text())
    require(sha(SOURCE) == java["source_sha256"], "RC fixture source differs from v5 receipt")
    dex = O / "rc-dex-v5/classes.dex"
    require(sha(dex) == java["dex_sha256"], "RC DEX differs from v5 receipt")
    images = json.loads((O / "boot-images-v4/images.json").read_text())
    require(images["complete"], "boot image receipt incomplete")
    for name, expected in images["generated_images"].items():
        require(sha(H / "apex/art_boot_images/javalib" / name) == expected,
                "boot image hash mismatch: " + name)
    return receipt, inputs, java, dex, boot.boot_configuration(H, 64)


def prefixed_rows(path, prefix):
    result = []
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith(prefix):
            result.append(json.loads(line[len(prefix):]))
    return result


def check_case(directory, case, audit, collection, output):
    fixtures = [row for row in output if row.get("event") == "fixture_result"]
    require(fixtures == [{"event": "fixture_result", "fixture": "lxr_rc_bringup",
                         "test": case, "status": "passed"}], "fixture result missing or failed")
    counts = [row for row in output if row.get("event") == "counts"]
    require(len(counts) >= (2 if case in TRACE_CASES else 1), "missing count snapshots")
    for row in counts:
        require(row["initial_mark"] == row["final_mark"] == row["full"] == 0,
                "tracing collection appeared in fixture counts")
    if case in TRACE_CASES:
        require(counts[0]["refcount"] == 0, "RC pause occurred before fixture start")
    require(counts[-1]["refcount"] > 0, "no completed RefCount pause")
    require(collection, "no native completed-kind records")
    for row in collection:
        require(row["Initial"] == row["Final"] == row["Full"] == 0,
                "native completed-kind log records tracing fallback")
    require(collection[-1]["RefCount"] == counts[-1]["refcount"],
            "native and fixture RC counts disagree")

    triggers = [row for row in audit if row.get("event") == "trigger"]
    selections = [row for row in audit if row.get("event") == "pause_selected"]
    require(triggers and selections, "missing raw winning trigger or pause-selection evidence")
    require(len(triggers) == len(selections) == counts[-1]["refcount"],
            "trigger, selection, and completed RC counts disagree")
    require(len({row["pause"] for row in triggers}) == len(triggers),
            "duplicate winning trigger pause id")
    require([row["pause"] for row in triggers] == list(range(1, len(triggers) + 1)),
            "winning trigger sequence does not start at pause one")
    selected = {row["pause"]: row for row in selections}
    for row in triggers:
        require(row["reason"] == "allocation_policy_poll", "non-allocation winning trigger")
        require(row["pause"] in selected, "winning trigger lacks selected pause")
        require(selected[row["pause"]]["kind"] == "RefCount", "non-RC pause selected")
        require(selected[row["pause"]]["user"] is False, "user-triggered pause selected")

    evidence = {"counts": counts, "winning_triggers": triggers,
                "selected_pauses": selections, "completed_kinds": collection}
    if case in TRACE_CASES:
        endpoints = [row for row in output if row.get("event") == "lifecycle_endpoint"]
        require(len(endpoints) == 1 and endpoints[0]["test"] == case,
                "missing lifecycle endpoint")
        endpoint = endpoints[0]
        for key in ("first_state", "second_state"):
            require(endpoint[key] & 1 and endpoint[key] & 2,
                    "watched identity was not registered and retired: " + key)
            if case == "trace_los":
                require(endpoint[key] & 4, "LOS page release was not observed: " + key)
        watches = [row for row in audit if row.get("event") == "watch_registered"]
        require({row.get("watch") for row in watches} == {0, 1},
                "missing raw watch registration for both objects")
        dropped = [i for i, row in enumerate(audit) if row.get("event") == "last_edge_dropped"]
        require(len(dropped) == 1, "missing or duplicate last-edge-drop event")
        first_after_drop = next((row for row in audit[dropped[0] + 1:]
                                 if row.get("event") == "trigger"), None)
        require(first_after_drop is not None, "no trigger after last edge was dropped")
        first_pause = first_after_drop["pause"]
        require(first_pause in selected and selected[first_pause]["kind"] == "RefCount",
                "first post-drop pause was not RefCount")
        require(endpoint["rc"] == first_pause,
                "lifecycle endpoint did not stop at first post-drop pause")
        retired = [row for row in audit[dropped[0] + 1:]
                   if row.get("event") in ("identity_retired", "identity_bulk_cleared")
                   and row.get("first_at_address") is True]
        require({row.get("watch") for row in retired} == {0, 1},
                "raw first-retirement evidence missing for either watched object")
        require(all(row["pause"] == first_pause for row in retired),
                "first retirement did not occur in first post-drop RC pause")
        if case == "trace_los":
            released = [row for row in audit[dropped[0] + 1:]
                        if row.get("event") == "allocator_release"
                        and row.get("first_at_address") is True]
            require({row.get("watch") for row in released} == {0, 1},
                    "raw LOS allocator-release evidence missing")
            require(all(row["pause"] == first_pause for row in released),
                    "LOS release did not occur in first post-drop RC pause")
        evidence.update(lifecycle_endpoint=endpoint, first_postdrop_pause=first_pause,
                        first_retirements=retired)
    else:
        gaps = [row for row in output if row.get("event") == "open_reference_gap"]
        require(len(gaps) == 1, "missing open-reference-gap record")
        gap = gaps[0]
        require(gap["rc"] >= 6 and gap["weak_get_nonnull"] is True
                and gap["soft_get_nonnull"] is True
                and gap["phantom_get_null"] is True
                and gap["queue_empty"] is True and gap["finalizers_run"] == 0,
                "RC-only reference gap differs from observed policy")
        require(not any(row.get("event") == "watch_registered" for row in audit),
                "reference-gap case unexpectedly registered watched objects")
        evidence["open_reference_gap"] = gap
    save(directory / "evidence.json", evidence)
    return evidence


def run_case(variant, case, prefix):
    label = f"{prefix}-{variant}-{case}"
    directory = O / label
    directory.mkdir()  # Never overwrite a prior diagnostic run.
    row = {"scope": "correctness_only", "variant": variant, "case": case,
           "status": "running", "directory": str(directory), "driver_sha256": sha(__file__)}
    save(directory / "run.json", row)
    try:
        receipt, inputs, java, dex, config = receipt_inputs()
        jni = H / "lib64" / ("libart_headless_smoked.so" if variant == "debug"
                              else "libart_headless_smoke.so")
        argv = ["bash", str(H / "bin/art"), "--64", "--no-compile"]
        if variant == "debug":
            argv.append("--debug")
        argv += [*config["runtime_flags"], "-Xint", "-Xusejit:false", "-Xgc:MS",
                 "-XX:BackgroundGC=MS", "-Xms64m", "-Xmx64m", "-XX:MMTkHostTrial",
                 "-cp", str(dex), "RcBringupFixture", str(jni), case]
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith(("MMTK_", "ART_ARC_", "ART_LXR_"))
                       and key not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS",
                                       "ANDROID_DATA", "ART_TEST_DATA", "LD_PRELOAD", "LD_AUDIT",
                                       "LD_LIBRARY_PATH")}
        environment.update(ANDROID_HOST_OUT=str(H), ANDROID_BUILD_TOP="/src",
                           ANDROID_LOG_TAGS="*:w", LC_ALL="C",
                           ART_ARC_PROCESS_GUARD="fork-token", ART_LXR_COLLECTION_LOG="1")
        row.update(argv=argv, environment={key: environment[key]
                   for key in ("ART_ARC_PROCESS_GUARD", "ART_LXR_COLLECTION_LOG")},
                   build_receipt_sha256=sha(O / "build-receipt.json"),
                   build_tree=receipt["tree"], source_sha256=java["source_sha256"],
                   dex_sha256=java["dex_sha256"], boot=config)
        save(directory / "run.json", row)
        with (directory / "stdout.jsonl").open("x") as out, (directory / "stderr.log").open("x") as err:
            process = subprocess.run(argv, cwd=directory, env=environment,
                                     stdout=out, stderr=err, timeout=300)
        row["exit_code"] = process.returncode
        require(process.returncode == 0, "ART exited " + str(process.returncode))
        stderr = (directory / "stderr.log").read_text(errors="replace")
        boot.reject_imageless_fallback(stderr)
        audit = prefixed_rows(directory / "stderr.log", "LXR_AUDIT ")
        collection = prefixed_rows(directory / "stderr.log", "LXR_COLLECTION ")
        output = [json.loads(line) for line in (directory / "stdout.jsonl").read_text().splitlines()
                  if line.strip()]
        evidence = check_case(directory, case, audit, collection, output)
        for artifact in inputs:
            require(sha(artifact["path"]) == artifact["sha256"],
                    "build artifact changed during run: " + artifact["path"])
        require(sha(SOURCE) == java["source_sha256"] and sha(dex) == java["dex_sha256"],
                "fixture source or DEX changed during run")
        require(config == boot.boot_configuration(H, 64), "boot configuration changed during run")
        row.update(status="passed", evidence=str(directory / "evidence.json"),
                   final_counts=evidence["counts"][-1])
        print("PASS", variant, case, label, flush=True)
    except BaseException as error:
        row.update(status="failed", error=repr(error))
        with (O / "failures.jsonl").open("a") as ledger:
            ledger.write(json.dumps({"id": "AUDIT-" + label,
                                     "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                     "category": "rc_audit_correctness", "run": label,
                                     "summary": repr(error), "status": "open"}) + "\n")
        raise
    finally:
        save(directory / "run.json", row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variants", nargs="+", choices=("debug", "release"),
                        default=["debug", "release"])
    parser.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    parser.add_argument("--prefix", default="audit-" + datetime.datetime.now(
        datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + str(os.getpid()))
    args = parser.parse_args()
    for variant in args.variants:
        for case in args.cases:
            run_case(variant, case, args.prefix)


if __name__ == "__main__":
    main()
