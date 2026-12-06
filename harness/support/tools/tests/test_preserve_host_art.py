#!/usr/bin/env python3
"""Small filesystem fixtures; ART execution/read-only mounts are simulated.

Run with: python3 -m unittest discover -s tools/tests -p test_preserve_host_art.py -v
These tests never build or execute ART and do not access the real source tree.
"""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import subprocess
import tempfile
import unittest
from unittest import mock


HELPER = Path(__file__).resolve().parents[1] / "preserve-host-art.py"
spec = importlib.util.spec_from_file_location("preserve_host_art", HELPER)
preserve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preserve)


class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="arc-preservation-fixture-")
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name).resolve()
        self.source, self.work = base / "source", base / "work"
        self.art = self.source / "art"
        self.art.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.art)], check=True)
        (self.art / "tracked.txt").write_text("fixture source\n")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=<REDACTED_EMAIL>",
                 "-c", "core.hooksPath=/dev/null", "commit", "-qm", "fixture")
        self.original = self.source / "out/baseline/host/linux-x86"
        for name in ("bin/art", "bin/dalvikvm32", "bin/dalvikvm64", "lib/libart.so",
                     "lib/libartd.so", "lib64/libart.so", "lib64/libartd.so",
                     *preserve.boot.BOOT_JARS,
                     *(f"apex/art_boot_images/javalib/{isa}/{name}"
                       for isa in ("x86", "x86_64") for name in preserve.boot.IMAGE_FILES)):
            file = self.original / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(("fixture " + name + "\n").encode())
        self.benchmark = self.work / "results/baseline-benchmark-fixture"
        self.benchmark.mkdir(parents=True)
        (self.benchmark / "arithmetic-validation-summary.json").write_text(json.dumps({
            "runs": 7, "total_measured_batches": 7000,
        }))
        (self.benchmark / "workload.json").write_text('{"fixture": true}\n')
        hashes = "".join(f"{preserve.digest(self.original / name)}  {preserve.HOST_PATH / name}\n"
                         for name in sorted(preserve.BENCHMARK_RUNTIME_FILES))
        (self.benchmark / "runtime-sha256.txt").write_text(hashes)
        (self.benchmark / "boot-configuration.json").write_text(json.dumps(
            preserve.boot.boot_configuration(self.original, 64, preserve.HOST_PATH)))
        (self.work / "results/latest-baseline-benchmark-path.txt").write_text(
            "/work/results/baseline-benchmark-fixture\n")
        dex = self.work / "results/java-semantics/dex/classes.dex"
        dex.parent.mkdir(parents=True)
        dex.write_bytes(b"fixture dex, never executed")
        self.source_record = self.work / "results/source-fixture"
        self.source_record.mkdir()
        (self.source_record / "manifest.xml").write_text("<manifest/>\n")
        self.args = SimpleNamespace(source_root=self.source, work_root=self.work,
                                    image_id="fixture-image", source_record="source-fixture")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.art), *args], check=True,
                              capture_output=True, text=True)

    def prepare(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            preserve.prepare(self.args)
        self.metadata_path = Path(output.getvalue().strip())
        self.metadata = json.loads(self.metadata_path.read_text())
        self.snapshot = self.source / self.metadata["snapshot_relative_to_source"]
        return self.metadata

    def verify(self, fail_at=None, fallback_at=None, compiler_warnings=False):
        # Simulate Docker's original-path/read-only mount and successful ART output.
        # Actual ART integration remains a separate required runtime check.
        self.metadata["original_host_path_in_container"] = str(self.snapshot.resolve())
        self.metadata["boot_configurations"] = {
            str(bits): preserve.boot.boot_configuration(self.snapshot, bits, self.snapshot)
            for bits in preserve.REQUIRED_BITNESS}
        self.metadata_path.write_text(json.dumps(self.metadata))
        calls = []

        def fake_run(command, **kwargs):
            self.assertEqual(kwargs["env"]["ANDROID_LOG_TAGS"], "*:w")
            calls.append(command)
            if len(calls) == fail_at:
                return subprocess.CompletedProcess(command, 1, "", "fixture failure")
            stdout = json.dumps({
                "schema": 1, "suite": "arc-java-semantics", "passed": 8, "vm": "Dalvik",
            })
            if compiler_warnings and "--32" in command:
                compiler = "dex2oatd32" if "--debug" in command else "dex2oat32"
                stdout = (f"Warning: Android Compiler not found as either "
                          f"{self.snapshot}/com.android.art/bin/{compiler} or "
                          f"{self.snapshot}/bin/{compiler}\n" + stdout)
            return subprocess.CompletedProcess(command, 0, stdout,
                preserve.boot.FALLBACK_MESSAGE if len(calls) == fallback_at else "")

        with mock.patch.object(preserve.Path, "cwd", return_value=Path("/src")), \
                mock.patch.object(preserve.os, "statvfs",
                                  return_value=SimpleNamespace(f_flag=os.ST_RDONLY)), \
                mock.patch.object(preserve.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(io.StringIO()):
            preserve.verify(SimpleNamespace(metadata=self.metadata_path,
                                             mounted_tree=self.snapshot))
        return calls

    def pointer(self):
        pointer = self.work / "results/preserved-baseline.json"
        pointer.write_text(json.dumps({
            "record_relative_to_work": str(self.metadata_path.parent.relative_to(self.work)),
            "metadata_sha256": preserve.digest(self.metadata_path),
        }))
        return pointer

    def reuse(self):
        with contextlib.redirect_stdout(io.StringIO()):
            preserve.reuse(SimpleNamespace(pointer=self.pointer(), source_root=self.source,
                                           work_root=self.work, out_label="baseline"))

    def test_archive_is_independent_and_requires_all_eight_configurations(self):
        self.prepare()
        self.assertEqual(self.metadata["required_bitness"], [32, 64])
        self.assertEqual(len(self.metadata["required_configurations"]), 8)
        archived_bytes = (self.snapshot / "lib64/libart.so").read_bytes()
        (self.original / "lib64/libart.so").write_bytes(b"subsequent experimental linker write")
        self.assertEqual((self.snapshot / "lib64/libart.so").read_bytes(), archived_bytes)
        self.assertNotEqual((self.snapshot / "lib64/libart.so").stat().st_ino,
                            (self.original / "lib64/libart.so").stat().st_ino)
        calls = self.verify()
        self.assertEqual(len(calls), 8)
        self.assertTrue((self.source / "out/preserved/.out-dir").is_file())
        for command in calls:
            bits = "64" if "--64" in command else "32"
            for flag in self.metadata["boot_configurations"][bits]["runtime_flags"]:
                self.assertEqual(command.count(flag), 1)
            runtime_start = next(i for i, value in enumerate(command) if value.startswith("-X"))
            self.assertFalse(any(value.startswith("--") for value in command[runtime_start:]))
        self.reuse()

    def test_missing_isa_image_rejected_before_copy(self):
        (self.original / "apex/art_boot_images/javalib/x86/boot.art").unlink()
        with self.assertRaisesRegex(ValueError, "host boot input"):
            self.prepare()
        self.assertFalse((self.source / "out/preserved").exists())

    def test_missing_extension_companions_rejected_before_copy(self):
        for name in ("boot-conscrypt.art", "boot-core-libart.oat", "boot-core-icu4j.vdex"):
            with self.subTest(missing=name):
                file = self.original / "apex/art_boot_images/javalib/x86_64" / name
                content = file.read_bytes()
                file.unlink()
                try:
                    with self.assertRaisesRegex(ValueError, "host boot input"):
                        self.prepare()
                    self.assertFalse((self.source / "out/preserved").exists())
                finally:
                    file.write_bytes(content)

    def test_incomplete_image_requirement_metadata_is_rejected(self):
        self.prepare()
        self.metadata["boot_configurations"]["64"]["required_image_files"].pop()
        self.metadata_path.write_text(json.dumps(self.metadata))
        with self.assertRaisesRegex(ValueError, "incomplete boot-image requirement"):
            preserve.load_verified_record(self.metadata_path)

    def test_changed_measured_boot_image_rejected_before_copy(self):
        (self.original / "apex/art_boot_images/javalib/x86_64/boot.art").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "benchmark boot inputs"):
            self.prepare()
        self.assertFalse((self.source / "out/preserved").exists())

    def test_imageless_fallback_rejected_despite_successful_json(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, "imageless fallback"):
            self.verify(fallback_at=2)
        self.assertFalse((self.metadata_path.parent / "verified.json").exists())

    def test_missing_boot_flags_rejects_execution_record(self):
        self.prepare()
        self.verify()
        path = self.metadata_path.parent / "verified.json"
        data = json.loads(path.read_text())
        data["results"][0]["command"] = [arg for arg in data["results"][0]["command"]
                                           if not arg.startswith("-Ximage:")]
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "explicit boot-image checks"):
            self.reuse()

    def test_changed_runtime_is_rejected_before_copy(self):
        (self.original / "bin/dalvikvm64").write_bytes(b"different measured runtime")
        with self.assertRaisesRegex(ValueError, "runtime does not match"):
            self.prepare()
        self.assertFalse((self.source / "out/preserved").exists())

    def test_missing_32_bit_runtime_is_rejected(self):
        (self.original / "bin/dalvikvm32").unlink()
        with self.assertRaisesRegex(ValueError, "both 32-bit and 64-bit"):
            self.prepare()

    def test_incomplete_and_duplicate_benchmark_hashes_are_rejected(self):
        file = self.benchmark / "runtime-sha256.txt"
        first = file.read_text().splitlines()[0] + "\n"
        for content, reason in ((first, "incomplete"), (first + first, "duplicate")):
            with self.subTest(reason=reason):
                file.write_text(content)
                with self.assertRaisesRegex(ValueError, reason):
                    self.prepare()

    def test_benchmark_hashes_cannot_name_another_tree(self):
        file = self.benchmark / "runtime-sha256.txt"
        file.write_text(file.read_text().replace("/src/out/baseline/host/linux-x86", "/unrelated"))
        with self.assertRaises(ValueError):
            self.prepare()

    def test_copied_evidence_survives_changes_to_originals(self):
        self.prepare()
        (self.benchmark / "workload.json").write_text("later benchmark overwrite")
        (self.source_record / "manifest.xml").write_text("later source-record overwrite")
        self.verify()
        self.reuse()

    def test_tampered_benchmark_evidence_rejects_reuse(self):
        self.prepare()
        self.verify()
        (self.metadata_path.parent / "benchmark/workload.json").write_text("tampered")
        with self.assertRaisesRegex(ValueError, "benchmark evidence changed"):
            self.reuse()

    def test_tampered_source_evidence_rejects_reuse(self):
        self.prepare()
        self.verify()
        (self.metadata_path.parent / "source-record/manifest.xml").write_text("tampered")
        with self.assertRaisesRegex(ValueError, "source-record evidence changed"):
            self.reuse()

    def test_tampered_evidence_manifest_rejects_reuse(self):
        self.prepare()
        self.verify()
        (self.metadata_path.parent / "evidence-files.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "evidence manifest changed"):
            self.reuse()

    def test_incomplete_duplicate_and_failed_execution_records_reject_reuse(self):
        self.prepare()
        self.verify()
        path = self.metadata_path.parent / "verified.json"
        original = json.loads(path.read_text())
        for kind in ("incomplete", "duplicate", "failed"):
            with self.subTest(kind=kind):
                changed = json.loads(json.dumps(original))
                if kind == "incomplete":
                    changed["results"] = changed["results"][:4]
                elif kind == "duplicate":
                    changed["results"][-1] = changed["results"][0]
                else:
                    changed["results"][-1]["passed"] = 7
                path.write_text(json.dumps(changed))
                with self.assertRaisesRegex(ValueError, "complete execution record"):
                    self.reuse()

    def test_failed_probe_does_not_create_success_marker(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, "Archived runtime failed"):
            self.verify(fail_at=5)
        self.assertFalse((self.metadata_path.parent / "verified.json").exists())

    def test_exact_missing_32_compiler_warning_is_recorded_and_bound(self):
        self.prepare()
        self.verify(compiler_warnings=True)
        rows = json.loads((self.metadata_path.parent / "verified.json").read_text())["results"]
        self.assertEqual([len(row["launcher_warnings"]) for row in rows], [1, 1, 1, 1, 0, 0, 0, 0])
        self.reuse()
        path = self.metadata_path.parent / "32-release-interpreter.stdout"
        self.assertTrue(path.read_text().startswith("Warning: Android Compiler not found"))
        path.write_text("changed raw evidence")
        with self.assertRaisesRegex(ValueError, "stdout evidence changed"):
            self.reuse()

    def test_warning_parser_is_narrow(self):
        tree = self.original
        result = json.dumps(preserve.SEMANTICS_RESULT)
        command = ["bash", str(tree / "bin/art"), "--32", "--no-compile"]
        warning = (f"Warning: Android Compiler not found as either {tree}/com.android.art/bin/dex2oat32 "
                   f"or {tree}/bin/dex2oat32")
        text = warning + "\n" + result + "\n"
        self.assertEqual(preserve.parse_semantics_stdout(text, tree, 32, "release", command), [warning])
        self.assertEqual(preserve.parse_semantics_stdout(result, tree, 32, "release", command), [])
        bad = ["unexpected prefix\n" + result, " " + text, warning + "\n" + text,
               text + result, text.replace("dex2oat32", "other32"),
               result.replace('"passed": 8', '"passed": 8, "passed": 8'),
               result.replace('"schema": 1', '"schema": true')]
        for stdout in bad:
            with self.subTest(stdout=stdout), self.assertRaises(ValueError):
                preserve.parse_semantics_stdout(stdout, tree, 32, "release", command)
        for bits, variant, args in ((64, "release", command), (32, "debug", command),
                                    (32, "release", command[:-1])):
            with self.subTest(bits=bits, variant=variant), self.assertRaises(ValueError):
                preserve.parse_semantics_stdout(text, tree, bits, variant, args)
        for relative in ("bin/dex2oat32", "com.android.art/bin/dex2oat32"):
            path = tree / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("present compiler, even if not executable")
            with self.assertRaises(ValueError):
                preserve.parse_semantics_stdout(text, tree, 32, "release", command)
            path.unlink()

    def test_reduced_configuration_metadata_is_rejected(self):
        self.prepare()
        self.metadata["required_bitness"] = [64]
        self.metadata["required_configurations"] = preserve.configurations([64])
        self.metadata_path.write_text(json.dumps(self.metadata))
        with self.assertRaisesRegex(ValueError, "eight runtime configurations"):
            preserve.load_verified_record(self.metadata_path)


if __name__ == "__main__":
    unittest.main()
