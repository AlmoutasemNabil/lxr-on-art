#!/usr/bin/env python3
"""Matched fresh-process ART comparison. No build/activation/runtime substitution."""
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import signal
import statistics
import struct
import subprocess
import time
import uuid
import zlib

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "benchmarks/headless-comparison-protocol.json"
SMOKE = ROOT / "experimental/lxr-art/java-smoke"
COMMON_FLAGS = ["-Xint", "-Xusejit:false", "-Xms64m", "-Xmx64m"]
BUILD_PROFILE = {"linux_x86_64": True, "cxx_interpreter": True,
                 "read_barriers": False, "heap_poisoning": False, "tlab": False,
                 "generational": False, "default_collector": "MS"}
MODES = ("stock", "headless")


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


ARITHMETIC = module("paired_arithmetic", ROOT / "tools/validate-benchmarks.py")
BOOT = module("paired_boot", ROOT / "tools/host_art_boot.py")
SMOKE_VERIFY = module("paired_smoke", SMOKE / "verify.py")


def sha256(path):
    return BOOT.digest(Path(path))


def file_record(path, allow_empty=False):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or (not allow_empty and path.stat().st_size == 0):
        raise ValueError(f"missing/empty input: {path}")
    return {"path": str(path), "sha256": sha256(path)}


def verify_file(item):
    if not isinstance(item, dict) or set(item) != {"path", "sha256"}:
        raise ValueError("expected an exact {path, sha256} file receipt")
    if not Path(item["path"]).is_absolute() or file_record(item["path"]) != item:
        raise ValueError(f"input changed or path is not absolute: {item.get('path')}")


def write_json(path, value):
    # Each output directory is exclusive to one run; atomic replacement keeps a
    # valid failure receipt if an external process interrupts execution.
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def dimensions(pilot=False):
    protocol = strict_json(PROTOCOL.read_text())["shared_configuration"]
    if protocol["runtime_flags"] != COMMON_FLAGS or tuple(protocol["workloads"]) != ARITHMETIC.WORKLOADS:
        raise ValueError("protocol changed; review runner before collecting results")
    if pilot:
        return {"pairs": 2, "warmup": 10, "samples": 20, "size": 128}
    result = {"pairs": protocol["fresh_process_pairs_per_workload"],
              "warmup": protocol["warmup_batches"], "samples": protocol["measured_batches"],
              "size": protocol["units_per_batch"]}
    if result != {"pairs": 10, "warmup": 100, "samples": 1000, "size": 1024}:
        raise ValueError("full protocol dimensions changed; review required")
    return result


def schedule(workloads, pairs):
    if not workloads or pairs < 1 or len(set(workloads)) != len(workloads) or any(w not in ARITHMETIC.WORKLOADS for w in workloads):
        raise ValueError("invalid paired schedule")
    result = []
    for workload in workloads:
        for pair in range(1, pairs + 1):
            for mode in (MODES if pair % 2 else tuple(reversed(MODES))):
                result.append({"index": len(result), "workload": workload, "pair": pair,
                               "collector": mode})
    return result


def snapshot(value, mode):
    if not isinstance(value, list) or len(value) != 7 or any(type(v) is not int for v in value):
        raise ValueError("invalid native snapshot")
    if value[:4] != [2, int(mode == "headless"), 1, 1] or value[4] < 0:
        raise ValueError("native ownership/interpreter/non-zygote mismatch")
    if mode == "headless":
        if value[5] <= 0 or value[6] < 0:
            raise ValueError("missing actual headless metrics")
    elif mode != "stock" or value[5:] != [-1, -1]:
        raise ValueError("stock private metrics must be explicitly unavailable")
    return value


def validate_activation(row, mode, run_id):
    for key, expected in {"schema": 1, "event": "activation", "collector": mode, "run_id": run_id}.items():
        if type(row.get(key)) is not type(expected) or row[key] != expected:
            raise ValueError(f"activation mismatch: {key}")
    before, after = (snapshot(row.get(key), mode) for key in ("snapshot_before", "snapshot_after"))
    completed = row.get("native_collection_return")
    if type(completed) is not int or not before[4] < completed <= after[4]:
        raise ValueError("preflight did not advance real completed collections")
    if mode == "headless" and (after[5] <= before[5] or after[6] <= before[6]):
        raise ValueError("preflight allocation/pause counter did not advance")
    return after


def validate_output(text, mode, run_id, workload, config):
    rows = [strict_json(line) for line in text.splitlines() if line.strip()]
    if len(rows) != 3 or any(not isinstance(row, dict) for row in rows):
        raise ValueError("expected activation, exact workload result, then counters")
    activated = validate_activation(rows[0], mode, run_id)
    result, counters = rows[1:]
    if workload == "semantics":
        if result != {"schema": 1, "suite": "arc-java-semantics", "passed": 8, "vm": "Dalvik"}:
            raise ValueError("eight Java semantic cases did not pass")
        timing = None
    else:
        checksum = ARITHMETIC.expected_checksum(workload, config["warmup"] + config["samples"], config["size"])
        timing = ARITHMETIC.validate(result, workload, config["warmup"], config["samples"], config["size"], checksum)
        if result["total_batch_ns"] <= 0:
            raise ValueError("nonpositive total batch time")
        timing["units_per_second"] = config["samples"] * config["size"] * 1e9 / result["total_batch_ns"]
    for key, expected in {"schema": 1, "event": "collector_counters", "collector": mode,
                          "run_id": run_id, "scope": "whole_workload_call",
                          "pause_comparison": "incomplete_stock_metric_unavailable"}.items():
        if type(counters.get(key)) is not type(expected) or counters[key] != expected:
            raise ValueError(f"collector receipt mismatch: {key}")
    before, after, reclaimed = [snapshot(counters.get(key), mode) for key in
                               ("snapshot_before", "snapshot_after", "snapshot_after_reclaim")]
    for earlier, later in ((activated, before), (before, after), (after, reclaimed)):
        if any(later[i] < earlier[i] for i in range(4, 7)):
            raise ValueError("native counters decreased")
    completed = counters.get("reclaim_collection_return")
    if type(completed) is not int or not after[4] < completed <= reclaimed[4]:
        raise ValueError("post-workload reclamation did not advance actual collection count")
    for key in ("runtime_used_bytes_before_reclaim", "runtime_used_bytes_after_reclaim"):
        if type(counters.get(key)) is not int or counters[key] < 0:
            raise ValueError("invalid Runtime memory observation")
    return {"timing": timing, "collections_during_workload_call": after[4] - before[4],
            "pause_ns_during_workload_call": after[6] - before[6] if mode == "headless" else None,
            "allocated_bytes_during_workload_call": after[5] - before[5] if mode == "headless" else None,
            "runtime_used_bytes_before_reclaim": counters["runtime_used_bytes_before_reclaim"],
            "runtime_used_bytes_after_reclaim": counters["runtime_used_bytes_after_reclaim"],
            "counter_scope": "setup, warmup, measured batches, result formatting and snapshot overhead; excludes final explicit reclamation",
            "headless_pause_counter_interval": "SuspendAll entry to immediately before ResumeAll; excludes ResumeAll return overhead"}


def validate_smoke_process(record, text, stderr, mode, identity):
    if type(record.get("exit_code")) is not int or record["exit_code"] != 0 or record.get("timed_out") is not False:
        raise ValueError("smoke process failed/timed out")
    if record.get("input_identity") != identity or record.get("collector") != mode:
        raise ValueError("smoke input/runtime identity does not match timing inputs")
    BOOT.reject_imageless_fallback(stderr)
    # Reject duplicate JSON keys before the shared semantic receipt validator.
    for line in text.splitlines():
        if line.strip(): strict_json(line)
    summary = SMOKE_VERIFY.validate(text, mode)
    if any(type(summary.get(key)) is not int for key in ("schema", "cases", "finalizations")):
        raise ValueError("smoke numeric fields must be integers, not booleans")
    return summary


def validate_build_receipt(receipt, host, variant):
    if receipt.get("schema") != 1 or receipt.get("status") != "built" or receipt.get("compiled") is not True:
        raise ValueError("requires a completed native link receipt")
    if receipt.get("collector_enabled") is not True:
        raise ValueError("native/binding ownership gates remain closed in this build")
    profile = receipt.get("build_profile", {})
    for key, expected in BUILD_PROFILE.items():
        if type(profile.get(key)) is not type(expected) or profile[key] != expected:
            raise ValueError(f"unmatched build profile: {key}")
    name = "art_headless_smoked" if variant == "debug" else "art_headless_smoke"
    expected = {"launcher": host / "bin/art", "dalvikvm": host / "bin/dalvikvm64",
                "runtime": host / "lib64" / ("libartd.so" if variant == "debug" else "libart.so")}
    artifacts = receipt.get("artifacts", {})
    for role in (*expected, "jni"):
        verify_file(artifacts.get(role))
        if role in expected and Path(artifacts[role]["path"]) != expected[role].resolve():
            raise ValueError(f"build receipt selected another {role}")
    if Path(artifacts["jni"]["path"]).name != f"lib{name}.so":
        raise ValueError("JNI release/debug variant mismatch")
    provenance = receipt.get("provenance", {})
    for role in ("native", "core", "binding"):
        verify_file(provenance.get(role))
        strict_json(Path(provenance[role]["path"]).read_text())
    # Additional runtime dependencies can be included by the build producer.
    for item in artifacts.values(): verify_file(item)
    return name


def command(host, variant, boot_flags, jni, jni_name, dex, mode, main, arguments):
    return ["bash", str(host / "bin/art"), "--64", "--no-compile",
            *(["--debug"] if variant == "debug" else []), *boot_flags, *COMMON_FLAGS,
            *(["-XX:MMTkHostTrial"] if mode == "headless" else []),
            f"-Djava.library.path={jni.parent}", f"-Dart.headless.smoke.library={jni_name}",
            "-cp", str(dex), main, *arguments]


def resources(text):
    fields = {}
    for line in text.splitlines():
        if ": " in line:
            key, value = line.strip().rsplit(": ", 1)
            fields[key] = value
    mapping = {"user_seconds": "User time (seconds)", "system_seconds": "System time (seconds)",
               "peak_rss_kib": "Maximum resident set size (kbytes)", "exit_status": "Exit status"}
    result = {}
    for key, field in mapping.items():
        value = int(fields[field]) if key in ("peak_rss_kib", "exit_status") else float(fields[field])
        if not math.isfinite(value) or value < 0: raise ValueError("invalid GNU time resource value")
        result[key] = value
    if result["exit_status"] != 0: raise ValueError("GNU time reported nonzero child exit")
    return result


def run_process(out, argv, env, cwd, timeout, mode, identity, inputs):
    out.mkdir()
    for item in inputs: verify_file(item)
    record = {"schema": 1, "argv": argv, "cwd": str(cwd), "collector": mode,
              "input_identity": identity, "timeout_seconds": timeout, "started_ns": time.time_ns(),
              "status": "running", "timed_out": False,
              "env": {key: env[key] for key in ("ANDROID_HOST_OUT", "ANDROID_BUILD_TOP", "ANDROID_LOG_TAGS", "LC_ALL")}}
    write_json(out / "process.json", record)
    start = time.monotonic_ns()
    child = None
    try:
        with (out / "stdout.jsonl").open("wb") as stdout, (out / "stderr.log").open("wb") as stderr:
            child = subprocess.Popen(["/usr/bin/time", "-v", "-o", str(out / "resources.txt"), *argv],
                                     cwd=cwd, env=env, stdout=stdout, stderr=stderr, start_new_session=True)
            record["pid"] = child.pid
            write_json(out / "process.json", record)
            try:
                record["exit_code"] = child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                record["timed_out"] = True
                os.killpg(child.pid, signal.SIGKILL)
                record["exit_code"] = child.wait()
        if record["exit_code"] != 0 or record["timed_out"]:
            raise ValueError(f"ART process failed: {out}")
        BOOT.reject_imageless_fallback((out / "stderr.log").read_text(errors="replace"))
        record["resources"] = resources((out / "resources.txt").read_text())
        for item in inputs: verify_file(item)
        record["status"] = "exited_zero_unvalidated"
    except BaseException as error:
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            record["exit_code"] = child.returncode
        record["status"] = "failed"
        record["error"] = str(error)
        raise
    finally:
        record["ended_ns"] = time.time_ns()
        record["elapsed_monotonic_ns"] = time.monotonic_ns() - start
        record["outputs"] = {name: file_record(out / name, allow_empty=True) for name in
                             ("stdout.jsonl", "stderr.log", "resources.txt")
                             if (out / name).is_file()}
        write_json(out / "process.json", record)
    return record


def compile_inputs(args):
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=False)
    sources = [ROOT / "benchmarks/java" / f"{name}.java" for name in
               ("ArcBench", "ArcSemantics", "HeadlessReferenceSmoke", "HeadlessBench")]
    payload = SMOKE / "HeadlessLoaderPayload.java"
    record = {"schema": 1, "status": "running", "started_ns": time.time_ns(),
              "workspace_root": str(ROOT), "compiled_root": str(out),
              "sources": [file_record(p) for p in (*sources, payload)],
              "supporting_inputs": [file_record(p) for p in
                                    (Path(__file__), SMOKE / "verify.py", SMOKE / "Android.bp",
                                     SMOKE / "headless_reference_smoke_jni.cc", PROTOCOL,
                                     ROOT / "tools/validate-benchmarks.py", ROOT / "tools/host_art_boot.py")],
              "tools": [file_record(args.jdk / "bin/javac"), file_record(args.jdk / "bin/java"), file_record(args.d8_jar)],
              "commands": [], "scope": "Compilation only; no collector execution"}
    write_json(out / "compilation.json", record)
    try:
        for role, inputs in (("main", sources), ("payload", [payload])):
            classes, dex, headers = out / role / "classes", out / role / "dex", out / role / "jni-headers"
            classes.mkdir(parents=True); dex.mkdir(); headers.mkdir()
            copies = []
            for source in inputs:
                copied = out / role / source.name
                copied.write_bytes(source.read_bytes())
                copies.append(copied)
            commands = [[str(args.jdk / "bin/javac"), "--release", "11", "-Xlint:all", "-h", str(headers),
                         "-d", str(classes), *map(str, copies)],
                        [str(args.jdk / "bin/java"), "-cp", str(args.d8_jar), "com.android.tools.r8.D8", "--min-api", "28", "--output", str(dex)]]
            for index, argv in enumerate(commands):
                if index: argv += [str(p) for p in sorted(classes.glob("*.class"))]
                log_path = out / f"{role}-{index}.log"
                started = time.time_ns()
                with log_path.open("wb") as log:
                    child = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=120)
                record["commands"].append({"argv": argv, "exit_code": child.returncode,
                                           "started_ns": started, "ended_ns": time.time_ns(),
                                           "log": file_record(log_path, allow_empty=True)})
                write_json(out / "compilation.json", record)
                if child.returncode: raise ValueError("Java/DEX compilation failed")
        for item in (*record["sources"], *record["tools"], *record["supporting_inputs"]): verify_file(item)
        record["outputs"] = {role: file_record(out / role / "dex/classes.dex") for role in ("main", "payload")}
        record["copied_sources"] = [file_record(p) for p in sorted(out.glob("*/*.java"))]
        record["class_files"] = [file_record(p) for p in sorted(out.glob("*/classes/*.class"))]
        record["jni_headers"] = [file_record(p) for p in sorted(out.glob("*/jni-headers/*.h"))]
        header = (out / "main/jni-headers/HeadlessReferenceSmoke.h").read_text()
        for signature in ("Signature: (Z)[J", "Signature: (ZZ)J",
                          "Java_HeadlessReferenceSmoke_nativeSnapshot", "Java_HeadlessReferenceSmoke_nativeCollect"):
            if signature not in header: raise ValueError("compiled JNI interface changed")
        record["dex_classes"] = {role: dex_classes(Path(item["path"])) for role, item in record["outputs"].items()}
        expected_main = {"LArcBench;", "LArcSemantics;", "LHeadlessReferenceSmoke;", "LHeadlessBench;"}
        if not expected_main.issubset(record["dex_classes"]["main"]):
            raise ValueError("shared main DEX omitted a required fixture")
        if any(name.startswith("LHeadlessLoaderPayload") for name in record["dex_classes"]["main"]):
            raise ValueError("separate loader payload leaked into main DEX")
        if not record["dex_classes"]["payload"] or any(not name.startswith("LHeadlessLoaderPayload") for name in record["dex_classes"]["payload"]):
            raise ValueError("payload DEX does not contain only the separate payload")
        record["status"] = "compiled_not_executed"
    except BaseException as error:
        record["status"] = "failed"; record["error"] = str(error)
        raise
    finally:
        record["ended_ns"] = time.time_ns()
        write_json(out / "compilation.json", record)
    print(out / "compilation.json")


def dex_classes(path):
    """Inspect actual D8 output without loading or executing any Java class."""
    data = path.read_bytes()
    if len(data) < 112 or data[:4] != b"dex\n" or data[7] != 0:
        raise ValueError("not a standard DEX file")
    def u32(offset):
        if not 0 <= offset <= len(data) - 4: raise ValueError("DEX offset out of range")
        return struct.unpack_from("<I", data, offset)[0]
    if u32(32) != len(data) or u32(36) != 112 or u32(40) != 0x12345678:
        raise ValueError("unexpected DEX header/length/endianness")
    if u32(8) != zlib.adler32(data[12:]) & 0xffffffff or data[12:32] != hashlib.sha1(data[32:]).digest():
        raise ValueError("DEX checksum/signature mismatch")
    string_count, string_offset = u32(56), u32(60)
    type_count, type_offset = u32(64), u32(68)
    class_count, class_offset = u32(96), u32(100)
    result = []
    for index in range(class_count):
        type_index = u32(class_offset + index * 32)
        if type_index >= type_count: raise ValueError("DEX class type outside type table")
        string_index = u32(type_offset + type_index * 4)
        if string_index >= string_count: raise ValueError("DEX descriptor outside string table")
        offset = u32(string_offset + string_index * 4)
        for _ in range(5):
            if offset >= len(data): raise ValueError("truncated DEX string")
            byte = data[offset]; offset += 1
            if byte < 128: break
        else:
            raise ValueError("invalid DEX string length")
        end = data.find(b"\0", offset)
        if end < 0: raise ValueError("unterminated DEX descriptor")
        result.append(data[offset:end].decode("ascii"))
    if len(set(result)) != len(result): raise ValueError("duplicate DEX class")
    return sorted(result)


def verify_compilation(compiled, receipt):
    """Hash-check explicit relative rebinding of a Mac receipt inside Linux.

    Original absolute paths remain unchanged in the frozen receipt. The runner
    accepts only its known fixture layout, never guesses paths by suffix or
    searches other output directories for an artifact with a matching name.
    """
    if type(receipt.get("schema")) is not int or receipt["schema"] != 1 or receipt.get("status") != "compiled_not_executed":
        raise ValueError("DEX compilation did not pass")
    workspace_origin = Path(receipt["workspace_root"])
    compiled_origin = Path(receipt["compiled_root"])
    if not workspace_origin.is_absolute() or not compiled_origin.is_absolute():
        raise ValueError("compilation roots must be absolute")
    expected_sources = {Path("benchmarks/java") / f"{name}.java": "main" for name in
                        ("ArcBench", "ArcSemantics", "HeadlessReferenceSmoke", "HeadlessBench")}
    expected_sources[Path("experimental/lxr-art/java-smoke/HeadlessLoaderPayload.java")] = "payload"
    bound, rebinding = [], []
    def bind(original, current, allow_empty=False):
        value = file_record(current, allow_empty=allow_empty)
        if value["sha256"] != original["sha256"]:
            raise ValueError(f"rebound compilation input changed: {current}")
        if not allow_empty: bound.append(value)
        rebinding.append({"original_path": original["path"], **value})
    seen = set()
    for item in receipt["sources"]:
        relative = Path(item["path"]).relative_to(workspace_origin)
        if relative not in expected_sources or relative in seen:
            raise ValueError("compiled DEX source set differs from the reviewed fixtures")
        seen.add(relative)
        bind(item, ROOT / relative)
        bind(item, compiled / expected_sources[relative] / relative.name)
    if seen != set(expected_sources): raise ValueError("missing common DEX source")
    expected_support = {Path("tools/run-headless-comparison.py"), Path("tools/validate-benchmarks.py"),
                        Path("tools/host_art_boot.py"),
                        Path("benchmarks/headless-comparison-protocol.json"),
                        *(Path("experimental/lxr-art/java-smoke") / name for name in
                          ("verify.py", "Android.bp", "headless_reference_smoke_jni.cc"))}
    seen_support = set()
    for item in receipt["supporting_inputs"]:
        relative = Path(item["path"]).relative_to(workspace_origin)
        if relative not in expected_support or relative in seen_support:
            raise ValueError("unexpected compilation support input")
        seen_support.add(relative)
        bind(item, ROOT / relative)
    if seen_support != expected_support: raise ValueError("missing compiler/receipt support inputs")
    commands = receipt.get("commands", [])
    if len(commands) != 4 or any(type(c.get("exit_code")) is not int or c["exit_code"] != 0 for c in commands):
        raise ValueError("missing successful javac/D8 compilation receipts")
    expected_logs = {"main-0.log", "main-1.log", "payload-0.log", "payload-1.log"}
    seen_logs = set()
    for command_receipt in commands:
        log = command_receipt["log"]
        relative = Path(log["path"]).relative_to(compiled_origin)
        if relative.as_posix() not in expected_logs or relative.as_posix() in seen_logs:
            raise ValueError("unexpected compilation log path")
        seen_logs.add(relative.as_posix())
        bind(log, compiled / relative, allow_empty=True)
    if set(receipt.get("outputs", {})) != {"main", "payload"}:
        raise ValueError("unexpected DEX output roles")
    for role in ("main", "payload"):
        item = receipt["outputs"][role]
        relative = Path(item["path"]).relative_to(compiled_origin)
        if relative != Path(role) / "dex/classes.dex": raise ValueError("unexpected DEX output layout")
        current = compiled / relative
        bind(item, current)
        if dex_classes(current) != receipt["dex_classes"][role]:
            raise ValueError("actual DEX class inventory differs from compile receipt")
    return bound, rebinding


def report_pairs(rows, config):
    result = {}
    for workload in dict.fromkeys(row["workload"] for row in rows):
        pairs = []
        for pair in range(1, config["pairs"] + 1):
            found = [r for r in rows if r["workload"] == workload and r["pair"] == pair]
            if len(found) != 2 or {r["collector"] for r in found} != set(MODES):
                raise ValueError("incomplete/duplicate pair")
            a, b = ({r["collector"]: r for r in found}[mode] for mode in MODES)
            ratios = {key: b["validation"]["timing"][key] / a["validation"]["timing"][key]
                      if a["validation"]["timing"][key] else None
                      for key in ("total_batch_ns", "p50_batch_ns", "p95_batch_ns", "p99_batch_ns", "max_batch_ns")}
            pairs.append({"pair": pair, "stock": a, "headless": b, "headless_over_stock_batch_ratios": ratios})
        ratios = [p["headless_over_stock_batch_ratios"]["total_batch_ns"] for p in pairs]
        result[workload] = {"pairs": pairs, "median_headless_over_stock_batch_time": statistics.median(ratios),
                            "min_pair_ratio": min(ratios), "max_pair_ratio": max(ratios),
                            "ratio_interpretation": "below 1 is lower whole-batch time; above 1 is regression"}
    return result


def run_comparison(args):
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise ValueError("actual comparisons require the Linux x86_64 host ART environment")
    version = subprocess.check_output(["/usr/bin/time", "--version"], text=True, stderr=subprocess.STDOUT)
    if "GNU" not in version: raise ValueError("GNU /usr/bin/time is required")
    host, compiled = args.host_out.resolve(strict=True), args.compiled_dir.resolve(strict=True)
    source_root = args.source_root.resolve(strict=True)
    if not source_root.is_dir(): raise ValueError("source root must be a directory")
    build = strict_json(args.build_receipt.read_text())
    jni_name = validate_build_receipt(build, host, args.variant)
    compilation = strict_json((compiled / "compilation.json").read_text())
    compiled_inputs, rebinding = verify_compilation(compiled, compilation)
    dex = compiled / "main/dex/classes.dex"; payload = compiled / "payload/dex/classes.dex"
    jni = Path(build["artifacts"]["jni"]["path"])
    config = dimensions(args.pilot)
    workloads = args.workload or list(ARITHMETIC.WORKLOADS)
    if not args.pilot and workloads != list(ARITHMETIC.WORKLOADS):
        raise ValueError("full protocol requires all seven workloads; use --pilot for a subset")
    order = schedule(workloads, config["pairs"])
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=False)
    boot = BOOT.boot_configuration(host, 64)
    write_json(out / "boot-configuration.json", boot)
    inputs = [*build["artifacts"].values(), *build["provenance"].values(), *compiled_inputs,
              file_record(compiled / "compilation.json"), file_record(args.build_receipt), file_record(PROTOCOL),
              file_record(__file__), file_record(ROOT / "tools/validate-benchmarks.py"),
              file_record(ROOT / "tools/host_art_boot.py"), file_record(SMOKE / "verify.py"), file_record("/usr/bin/time")]
    identity = hashlib.sha256(json.dumps({"inputs": inputs, "boot": boot, "variant": args.variant,
                                         "flags": COMMON_FLAGS}, sort_keys=True).encode()).hexdigest()
    env = dict(os.environ)
    for key in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "ANDROID_DATA", "ART_TEST_DATA", "LD_PRELOAD", "LD_AUDIT", "LD_LIBRARY_PATH"):
        env.pop(key, None)
    env.update(ANDROID_HOST_OUT=str(host), ANDROID_BUILD_TOP=str(source_root),
               ANDROID_LOG_TAGS="*:w", LC_ALL="C")
    record = {"schema": 1, "status": "running_preflights", "pilot": args.pilot, "dimensions": config,
              "input_identity": identity, "inputs": inputs, "build_profile": build["build_profile"],
              "compilation_rebinding": rebinding,
              "execution_profile": {"common_flags": COMMON_FLAGS, "headless_only_flag": "-XX:MMTkHostTrial", "forced_interpreter": True, "runtime_compiler": False},
              "schedule": order, "preflights": {}, "measurements": [], "started_ns": time.time_ns(),
              "pause_comparison": "incomplete_stock_metric_unavailable", "gnu_time_version": version,
              "environment": {"platform": platform.platform(), "uname": list(platform.uname())}}
    for path in ("/proc/cpuinfo", "/proc/meminfo", "/proc/loadavg", "/proc/self/cgroup",
                 "/proc/self/mountinfo", "/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/cpuset.cpus.effective"):
        if Path(path).is_file(): (out / (path.strip("/").replace("/", "-") + ".before.txt")).write_text(Path(path).read_text())
    write_json(out / "build-receipt.json", build)
    for role, item in build["provenance"].items():
        if role not in ("native", "core", "binding"):
            raise ValueError("unexpected provenance role")
        (out / f"provenance-{role}.json").write_bytes(Path(item["path"]).read_bytes())
    write_json(out / "compilation.json", compilation)
    write_json(out / "comparison.json", record)
    def launch(name, mode, main, arguments):
        argv = command(host, args.variant, boot["runtime_flags"], jni, jni_name, dex, mode, main, arguments)
        # ART's launcher creates android-data$$ beneath its working directory.
        # The source tree may be mounted read-only; keep per-process data in the
        # writable result directory while ANDROID_BUILD_TOP names the sources.
        process = run_process(out / name, argv, env, out / name, args.timeout, mode, identity, inputs)
        return process, (out / name / "stdout.jsonl").read_text(), (out / name / "stderr.log").read_text(errors="replace")
    def mark_validated(name, process, summary):
        process["status"] = "passed_actual_" + process["collector"] + "_art"
        process["validation"] = summary
        write_json(out / name / "process.json", process)
    try:
        # Complete both exact-mode correctness receipts before launching ANY
        # timed workload. These processes use the identical runtime/JNI/DEX set.
        for mode in MODES:
            process, text, stderr = launch(f"smoke-{mode}", mode, "HeadlessReferenceSmoke", [mode, str(payload)])
            summary = validate_smoke_process(process, text, stderr, mode, identity)
            mark_validated(f"smoke-{mode}", process, summary)
            record["preflights"][f"smoke-{mode}"] = {"process": f"smoke-{mode}/process.json", "summary": summary}
            run_id = "semantics_" + uuid.uuid4().hex
            process, text, _ = launch(f"semantics-{mode}", mode, "HeadlessBench", [mode, "semantics", "0", "1", "1", run_id])
            semantic_result = validate_output(text, mode, run_id, "semantics", config)
            mark_validated(f"semantics-{mode}", process, semantic_result)
            record["preflights"][f"semantics-{mode}"] = {"process": f"semantics-{mode}/process.json", "status": "passed"}
            write_json(out / "comparison.json", record)
        record["status"] = "running_timing"
        for entry in order:
            name = f"{entry['index']:03d}-{entry['workload']}-{entry['pair']:02d}-{entry['collector']}"
            run_id = uuid.uuid4().hex
            argv = [entry["collector"], entry["workload"], str(config["warmup"]), str(config["samples"]), str(config["size"]), run_id]
            process, text, _ = launch(name, entry["collector"], "HeadlessBench", argv)
            validated = validate_output(text, entry["collector"], run_id, entry["workload"], config)
            mark_validated(name, process, validated)
            record["measurements"].append({**entry, "process": name + "/process.json", "run_id": run_id,
                                           "started_ns": process["started_ns"], "ended_ns": process["ended_ns"],
                                           "resources": process["resources"], "validation": validated})
            write_json(out / "comparison.json", record)
        for item in inputs: verify_file(item)
        if BOOT.boot_configuration(host, 64) != boot: raise ValueError("boot inputs changed during comparison")
        record["per_workload"] = report_pairs(record["measurements"], config)
        record["status"] = "passed_pilot_not_performance_conclusion" if args.pilot else "passed_matched_batch_comparison"
        record["interpretation"] = "Whole-batch latency and throughput on Linux host ART; no device/frame/energy claim or combined workload score. Native counters cover setup/warmup/formatting too; stock pause metric unavailable. Runtime retained-memory observations include all live runtime state."
    except BaseException as error:
        record["status"] = "failed"; record["error"] = str(error)
        raise
    finally:
        record["ended_ns"] = time.time_ns()
        for path in ("/proc/meminfo", "/proc/loadavg"):
            if Path(path).is_file(): (out / (path.strip("/").replace("/", "-") + ".after.txt")).write_text(Path(path).read_text())
        write_json(out / "comparison.json", record)
    print(out / "comparison.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prepare = sub.add_parser("compile", help="Compile shared Java/DEX inputs only")
    prepare.add_argument("--jdk", type=Path, required=True)
    prepare.add_argument("--d8-jar", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    run = sub.add_parser("run", help="Run real exact-mode smoke tests, then paired timing")
    for key in ("host-out", "compiled-dir", "build-receipt", "source-root", "output"):
        run.add_argument("--" + key, type=Path, required=True)
    run.add_argument("--variant", choices=("release", "debug"), default="release")
    run.add_argument("--pilot", action="store_true")
    run.add_argument("--workload", action="append", choices=ARITHMETIC.WORKLOADS)
    run.add_argument("--timeout", type=int, default=300)
    plan = sub.add_parser("schedule", help="Print scheduling metadata only; no benchmark results")
    plan.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if args.action == "compile": compile_inputs(args)
    elif args.action == "schedule":
        config = dimensions(args.pilot)
        print(json.dumps({"scope": "schedule only; no execution or measurements", "dimensions": config,
                          "schedule": schedule(ARITHMETIC.WORKLOADS, config["pairs"])}, indent=2))
    else:
        if not 1 <= args.timeout <= 600: parser.error("timeout must be 1..600 seconds per process")
        run_comparison(args)


if __name__ == "__main__":
    main()
