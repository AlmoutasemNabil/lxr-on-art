#!/usr/bin/env python3
"""Generate isolated relative-location ART test images, then run fresh host tests.

The caller mounts generated/javalib read-only over the installed image directory
in a separate test container. This tool never replaces the installed images and
never invokes a build. Java benchmark containers must retain the original images.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time

import host_art_boot


ISAS = {32: "x86", 64: "x86_64"}
RUNNERS = {"art_runtime_tests": "isolated", "art_rc_snapshot_tests": "isolated",
           "art_rc_graph_tests": "stock", "art_rc_root_adapter_tests": "isolated"}
OUTPUT_FLAGS = ("--write-invocation-to", "--oat-symbols", "--oat-file",
                "--oat-location", "--image")
VALUE_FLAGS = set(OUTPUT_FLAGS) | {
    "--profile-file", "--base", "--preloaded-classes", "--dex-file",
    "--dex-location", "--image-format", "--instruction-set", "--android-root",
    "--no-inline-from", "--compiler-filter",
}
BOOL_FLAGS = {"--avoid-storing-invocation", "--generate-debug-info",
              "--generate-build-id", "--force-determinism",
              "--abort-on-hard-verifier-error", "--generate-mini-debug-info"}


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def file_record(path, *, allow_empty=False):
    path = Path(path)
    if not path.is_file() or (not allow_empty and path.stat().st_size == 0):
        raise ValueError(f"Missing or empty input/output file: {path}")
    return {"path": str(path), "sha256": sha256(path)}


def retain_xml(original, archive):
    """Retain exact completed-run bytes without replacing mutable XML evidence."""
    source = Path(original["path"])
    with source.open("rb") as incoming, archive.open("xb") as retained:
        shutil.copyfileobj(incoming, retained)
    result = file_record(archive)
    if result["sha256"] != original["sha256"]:
        raise ValueError(f"Retained XML hash differs from completed run: {archive}")
    verify_files([original])
    return result


def write_json(path, record):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(path)


def under(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def roots(source, out):
    source, out = source.resolve(strict=True), out.resolve(strict=True)
    if not under(out, source) or out == source:
        raise ValueError("OUT_DIR must be strictly inside the source root")
    host = out / "host/linux-x86"
    if not host.is_dir():
        raise ValueError(f"Installed host tree is missing: {host}")
    support = host / "testcases/art_common/out/host/linux-x86/apex"
    if support.exists():
        raise ValueError(f"Alternate test boot-classpath root takes precedence: {support}; "
                         "this pinned-layout helper requires the installed host root")
    return source, out, host


def fresh_directory(path, source):
    path = path.absolute()
    if path.resolve() != path or under(path, source):
        raise ValueError("Record directory must be outside the source tree without symlinks")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()  # Never reuse or delete an earlier record.
    return path


def image_inventory(javalib):
    result = {}
    for isa in ISAS.values():
        for name in host_art_boot.IMAGE_FILES:
            path = javalib / isa / name
            result[f"{isa}/{name}"] = file_record(path)["sha256"]
    return result


def ordered_jars(host):
    return [host / relative for relative in host_art_boot.BOOT_JARS]


def extract_argv(command, executable):
    """Read only dex2oat argv; never execute Ninja's mkdir/rm/shell wrapper."""
    words = shlex.split(command)
    starts = [i for i, word in enumerate(words) if word == str(executable)]
    if len(starts) != 1:
        raise ValueError("Expected exactly one installed dex2oatd command")
    start = starts[0]
    try:
        end = words.index("||", start)
    except ValueError as error:
        raise ValueError("Unrecognized pinned Ninja dex2oat shell wrapper") from error
    argv = words[start:end]
    if any(word in {";", "&&", "|", "&", ">", "<"} for word in argv):
        raise ValueError("Unexpected shell operator in dex2oat arguments")
    return argv


def rewrite_argv(original, source, host, generated, isa):
    if original[0] != str(host / "bin/dex2oatd"):
        raise ValueError("Generator is not the installed dex2oatd")
    values = {}
    index = 1
    while index < len(original):
        arg = original[index]
        if arg == "--runtime-arg":
            index += 1
            if index >= len(original) or not re.fullmatch(r"-Xm[sx][0-9]+[kmgKMG]?", original[index]):
                raise ValueError("Unexpected generator runtime argument")
        elif arg in BOOL_FLAGS:
            pass
        elif "=" in arg and arg.split("=", 1)[0] in VALUE_FLAGS:
            key, value = arg.split("=", 1)
            values.setdefault(key, []).append(value)
        else:
            raise ValueError(f"Unsupported generated dex2oat argument: {arg}")
        index += 1
    expected_locations = [str(path) for path in ordered_jars(host)]
    if values.get("--dex-location") != expected_locations:
        raise ValueError("Generated image does not use the expected absolute seven-JAR order")
    if values.get("--instruction-set") != [isa]:
        raise ValueError("Generated image has unexpected instruction set")
    dex_files = values.get("--dex-file", [])
    if len(dex_files) != len(expected_locations) or any(not Path(p).is_absolute() for p in dex_files):
        raise ValueError("Expected exactly seven physical dex inputs")
    for key in OUTPUT_FLAGS:
        if len(values.get(key, [])) != 1:
            raise ValueError(f"Expected exactly one {key} output")
    replacements = {
        "--write-invocation-to": generated / "javalib" / isa / "boot.invocation",
        "--oat-symbols": generated / "unstripped" / isa / "boot.oat",
        "--oat-file": generated / "javalib" / isa / "boot.oat",
        # Symbolic oat/image locations omit ISA; ART inserts it when opening.
        "--oat-location": generated / "javalib/boot.oat",
        "--image": generated / "javalib" / isa / "boot.art",
    }
    result, changes = [], []
    for arg in original:
        key, sep, value = arg.partition("=")
        replacement = arg
        if sep and key in replacements:
            replacement = key + "=" + str(replacements[key])
        elif key == "--dex-location":
            replacement = key + "=" + str(Path(value).relative_to(source))
        result.append(replacement)
        if replacement != arg:
            changes.append({"old": arg, "new": replacement})
    if len(changes) != 12:
        raise ValueError("Expected exactly seven logical locations and five output changes")
    inputs = [Path(original[0])]
    for key in ("--dex-file", "--profile-file", "--preloaded-classes"):
        for value in values.get(key, []):
            path = Path(value)
            inputs.append(path if path.is_absolute() else source / path)
    for physical, installed in zip(dex_files, ordered_jars(host)):
        if sha256(physical) != sha256(installed):
            raise ValueError(f"Physical and installed boot JAR differ: {physical}, {installed}")
    return result, changes, [file_record(path) for path in inputs]


def verify_files(records):
    for record in records:
        if file_record(record["path"])["sha256"] != record["sha256"]:
            raise ValueError(f"File changed since capture: {record['path']}")


def controlled_environment(source, out, host):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("GTEST_", "ART_TEST_")) and key not in {
               "LD_PRELOAD", "LD_LIBRARY_PATH", "ANDROID_DATA", "ART_TEST_DATA", "BOOTCLASSPATH",
               "DEX2OATBOOTCLASSPATH", "DEX2OATBOOTCLASSPATH_LOCATIONS",
               "ART_TOOLS_BUILD_VAR_CACHE", "D8", "SMALI", "JASMIN"}}
    env.update({
        "ANDROID_BUILD_TOP": str(source), "ANDROID_HOST_OUT": str(host),
        "ANDROID_ROOT": str(host), "OUT_DIR": str(out),
        "ANDROID_ART_ROOT": str(host / "apex/com.android.art"),
        "ANDROID_I18N_ROOT": str(host / "com.android.i18n"),
        "ANDROID_TZDATA_ROOT": str(host / "com.android.tzdata"),
        "ANDROID_LOG_TAGS": "*:w", "TMPDIR": str(out / "soong/.temp"),
    })
    return env


def recorded_environment(env):
    return {key: env[key] for key in ("ANDROID_BUILD_TOP", "ANDROID_HOST_OUT", "ANDROID_ROOT",
            "OUT_DIR", "ANDROID_ART_ROOT", "ANDROID_I18N_ROOT", "ANDROID_TZDATA_ROOT",
            "ANDROID_LOG_TAGS", "TMPDIR")}


def logged_run(argv, cwd, env, path):
    started = time.time_ns()
    with path.open("xb") as log:
        status = subprocess.run(argv, cwd=cwd, env=env, stdout=log,
                                stderr=subprocess.STDOUT, check=False).returncode
    return {"started_ns": started, "ended_ns": time.time_ns(),
            "exit_code": status, "log": file_record(path, allow_empty=True)}


def generate(args):
    source, out, host = roots(args.source_root, args.out_dir)
    record_dir = fresh_directory(args.record_dir, source)
    generated = record_dir / "generated"
    original_images = image_inventory(host / host_art_boot.IMAGE_DIRECTORY)
    jars = [file_record(path) for path in ordered_jars(host)]
    ninja = source / "prebuilts/build-tools/linux-x86/bin/ninja"
    if args.ninja_file is None:
        choices = sorted(out.glob("combined-*.ninja"), key=lambda p: p.stat().st_mtime_ns)
        if not choices:
            raise ValueError("No generated combined Ninja file; build dependencies first")
        ninja_file = choices[-1]
    else:
        ninja_file = args.ninja_file.resolve(strict=True)
    if not under(ninja_file, out):
        raise ValueError("Ninja file must be in the selected output directory")
    record = {"schema": 1, "complete": False, "source_root": str(source), "out_dir": str(out),
              "host_out": str(host), "created_ns": time.time_ns(), "commands": {},
              "original_images": original_images, "installed_jars": jars,
              "ninja": file_record(ninja), "ninja_file": file_record(ninja_file),
              "mount": {"source": str(generated / "javalib"),
                        "destination": str(host / host_art_boot.IMAGE_DIRECTORY),
                        "readonly": True}, "policy": "relative locations for native tests only"}
    record_path = record_dir / "images.json"
    write_json(record_path, record)
    env = controlled_environment(source, out, host)
    for isa in ISAS.values():
        target = out / "soong/dexpreopt_x86_64/dex_artjars/linux_glibc/apex/art_boot_images/javalib" / isa / "boot.art"
        query = [str(ninja), "-f", str(ninja_file), "-t", "commands", "-s", str(target)]
        command = subprocess.check_output(query, cwd=source, text=True)
        (record_dir / f"ninja-command-{isa}.txt").write_text(command)
        original = extract_argv(command, host / "bin/dex2oatd")
        argv, changes, inputs = rewrite_argv(original, source, host, generated, isa)
        for directory in (generated / "javalib" / isa, generated / "unstripped" / isa):
            directory.mkdir(parents=True)
        entry = {"query_argv": query, "original_argv": original, "argv": argv,
                 "changes": changes, "inputs": inputs, "cwd": str(source),
                 "env": recorded_environment(env)}
        execution = ["timeout", "--foreground", "-k", "30s", "600s"] + argv
        entry["execution_argv"] = execution
        record["commands"][isa] = entry
        write_json(record_path, record)
        print(f"Generating isolated {isa} gtest images", file=sys.stderr, flush=True)
        entry.update(logged_run(execution, source, env, record_dir / f"generate-{isa}.log"))
        write_json(record_path, record)
        if entry["exit_code"] != 0:
            raise ValueError(f"dex2oat failed; see {entry['log']['path']}")
        verify_files(inputs)
    if image_inventory(host / host_art_boot.IMAGE_DIRECTORY) != original_images:
        raise ValueError("Original installed boot images changed during generation")
    verify_files(jars)
    record["generated_images"] = image_inventory(generated / "javalib")
    record["complete"] = True
    record["completed_ns"] = time.time_ns()
    write_json(record_path, record)
    print(record_path)


def validate_overlay(images_path, source, out, host):
    record = json.loads(images_path.read_text())
    if (record.get("schema") != 1 or record.get("complete") is not True
            or record.get("source_root") != str(source) or record.get("out_dir") != str(out)
            or record.get("host_out") != str(host)):
        raise ValueError("Image record is incomplete or belongs to another source/output tree")
    destination = host / host_art_boot.IMAGE_DIRECTORY
    if record.get("mount") != {"source": str(images_path.parent / "generated/javalib"),
                               "destination": str(destination), "readonly": True}:
        raise ValueError("Image record mount paths do not match")
    if image_inventory(destination) != record["generated_images"]:
        raise ValueError("Generated images are not installed at the test mount destination")
    # Require a read-only filesystem at the mount; never run against writable originals.
    if not os.statvfs(destination).f_flag & os.ST_RDONLY:
        raise ValueError("Gtest image overlay must be mounted read-only")
    verify_files(record["installed_jars"])
    for entry in record["commands"].values():
        verify_files(entry["inputs"])
    return record


def run_test_cache(path, source, out, host):
    text = path.read_text()
    values = {}
    valid_lines = []
    for line in text.splitlines():
        # Upstream _dump_cache() prints an already newline-terminated cache,
        # adding a blank line which its own _build_dict() cannot consume.
        if not line.strip():
            continue
        match = re.fullmatch(r"([A-Z0-9_]+)='([^'\n]*)'", line)
        if match is None or match[1] in values:
            raise ValueError("Malformed or duplicate run-test build variable")
        values[match[1]] = match[2]
        valid_lines.append(line)
    var_list = source / "art/tools/build/var_list"
    expected = {line.strip() for line in var_list.read_text().splitlines()
                if line.strip() and not line.lstrip().startswith("#")}
    if set(values) != expected:
        raise ValueError("Run-test cache does not match the checked-out build-variable list")
    for key, wanted in (("HOST_OUT_EXECUTABLES", host / "bin"), ("SOONG_OUT_DIR", out / "soong")):
        path_value = Path(values[key])
        actual = path_value if path_value.is_absolute() else source / path_value
        if actual.resolve() != wanted.resolve():
            raise ValueError(f"Run-test cache selects another output tree: {key}")
    if values.get("HOST_PREFER_32_BIT") == "true":
        raise ValueError("Run-test cache must support both host widths")
    java_bin = Path(values["ANDROID_JAVA_TOOLCHAIN"])
    java_bin = java_bin if java_bin.is_absolute() else source / java_bin
    if not (java_bin / "javac").is_file():
        raise ValueError("Recorded Java toolchain is missing")
    return "\n".join(valid_lines) + "\n"


def verify_run_test(csv_path, log_path, test):
    expected_fields = ["target", "run", "prebuild", "compiler", "relocate", "trace", "gc",
                       "jni", "image", "debuggable", "jvmti", "test", "address_size", "result"]
    with csv_path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != expected_fields:
            raise ValueError("Unexpected run-test CSV header")
        rows = list(reader)
    compilers = {"optimizing", "jit", "interpreter", "interp-ac", "speed-profile"}
    configurations = set()
    passed, skipped = 0, []
    for row in rows:
        fixed = {"target": "host", "run": "debug", "prebuild": "prebuild",
                 "relocate": "no-relocate", "trace": "ntrace", "gc": "cms",
                 "jni": "checkjni", "image": "picimage", "debuggable": "ndebuggable",
                 "jvmti": "no-jvmti", "test": test}
        if any(row.get(key) != value for key, value in fixed.items()):
            raise ValueError("Unexpected run-test configuration")
        configuration = (row["compiler"], row["address_size"])
        if configuration in configurations or row["result"] not in {"PASS", "SKIP"}:
            raise ValueError("Duplicate, failed, or malformed run-test result")
        configurations.add(configuration)
        if row["result"] == "PASS":
            passed += 1
        else:
            skipped.append(row)
    if configurations != {(compiler, bits) for compiler in compilers for bits in ("32", "64")}:
        raise ValueError("Run-test did not cover the expected ten host configurations")
    if not passed or {row["address_size"] for row in rows if row["result"] == "PASS"} != {"32", "64"}:
        raise ValueError("Run-test needs successful execution on both host widths")
    text = log_path.read_text(errors="replace")
    totals = re.findall(r"(?m)^(\d+)/(\d+) \(\d+%\) tests? passed\.$", text)
    if totals != [(str(passed), str(len(rows)))]:
        raise ValueError("Run-test stdout total does not match its CSV results")
    return {"passed": passed, "skipped": skipped, "configurations": rows,
            "csv": file_record(csv_path)}


def run(args):
    source, out, host = roots(args.source_root, args.out_dir)
    images_path = args.images_record.resolve(strict=True)
    images = validate_overlay(images_path, source, out, host)
    if args.jobs < 1 or args.jobs > 64:
        raise ValueError("jobs must be between 1 and 64")
    if (not args.module and not args.run_test) or len(set(args.module)) != len(args.module):
        raise ValueError("Supply distinct gtest modules")
    for module in args.module:
        if module not in RUNNERS:
            raise ValueError(f"Unsupported module name: {module}")
    # Fail setup before any long-running tests. A focused run-test retry uses
    # an empty module list and cannot move or rerun earlier native results.
    cache, canonical_cache = None, None
    if args.run_test:
        if not re.fullmatch(r"[0-9]{3,4}-[A-Za-z0-9_.-]+", args.run_test):
            raise ValueError("run-test must be one exact numbered test name")
        cache = args.run_test_build_vars or images_path.parent.parent / "run-test-build-vars.txt"
        canonical_cache = run_test_cache(cache, source, out, host)
    record_dir = fresh_directory(args.record_dir, source)
    tools = Path(__file__).resolve().parent
    env = controlled_environment(source, out, host)
    Path(env["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    summary = {"schema": 1, "complete": False, "source_root": str(source),
               "out_dir": str(out), "images_record": file_record(images_path), "modules": [],
               "scope": "gtests_with_optional_run_test" if args.module else "run_test_only"}
    summary_path = record_dir / "run-summary.json"
    write_json(summary_path, summary)
    for module in args.module:
        module_dir = record_dir / module
        module_dir.mkdir()
        receipt_path = Path(subprocess.check_output([
            sys.executable, str(tools / "prepare-gtest-rerun.py"), str(out), module,
            "--archive-root", str(module_dir / "prior-results")], text=True).strip())
        receipt = json.loads(receipt_path.read_text())
        packaging = Path(receipt["packaging_dir"])
        packaging.mkdir(parents=True, exist_ok=True)
        record = {"schema": 1, "module": module, "out_dir": str(out),
                  "fresh_receipt": file_record(receipt_path), "runs": [],
                  "images_record": file_record(images_path)}
        record_path = module_dir / "run-record.json"
        write_json(record_path, record)
        for bits in ISAS:
            binary = host / ("nativetest" if bits == 32 else "nativetest64") / module / module
            binary_record = file_record(binary)
            xml = packaging / f"{module}{bits}.xml"
            if xml.exists():
                raise ValueError(f"Fresh XML unexpectedly already exists: {xml}")
            argv = [str(binary)] + ([f"-j{args.jobs}"] if RUNNERS[module] == "isolated" else [])
            argv += ["--gtest_color=no", "--gtest_print_time=1",
                    f"--gtest_output=xml:{xml}"]
            execution = ["timeout", "--foreground", "-k", "120s", "2400s",
                         str(host / "bin/signal_dumper"), "-s", "15"] + argv
            entry = {"bits": bits, "argv": argv, "execution_argv": execution,
                     "cwd": str(source), "env": recorded_environment(env),
                     "binary": binary_record, "runner": RUNNERS[module]}
            print(f"Running {module}{bits}; log={module_dir / f'run-{bits}.log'}",
                  file=sys.stderr, flush=True)
            entry.update(logged_run(execution, source, env, module_dir / f"run-{bits}.log"))
            if xml.exists():
                entry["xml"] = file_record(xml)
                entry["xml_archive"] = retain_xml(entry["xml"], module_dir / f"run-{bits}.xml")
            record["runs"].append(entry)
            write_json(record_path, record)
            if entry["exit_code"] != 0:
                raise ValueError(f"{module}{bits} failed; see {entry['log']['path']}")
            verify_files([binary_record])
        verification = [sys.executable, str(tools / "verify-gtest-xml.py"), str(out), module,
                        "--fresh-receipt", str(receipt_path), "--run-record", str(record_path)]
        result = logged_run(verification, source, env, module_dir / "verification.log")
        if result["exit_code"] != 0:
            raise ValueError(f"Gtest evidence verification failed; see {result['log']['path']}")
        for entry in record["runs"]:
            # Keep the original path/hash and its freshness validation intact.
            # The additive archive survives a later run replacing packaging XML.
            verify_files([entry["xml"], entry["xml_archive"]])
        summary["modules"].append({"module": module, "record": file_record(record_path),
                                   "verification": result})
        write_json(summary_path, summary)
    if args.run_test:
        env["ART_TOOLS_BUILD_VAR_CACHE"] = canonical_cache
        normalized_cache = record_dir / "run-test-build-vars.normalized.txt"
        normalized_cache.write_text(canonical_cache)
        csv_path = record_dir / "run-test.csv"
        argv = [sys.executable, str(source / "art/test.py"), "--host", "-r", "--verbose",
                "--no-build-dependencies", "--csv-results", str(csv_path),
                "-j", str(args.jobs), "-t", args.run_test]
        result = {"argv": argv, "cwd": str(source), "env": recorded_environment(env)}
        result["build_vars"] = file_record(cache)
        result["normalized_build_vars"] = file_record(normalized_cache)
        result.update(logged_run(argv, source, env, record_dir / "run-test.log"))
        summary["run_test"] = result
        write_json(summary_path, summary)
        if result["exit_code"] != 0:
            raise ValueError(f"run-test failed; see {result['log']['path']}")
        result["verification"] = verify_run_test(csv_path, Path(result["log"]["path"]), args.run_test)
        write_json(summary_path, summary)
    if image_inventory(host / host_art_boot.IMAGE_DIRECTORY) != images["generated_images"]:
        raise ValueError("Read-only image overlay changed during tests")
    summary["complete"] = True
    summary["completed_ns"] = time.time_ns()
    write_json(summary_path, summary)
    print(summary_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("generate", "run", "run-test"):
        child = sub.add_parser(command)
        child.add_argument("--source-root", type=Path, required=True)
        child.add_argument("--out-dir", type=Path, required=True)
        child.add_argument("--record-dir", type=Path, required=True)
        if command == "generate":
            child.add_argument("--ninja-file", type=Path)
        else:
            child.add_argument("--images-record", type=Path, required=True)
            if command == "run":
                child.add_argument("--module", action="append", required=True)
            else:
                child.set_defaults(module=[])
            child.add_argument("--jobs", type=int, default=4)
            child.add_argument("--run-test", "--test", dest="run_test", required=command == "run-test")
            child.add_argument("--run-test-build-vars", type=Path)
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Run inside the Linux build/test container")
    {"generate": generate, "run": run, "run-test": run}[args.command](args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"Host gtest setup/run failed: {error}")
