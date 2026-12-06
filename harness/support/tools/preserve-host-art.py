#!/usr/bin/env python3
"""Preserve, hash, and execute a baseline before reusing its build directory."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time


_boot_spec = importlib.util.spec_from_file_location(
    "art_arc_host_boot", Path(__file__).with_name("host_art_boot.py"))
boot = importlib.util.module_from_spec(_boot_spec)
_boot_spec.loader.exec_module(boot)

REQUIRED_BITNESS = (32, 64)
HOST_PATH = Path("/src/out/baseline/host/linux-x86")
BENCHMARK_RUNTIME_FILES = {"bin/dalvikvm64", "lib64/libart.so"}
SEMANTICS_RESULT = {"schema": 1, "suite": "arc-java-semantics", "passed": 8, "vm": "Dalvik"}


def configurations(bits):
    return [f"{width}-{variant}-{mode}" for width in bits
            for variant in ("release", "debug") for mode in ("interpreter", "jit")]


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def inventory(root):
    """Keep symlinks, including their spelling, but require a closed tree."""
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"Artifact tree is missing: {root}")
    records = []
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        row = {"path": str(path.relative_to(root)), "mode": stat.S_IMODE(info.st_mode)}
        if path.is_symlink():
            target = path.resolve(strict=True)
            if root not in target.parents and target != root:
                raise ValueError(f"Archive link escapes its tree: {path}")
            row.update(type="symlink", target=os.readlink(path))
        elif path.is_file():
            row.update(type="file", size=info.st_size, sha256=digest(path))
        elif path.is_dir():
            row.update(type="directory")
        else:
            raise ValueError(f"Unsupported artifact type: {path}")
        records.append(row)
    return records


def close_links(original, snapshot):
    """Rebase absolute internal links; materialize external regular-file links."""
    for path in sorted(snapshot.rglob("*")):
        if not path.is_symlink():
            continue
        relative = path.relative_to(snapshot)
        target = (original / relative).resolve(strict=True)
        if original == target or original in target.parents:
            replacement = snapshot / target.relative_to(original)
            path.unlink()
            path.symlink_to(os.path.relpath(replacement, path.parent))
        elif target.is_file():
            path.unlink()
            shutil.copy2(target, path)
        else:
            raise ValueError(f"External directory link needs explicit handling: {relative}")


def benchmark_runtime_hashes(benchmark, original):
    """Bind the measured binaries to the exact files about to be preserved."""
    expected = {}
    for line in (benchmark / "runtime-sha256.txt").read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        if not match:
            raise ValueError("Invalid baseline benchmark runtime hash record")
        relative = str(Path(match[2]).relative_to(HOST_PATH))
        if relative not in BENCHMARK_RUNTIME_FILES or relative in expected:
            raise ValueError(f"Unexpected or duplicate benchmark runtime file: {relative}")
        expected[relative] = match[1]
    if set(expected) != BENCHMARK_RUNTIME_FILES:
        raise ValueError("Baseline benchmark runtime hashes are incomplete")
    check_runtime_hashes(original, expected)
    return expected


def check_runtime_hashes(tree, expected):
    for relative, expected_hash in expected.items():
        if digest(tree / relative) != expected_hash:
            raise ValueError(f"Baseline benchmark runtime does not match: {relative}")


def check_evidence(record, metadata):
    manifest = record / "evidence-files.json"
    if digest(manifest) != metadata["evidence_manifest_sha256"]:
        raise ValueError("Preserved evidence manifest changed")
    evidence = json.loads(manifest.read_text())
    roots = metadata["evidence_roots"]
    if (roots not in (["benchmark"], ["benchmark", "source-record"]) or
            sorted(evidence) != roots):
        raise ValueError("Invalid preserved evidence roots")
    for name in roots:
        if inventory(record / name) != evidence[name]:
            raise ValueError(f"Preserved {name} evidence changed")


def check_execution(metadata_path, metadata, verified):
    results = verified["results"]
    if (verified["metadata_sha256"] != digest(metadata_path) or
            verified["manifest_sha256"] != metadata["manifest_sha256"] or
            verified["read_only_execution"] is not True or
            len(results) != len(metadata["required_configurations"]) or
            sorted(row["configuration"] for row in results) !=
            sorted(metadata["required_configurations"]) or
            any(row["passed"] != 8 for row in results)):
        raise ValueError("Preserved baseline has no matching complete execution record")
    for row in results:
        if type(row.get("returncode")) is not int or row["returncode"] != 0:
            raise ValueError("Preserved baseline execution has no successful process exit")
        bits = row["configuration"].split("-", 1)[0]
        flags = metadata["boot_configurations"][bits]["runtime_flags"]
        if (row.get("imageless_fallback_checked") is not True or
                row.get("android_log_tags") != boot.ANDROID_LOG_TAGS or
                any(row.get("command", []).count(flag) != 1 for flag in flags)):
            raise ValueError("Preserved baseline execution lacks explicit boot-image checks")
        for suffix in ("stdout", "stderr"):
            path = metadata_path.parent / f"{row['configuration']}.{suffix}"
            if digest(path) != row.get(f"{suffix}_sha256"):
                raise ValueError(f"Preserved baseline {suffix} evidence changed: {path}")
        if type(row.get("launcher_warnings")) is not list:
            raise ValueError("Preserved baseline lacks its launcher warning record")


def parse_semantics_stdout(stdout, tree, bits, variant, command):
    """Accept one exact result, optionally after the pinned unused-compiler warning."""
    warnings = []
    if stdout.startswith("Warning:"):
        compiler = "dex2oatd32" if variant == "debug" else "dex2oat32"
        target = tree / "com.android.art/bin" / compiler
        host = tree / "bin" / compiler
        expected = f"Warning: Android Compiler not found as either {target} or {host}"
        if (bits != 32 or variant not in ("release", "debug")
                or command.count("--no-compile") != 1 or command.count("--32") != 1
                or command.count("--debug") != (1 if variant == "debug" else 0)
                or target.exists() or target.is_symlink() or host.exists() or host.is_symlink()
                or not stdout.startswith(expected + "\n")):
            raise ValueError("Unexpected launcher warning or compiler availability")
        warnings.append(expected)
        stdout = stdout[len(expected) + 1:]

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate semantic result field: {key}")
            result[key] = value
        return result

    try:
        result = json.loads(stdout, object_pairs_hook=unique_object)
    except json.JSONDecodeError as error:
        raise ValueError("Expected one exact semantic JSON result; unexpected output prefix or trailing data") from error
    if (type(result) is not dict or set(result) != set(SEMANTICS_RESULT)
            or any(type(result[key]) is not type(value) or result[key] != value
                   for key, value in SEMANTICS_RESULT.items())):
        raise ValueError("Semantic result did not report the exact eight passing ART checks")
    return warnings


def prepare(args):
    source, work = args.source_root.resolve(), args.work_root.resolve()
    original = source / "out/baseline/host/linux-x86"
    bitness = [bits for bits in REQUIRED_BITNESS
               if (original / f"bin/dalvikvm{bits}").is_file()]
    if bitness != list(REQUIRED_BITNESS):
        raise ValueError("Current baseline requires both 32-bit and 64-bit ART runtimes")
    required_files = ["bin/art"]
    for bits in bitness:
        libdir = "lib64" if bits == 64 else "lib"
        required_files += [f"bin/dalvikvm{bits}", f"{libdir}/libart.so", f"{libdir}/libartd.so"]
    for required in required_files:
        if not (original / required).is_file():
            raise ValueError(f"Missing built baseline file: {required}")
    boot_configs = {str(bits): boot.boot_configuration(original, bits, HOST_PATH)
                    for bits in bitness}
    status = subprocess.check_output(
        ["git", "-C", str(source / "art"), "status", "--porcelain"], text=True)
    if status:
        raise ValueError("Refusing to preserve modified ART as the baseline")
    benchmark_pointer = work / "results/latest-baseline-benchmark-path.txt"
    benchmark_relative = Path(benchmark_pointer.read_text().strip()).relative_to("/work")
    benchmark = work / benchmark_relative
    summary = json.loads((benchmark / "arithmetic-validation-summary.json").read_text())
    if summary["runs"] < 7 or summary["total_measured_batches"] < 7:
        raise ValueError("Baseline benchmark validation is incomplete")
    runtime_hashes = benchmark_runtime_hashes(benchmark, original)
    measured_boot = json.loads((benchmark / "boot-configuration.json").read_text())
    if measured_boot != boot_configs["64"]:
        raise ValueError("Baseline benchmark boot inputs do not match the runtime being preserved")
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}"
    record = work / "results" / f"baseline-preserved-{stamp}"
    record.mkdir()
    relative_tree = Path("out/preserved") / f"baseline-{stamp}" / "host/linux-x86"
    snapshot = source / relative_tree
    preserved_root = source / "out/preserved"
    preserved_root.mkdir(parents=True, exist_ok=True)
    (preserved_root / ".out-dir").touch(exist_ok=True)
    snapshot.parent.mkdir(parents=True)
    # clonefile provides independent copy-on-write files on the source APFS volume.
    # No hard links: later linker writes must never alter the preserved runtime.
    if sys.platform == "darwin":
        subprocess.run(["/bin/cp", "-cRpP", str(original), str(snapshot)], check=True)
    else:
        shutil.copytree(original, snapshot, symlinks=True)
    close_links(original, snapshot)
    check_runtime_hashes(snapshot, runtime_hashes)
    if {str(bits): boot.boot_configuration(snapshot, bits, HOST_PATH) for bits in bitness} != boot_configs:
        raise ValueError("Cloned baseline boot inputs differ from the measured originals")
    entries = inventory(snapshot)
    write_json(record / "files.json", entries)
    shutil.copytree(benchmark, record / "benchmark")
    dex = work / "results/java-semantics/dex/classes.dex"
    shutil.copy2(dex, record / "semantics.dex")
    if args.source_record:
        shutil.copytree(work / "results" / args.source_record, record / "source-record")
    evidence = {"benchmark": inventory(record / "benchmark")}
    if args.source_record:
        evidence["source-record"] = inventory(record / "source-record")
    write_json(record / "evidence-files.json", evidence)
    commit = subprocess.check_output(
        ["git", "-C", str(source / "art"), "rev-parse", "HEAD"], text=True).strip()
    metadata = {
        "schema": 3, "kind": "preserved-unmodified-art-host", "created_utc": stamp,
        "art_commit": commit, "art_status": status, "image_id": args.image_id,
        "working_out_label": "baseline", "runtime_label": "baseline",
        "snapshot_relative_to_source": str(relative_tree),
        "source_root_on_host": str(source), "work_root_on_host": str(work),
        "record_relative_to_work": str(record.relative_to(work)),
        "original_host_path_in_container": str(HOST_PATH),
        "required_container_cwd": "/src",
        "manifest_sha256": digest(record / "files.json"),
        "semantics_dex_sha256": digest(record / "semantics.dex"),
        "evidence_manifest_sha256": digest(record / "evidence-files.json"),
        "evidence_roots": sorted(evidence),
        "benchmark_runtime_sha256": runtime_hashes,
        "required_bitness": bitness,
        "required_configurations": configurations(bitness),
        "boot_configurations": boot_configs,
        "benchmark_runs": summary["runs"],
        "validation": "pending archive execution; not yet authorized for output reuse",
    }
    write_json(record / "metadata.json", metadata)
    print(record / "metadata.json")


def load_verified_record(path):
    metadata = json.loads(path.read_text())
    if (metadata["schema"] != 3 or metadata["runtime_label"] != "baseline" or
            metadata["working_out_label"] != "baseline" or metadata["art_status"] != ""):
        raise ValueError("Invalid baseline metadata")
    if (metadata["required_bitness"] != list(REQUIRED_BITNESS) or
            metadata["required_configurations"] != configurations(REQUIRED_BITNESS)):
        raise ValueError("Baseline metadata does not require all eight runtime configurations")
    if sorted(metadata["boot_configurations"]) != ["32", "64"]:
        raise ValueError("Baseline metadata lacks both ISA boot configurations")
    for bits in REQUIRED_BITNESS:
        config = metadata["boot_configurations"][str(bits)]
        isa = "x86_64" if bits == 64 else "x86"
        required = [str(boot.IMAGE_DIRECTORY / isa / name) for name in boot.IMAGE_FILES]
        if (config.get("schema") != boot.BOOT_CONFIG_SCHEMA or
                config.get("required_image_files") != required or
                not set(required).issubset(config.get("files_sha256", {}))):
            raise ValueError("Baseline metadata has an incomplete boot-image requirement")
    if digest(path.parent / "files.json") != metadata["manifest_sha256"]:
        raise ValueError("Artifact manifest changed after preservation")
    if digest(path.parent / "semantics.dex") != metadata["semantics_dex_sha256"]:
        raise ValueError("Preserved semantics DEX changed")
    check_evidence(path.parent, metadata)
    return metadata


def verify(args):
    metadata = load_verified_record(args.metadata)
    tree = args.mounted_tree.resolve()
    if inventory(tree) != json.loads((args.metadata.parent / "files.json").read_text()):
        raise ValueError("Mounted baseline does not match its artifact manifest")
    if not (os.statvfs(tree).f_flag & os.ST_RDONLY):
        raise ValueError("Archive smoke test requires a read-only runtime mount")
    if str(tree) != metadata["original_host_path_in_container"] or str(Path.cwd()) != "/src":
        raise ValueError("Archive smoke test must preserve original ART paths and cwd")
    boot_configs = {str(bits): boot.boot_configuration(tree, bits, tree)
                    for bits in metadata["required_bitness"]}
    if boot_configs != metadata["boot_configurations"]:
        raise ValueError("Mounted baseline boot inputs differ from their preserved configuration")
    results = []
    for bits in metadata["required_bitness"]:
        if not (tree / f"bin/dalvikvm{bits}").is_file():
            raise ValueError(f"Missing required archived {bits}-bit runtime")
        for variant in ("release", "debug"):
            for mode in ("interpreter", "jit"):
                name = f"{bits}-{variant}-{mode}"
                env = os.environ.copy()
                env["ANDROID_LOG_TAGS"] = boot.ANDROID_LOG_TAGS
                for key in ("ANDROID_ART_ROOT", "ANDROID_I18N_ROOT", "ANDROID_TZDATA_ROOT"):
                    env.pop(key, None)
                with tempfile.TemporaryDirectory(prefix="arc-baseline-smoke-") as data:
                    env["ANDROID_DATA"] = data
                    (Path(data) / "dalvik-cache" / ("x86_64" if bits == 64 else "x86")).mkdir(parents=True)
                    command = ["bash", str(tree / "bin/art"), f"--{bits}", "--no-compile"]
                    if variant == "debug":
                        command.append("--debug")
                    command += boot_configs[str(bits)]["runtime_flags"]
                    command += ["-Xms64m", "-Xmx64m", "-Xint" if mode == "interpreter" else "-Xusejit:true",
                                "-cp", str(args.metadata.parent / "semantics.dex"), "ArcSemantics"]
                    completed = subprocess.run(command, env=env, capture_output=True, text=True, timeout=150)
                stdout_path = args.metadata.parent / f"{name}.stdout"
                stderr_path = args.metadata.parent / f"{name}.stderr"
                stdout_path.write_text(completed.stdout)
                stderr_path.write_text(completed.stderr)
                try:
                    boot.reject_imageless_fallback(completed.stderr)
                    if completed.returncode:
                        raise ValueError(f"runtime exited {completed.returncode}")
                    warnings = parse_semantics_stdout(completed.stdout, tree, bits, variant, command)
                except ValueError as error:
                    raise ValueError(f"Archived runtime failed {name}: {error}; "
                                     f"inspect {stdout_path} and {stderr_path}") from error
                results.append({"configuration": name, "command": command, "passed": 8,
                                "returncode": completed.returncode,
                                "android_log_tags": env["ANDROID_LOG_TAGS"],
                                "imageless_fallback_checked": True,
                                "launcher_warnings": warnings,
                                "stdout_sha256": digest(stdout_path),
                                "stderr_sha256": digest(stderr_path)})
                print(f"Preserved baseline passed {name}", flush=True)
    verified = {
        "schema": 1, "metadata_sha256": digest(args.metadata),
        "manifest_sha256": metadata["manifest_sha256"], "read_only_execution": True,
        "verified_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "results": results,
    }
    check_execution(args.metadata, metadata, verified)
    write_json(args.metadata.parent / "verified.json", verified)


def reuse(args):
    pointer = json.loads(args.pointer.read_text())
    record = args.work_root / pointer["record_relative_to_work"]
    metadata_path = record / "metadata.json"
    metadata = load_verified_record(metadata_path)
    verified = json.loads((record / "verified.json").read_text())
    check_execution(metadata_path, metadata, verified)
    if pointer["metadata_sha256"] != digest(metadata_path):
        raise ValueError("Preserved baseline has no matching successful execution record")
    if args.out_label != metadata["working_out_label"]:
        raise ValueError("Preserved baseline does not authorize reuse of this output directory")
    snapshot = args.source_root / metadata["snapshot_relative_to_source"]
    if inventory(snapshot) != json.loads((record / "files.json").read_text()):
        raise ValueError("Preserved baseline files changed; refusing incremental reuse")
    print(f"Verified preserved baseline before output reuse: {record}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("prepare")
    create.add_argument("--source-root", type=Path, required=True)
    create.add_argument("--work-root", type=Path, required=True)
    create.add_argument("--image-id", required=True)
    create.add_argument("--source-record")
    check = sub.add_parser("verify")
    check.add_argument("--metadata", type=Path, required=True)
    check.add_argument("--mounted-tree", type=Path, required=True)
    again = sub.add_parser("reuse")
    again.add_argument("--pointer", type=Path, required=True)
    again.add_argument("--source-root", type=Path, required=True)
    again.add_argument("--work-root", type=Path, required=True)
    again.add_argument("--out-label", required=True)
    args = parser.parse_args()
    try:
        {"prepare": prepare, "verify": verify, "reuse": reuse}[args.command](args)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Baseline preservation failed: {error}") from error


if __name__ == "__main__":
    main()
