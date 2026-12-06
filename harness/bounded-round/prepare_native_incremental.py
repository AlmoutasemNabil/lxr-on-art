"""Prepare/replay the proven Ninja command against the isolated native clone.

Default: write a reviewable protocol, do not build or alter the prebuilt archive.
Root may pass --execute after profiling stops and the candidate Rust archive exists.
"""
import argparse
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

P = Path(__file__).resolve().parent
O = P.parent / "lxr-concurrent-stress-s7yyir93"


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-archive", type=Path, required=True)
    parser.add_argument("--rust-receipt", type=Path)
    parser.add_argument("--label", default="candidate-v1")
    parser.add_argument("--jobs", type=int, default=4, choices=range(1, 9))
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,60}", args.label):
        raise ValueError("Invalid build label")
    copied = json.loads((P / "native-copy.json").read_text())
    assert copied["status"] == "copied"
    art, output = Path(copied["art_host"]), Path(copied["output_host"])
    expected = Path("<AOSP_ROOT>/out") / P.name
    assert art == expected / "art" and output == expected / "build"
    graph = output / "combined-module_x86_64-build-art-host.ninja"
    assert graph.is_file(), "Missing cloned Ninja graph"

    template = O / "native-build-stress-v4.json"
    command = json.loads(template.read_text())["argv"]
    command[command.index("--name") + 1] = "lxr-bounded-native-" + args.label
    for i, value in enumerate(command):
        if value.startswith("type=bind,"):
            if ",dst=/src/art," in value:
                command[i] = f"type=bind,src={art},dst=/src/art,readonly"
            elif value.endswith(",dst=/src/out/mmtk-headless-v2"):
                command[i] = f"type=bind,src={output},dst=/src/out/mmtk-headless-v2"
            elif value.endswith(",dst=/record"):
                command[i] = f"type=bind,src={P},dst=/record"
        elif re.fullmatch(r"-j\d+", value):
            command[i] = "-j" + str(args.jobs)
        elif re.fullmatch(r"-k\d+", value):
            command[i] = "-k1"
        elif value == "1800s":
            command[i] = str(args.timeout) + "s"
    image = "sha256:2ff005964157cdcd391c3103fc57ac6fa5e87ec05d42f4fe4d0dfff36f468aa7"
    image_index = command.index(image)
    command[image_index:image_index] = ["--tmpfs", "/tmp:rw,exec,size=2g"]
    # Redefine/retransform fail-closed guards and JIT layout consumers must be
    # rebuilt in both release and debug JVMTI libraries, not inherited silently.
    for target in [
        "/src/out/mmtk-headless-v2/host/linux-x86/lib64/libopenjdkjvmti.so",
        "/src/out/mmtk-headless-v2/host/linux-x86/lib64/libopenjdkjvmtid.so",
    ]:
        if target not in command:
            command.append(target)
    targets = [s for s in command if s.startswith("/src/out/mmtk-headless-v2/host/")]
    destination = art / "tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a"
    protocol = {
        "status": "prepared_not_launched",
        "argv": command,
        "template": str(template),
        "template_sha256": sha(template),
        "native_copy_receipt": str(P / "native-copy.json"),
        "art_host": str(art),
        "output_host": str(output),
        "rust_archive": str(args.rust_archive.resolve()),
        "prebuilt_archive_destination": str(destination),
        "targets": targets,
        "jobs": args.jobs,
        "caller_requirement": "Run only after profiling/measurement containers have stopped.",
        "jvmti_guard_verification": "jvmti-target-verification.json and jvmti-existing-compile-flags.json: both host64 object variants carry MMTK_ART_HEADLESS_HOST_TRIAL=1; no build-configuration change needed.",
        "dependency_policy": "Allow the complete cached-Ninja header-dependent rebuild, including jit_code_cache.h layout changes. Do not copy old objects or suppress dependency checks.",
        "oom_variant": "Pre-metadata remembered-set variant. New native/Rust ABI and diagnostics; not identical to the historical baseline DSO. Metadata proposal remains unapplied until original2x evidence exists.",
        "boot_images": "Reuse inherited matching images; same container output pathname and Java object layout. This command does not regenerate boot images.",
    }
    if args.rust_archive.is_file():
        protocol["rust_archive_sha256"] = sha(args.rust_archive)
    if args.rust_receipt:
        protocol["rust_receipt"] = str(args.rust_receipt.resolve())
        protocol["rust_receipt_sha256"] = sha(args.rust_receipt)
    save(P / f"native-incremental-{args.label}-protocol.json", protocol)
    if not args.execute:
        print(json.dumps(protocol, indent=2))
        return

    assert args.rust_archive.is_file(), "Build candidate Rust archive first"
    record = P / f"native-incremental-{args.label}-build.json"
    assert not record.exists(), "Use a fresh build label; preserve previous attempt"
    touched = [
        "runtime/gc/heap-inl.h", "runtime/class_linker.cc", "runtime/mmtk/host_barrier.cc",
        "runtime/mmtk/host_barrier.h", "runtime/mmtk/host_upcalls.cc",
        "runtime/mmtk/host_heap.cc", "tools/mmtk-headless-prebuilt/include/mmtk.h",
        "runtime/jit/jit_code_cache.h", "runtime/jit/jit_code_cache.cc",
        "openjdkjvmti/ti_redefine.cc", "openjdkjvmti/transform.cc",
    ]
    source_hashes = {name: sha(art / name) for name in touched}
    shutil.copy2(args.rust_archive, destination)
    assert sha(destination) == protocol["rust_archive_sha256"]
    row = dict(protocol, status="running", started_ns=time.time_ns(),
               changed_native_sources=source_hashes)
    save(record, row)
    try:
        with (P / f"native-incremental-{args.label}.log").open("x") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=args.timeout + 30)
        row["exit_code"] = result.returncode
        assert result.returncode == 0, "Native incremental build failed"
        for name, expected_hash in source_hashes.items():
            assert sha(art / name) == expected_hash, "Native source changed during build: " + name
        artifacts = {}
        for target in targets:
            relative = target.removeprefix("/src/out/mmtk-headless-v2/")
            artifacts[target] = {"path": target, "host_path": str(output / relative),
                                 "sha256": sha(output / relative)}
        receipt = dict(protocol, status="built", artifacts=artifacts,
                       changed_native_sources=source_hashes,
                       completed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
        save(P / f"native-incremental-{args.label}-receipt.json", receipt)
        row["status"] = "passed"
    except BaseException as error:
        row.update(status="failed", error=repr(error))
        with (P / "failures.jsonl").open("a") as ledger:
            ledger.write(json.dumps({"category": "native_incremental_build", "label": args.label,
                                     "summary": repr(error), "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
        raise
    finally:
        row["ended_ns"] = time.time_ns()
        save(record, row)


if __name__ == "__main__":
    main()
