"""Prepare one fixed post-metadata cache diagnosis; execute only after root review."""
import argparse
import datetime
import hashlib
import json
import re
import signal
import subprocess
import sys
import uuid
from pathlib import Path

from pooled_container import create_command, inspect_owned

P = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, row):
    Path(path).write_text(json.dumps(row, indent=2) + "\n")


def sample_command(context, label, name, token):
    return [sys.executable, str(P / "sample_runner_oom_post_metadata.py"),
            "--context", str(context), "--container", name, "--pool-token", token,
            "--collector", "LXR", "--workload", "cache", "--label", label,
            "--heap-mib", str(8634368 / 1048576), "--seed", "579556872186",
            "--live", "32768", "--payload", "64", "--iterations", "1000000",
            "--warmup", "100000"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", type=Path, default=P / "runtime-context-oom-post-metadata-cache-v1.json")
    parser.add_argument("--label", default="oom-post-metadata-v1-cache")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.label)
    assert args.context.resolve().parent == P
    context = json.loads(args.context.read_text())
    assert context["diagnostic_scope"] == "post-metadata cache OOM diagnosis; never performance or optimization"
    assert context["expected_metadata_change_applied"] is True
    selected = json.loads((P / context["collectors"]["LXR"]["collector_receipt"]).read_text())
    native = Path(context["native_receipt_host"])
    assert json.loads(native.read_text())["status"] == "built"
    assert selected["base_native_receipt_sha256"] == sha(native)
    assert selected["status"] == "linked" and selected["metadata_change_applied"] is True
    assert selected["sanity_enabled"] and selected["audit_enabled"] and selected["oom_diagnostics_compiled"]
    assert selected["path"] == "/round/candidate-diagnostic-final-v1/release/libmmtk_art_headless_host.so"
    expected_classifier = "5ccc26cec8528d952960579a68fe8763435ba2ccd7f5936413c69a6ccf65f1f8"
    assert sha(P / "capacity_failure.py") == expected_classifier
    assert not (P / "runs" / args.label).exists(), "Preserve previous evidence; use a fresh label"
    assert not (P / (args.label + "-launch.json")).exists()
    token = uuid.uuid4().hex
    name = "lxr-oom-post-metadata-" + token
    protocol = {
        "status": "prepared_not_run", "scope": context["diagnostic_scope"],
        "optimization": "stopped after original2x cache gate failure; diagnosis only",
        "fixed_case": context["fixed_diagnostic_case"],
        "reference_failed_run": context["reference_failed_run"],
        "context": str(args.context), "context_sha256": sha(args.context),
        "collector": selected["path"], "collector_sha256": selected["sha256"],
        "metadata_change_applied": True,
        "capacity_classifier_sha256": expected_classifier,
        "runner_sha256": sha(P / "sample_runner_oom_post_metadata.py"),
        "helper_sha256": context["expected_helper_sha256"],
        "dex_sha256": context["expected_dex_sha256"],
        "diagnostic_environment": {"LXR_OOM_DIAGNOSTICS": "1", "MMTK_COUNT_LIVE_BYTES_IN_GC": "true"},
        "creation_command": create_command(context, "LXR", P, name, token),
        "sample_command": sample_command(args.context, args.label, name, token),
        "live_stat_caveat": "Zero last-GC reported live counters are uninformative; never infer actual live0 or fragmentation.",
    }
    save(P / (args.label + "-protocol.json"), protocol)
    if not args.execute:
        print(json.dumps(protocol, indent=2))
        return

    record = P / (args.label + "-diagnosis.json")
    assert not record.exists(), "Preserve previous attempt"
    state = dict(protocol, status="running", container=name, token=token,
                 started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    attempted = False

    def persist():
        save(record, state)

    def interrupted(signum, frame):
        raise KeyboardInterrupt("signal " + str(signum))

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    persist()
    try:
        assert not subprocess.check_output(["docker", "ps", "-q"], text=True, timeout=30).strip(), "No diagnostic runtime alongside builds/other samples"
        attempted = True
        result = subprocess.run(protocol["creation_command"], text=True, capture_output=True, timeout=180)
        state["creation_result"] = {"exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
        persist()
        assert result.returncode == 0
        assert inspect_owned(name, token, "LXR")["State"]["Running"]
        result = subprocess.run(protocol["sample_command"])
        path = P / "runs" / args.label / "run.json"
        run = json.loads(path.read_text()) if path.exists() else {}
        state["run"] = {"path": str(path), "launcher_exit_code": result.returncode,
                        "status": run.get("status"), "evidence_path": run.get("evidence_path")}
        persist()
        assert result.returncode == 0 and run.get("status") in ("captured_oom", "completed_without_oom")
        assert run.get("android_data_cleaned") is True and not run.get("cleanup_error")
        state["status"] = "complete"
    except BaseException as error:
        state.update(status="stopped", error=repr(error))
        with (P / "failures.jsonl").open("a") as ledger:
            ledger.write(json.dumps({"id": args.label, "category": "post_metadata_oom_diagnostic_harness",
                                     "status": "failed", "summary": repr(error),
                                     "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
        raise
    finally:
        try:
            if attempted:
                lookup = subprocess.run(["docker", "inspect", name], text=True, capture_output=True, timeout=30)
                if lookup.returncode == 0:
                    inspect_owned(name, token, "LXR")
                    removed = subprocess.run(["docker", "rm", "-f", name], text=True, capture_output=True, timeout=60)
                    state["cleanup"] = {"exit_code": removed.returncode, "stdout": removed.stdout, "stderr": removed.stderr}
                    assert removed.returncode == 0
                else:
                    state["cleanup"] = {"inspect_exit_code": lookup.returncode, "stderr": lookup.stderr}
        finally:
            persist()


if __name__ == "__main__":
    main()
