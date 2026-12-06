"""Local filesystem/subprocess fixtures only; never launch ART, Ninja or a build."""
import argparse
import csv
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

from test_verify_gtest_xml import CENSUS_FIXTURES, census_evidence

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import host_gtest as h


class HostGtestTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name).resolve()
        self.source = self.base / "src"
        self.out = self.source / "out/baseline"
        self.host = self.out / "host/linux-x86"
        self.host.mkdir(parents=True)
        self.write(self.host / "bin/dex2oatd", "generator")
        self.write(self.source / "prebuilts/build-tools/linux-x86/bin/ninja", "ninja")
        self.write(self.out / "combined-test.ninja", "ninja commands")
        self.physical = []
        for index, installed in enumerate(h.ordered_jars(self.host)):
            self.write(installed, f"jar{index}")
            physical = self.out / f"input/{installed.name}"
            self.write(physical, f"jar{index}")
            self.physical.append(physical)
        self.profile = self.out / "profile"
        self.preloaded = self.source / "art/build/boot/preloaded-classes"
        self.write(self.profile, "profile")
        self.write(self.preloaded, "classes")
        self.make_images(self.host / h.host_art_boot.IMAGE_DIRECTORY, "original")

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def make_images(self, root, text):
        for isa in h.ISAS.values():
            for name in h.host_art_boot.IMAGE_FILES:
                self.write(root / isa / name, text + isa + name)

    def original(self, isa="x86_64"):
        return [str(self.host / "bin/dex2oatd"), "--avoid-storing-invocation",
                "--runtime-arg", "-Xms64m", "--runtime-arg", "-Xmx64m",
                f"--profile-file={self.profile}",
                "--preloaded-classes=art/build/boot/preloaded-classes",
                *[f"--dex-file={p}" for p in self.physical],
                *[f"--dex-location={p}" for p in h.ordered_jars(self.host)],
                *[f"{flag}={self.out}/old/{isa}/{flag[2:]}" for flag in h.OUTPUT_FLAGS],
                f"--instruction-set={isa}", "--generate-build-id", "--force-determinism"]

    def command(self, isa):
        return "mkdir -p old && rm -f old/*.art && ANDROID_LOG_TAGS='*:e' " + \
               shlex.join(self.original(isa)) + " || ( echo failure ; false )"

    def test_exact_rewrite_and_inputs(self):
        generated = self.base / "record/generated"
        original = self.original()
        parsed = h.extract_argv(self.command("x86_64"), self.host / "bin/dex2oatd")
        self.assertEqual(parsed, original)
        argv, changes, inputs = h.rewrite_argv(parsed, self.source, self.host, generated, "x86_64")
        self.assertEqual(len(changes), 12)
        self.assertIn(f"--oat-location={generated}/javalib/boot.oat", argv)
        self.assertIn(f"--image={generated}/javalib/x86_64/boot.art", argv)
        self.assertIn("--dex-location=out/baseline/host/linux-x86/apex/com.android.art/javalib/core-oj.jar", argv)
        self.assertEqual([p for p in argv if p.startswith("--dex-file=")],
                         [p for p in original if p.startswith("--dex-file=")])
        self.assertEqual(len(inputs), 10)

    def test_rewrite_rejects_wrong_order_outputs_and_unknown_writes(self):
        original = self.original()
        variants = [original + ["--swap-file=/unsafe"], original + ["--image=/unsafe"],
                    [arg for arg in original if not arg.startswith("--oat-location=")],
                    [arg.replace("--instruction-set=x86_64", "--instruction-set=x86") for arg in original]]
        changed = original.copy()
        locations = [i for i, arg in enumerate(changed) if arg.startswith("--dex-location=")]
        changed[locations[0]], changed[locations[1]] = changed[locations[1]], changed[locations[0]]
        variants.append(changed)
        for argv in variants:
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                h.rewrite_argv(argv, self.source, self.host, self.base / "g", "x86_64")

    def test_mismatched_physical_jar_rejected(self):
        self.physical[0].write_text("wrong jar")
        with self.assertRaisesRegex(ValueError, "boot JAR differ"):
            h.rewrite_argv(self.original(), self.source, self.host, self.base / "g", "x86_64")

    def test_shell_wrapper_never_executed(self):
        for command in ("rm -rf anything", self.command("x86") + " " + self.command("x86"),
                        shlex.join(self.original()) + " && rm things || false"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                h.extract_argv(command, self.host / "bin/dex2oatd")

    def test_image_inventory_rejects_missing_and_empty_components(self):
        root = self.host / h.host_art_boot.IMAGE_DIRECTORY
        for isa in h.ISAS.values():
            for suffix in ("art", "oat", "vdex"):
                path = root / isa / f"boot-conscrypt.{suffix}"
                content = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    h.image_inventory(root)
                path.write_bytes(b"")
                with self.assertRaises(ValueError):
                    h.image_inventory(root)
                path.write_bytes(content)

    def test_fresh_directory_and_precedence(self):
        record = self.base / "record"
        h.fresh_directory(record, self.source)
        with self.assertRaises(FileExistsError):
            h.fresh_directory(record, self.source)
        with self.assertRaises(ValueError):
            h.fresh_directory(self.source / "results", self.source)
        (self.host / "testcases/art_common/out/host/linux-x86/apex").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "takes precedence"):
            h.roots(self.source, self.out)

    def test_generation_uses_bounded_argv_and_accepts_empty_logs(self):
        record = self.base / "generated-record"
        original_images = h.image_inventory(self.host / h.host_art_boot.IMAGE_DIRECTORY)
        executions = []
        def fake_query(argv, **kwargs):
            isa = Path(argv[-1]).parent.name
            self.assertEqual(argv[-4:-1], ["-t", "commands", "-s"])
            return self.command(isa)
        def fake_run(argv, **kwargs):
            executions.append(argv)
            self.assertEqual(argv[:5], ["timeout", "--foreground", "-k", "30s", "600s"])
            image = next(arg.split("=", 1)[1] for arg in argv if arg.startswith("--image="))
            for name in h.host_art_boot.IMAGE_FILES:
                self.write(Path(image).parent / name, "generated" + name)
            return subprocess.CompletedProcess(argv, 0)
        with mock.patch.object(h.subprocess, "check_output", side_effect=fake_query), \
             mock.patch.object(h.subprocess, "run", side_effect=fake_run):
            h.generate(argparse.Namespace(source_root=self.source, out_dir=self.out,
                                         record_dir=record, ninja_file=None))
        metadata = json.loads((record / "images.json").read_text())
        self.assertTrue(metadata["complete"])
        self.assertEqual(len(executions), 2)
        self.assertEqual(metadata["original_images"], original_images)
        self.assertEqual(h.image_inventory(self.host / h.host_art_boot.IMAGE_DIRECTORY), original_images)
        self.assertEqual((record / "generate-x86.log").stat().st_size, 0)
        self.assertEqual(metadata["commands"]["x86"]["log"]["sha256"], h.sha256(record / "generate-x86.log"))

    def test_generation_failure_leaves_incomplete_record(self):
        record = self.base / "failed-record"
        with mock.patch.object(h.subprocess, "check_output", return_value=self.command("x86")), \
             mock.patch.object(h.subprocess, "run", return_value=subprocess.CompletedProcess([], 124)), \
             self.assertRaisesRegex(ValueError, "dex2oat failed"):
            h.generate(argparse.Namespace(source_root=self.source, out_dir=self.out,
                                         record_dir=record, ninja_file=None))
        self.assertFalse(json.loads((record / "images.json").read_text())["complete"])

    def test_environment_removes_override_and_stale_cache(self):
        with mock.patch.dict(os.environ, {"GTEST_FILTER": "Nothing", "ART_TEST_RUN_TEST_SKIP": "all",
                "ART_TEST_DATA": "stale", "ANDROID_DATA": "stale", "LD_PRELOAD": "injected",
                "ART_TOOLS_BUILD_VAR_CACHE": "old"}):
            env = h.controlled_environment(self.source, self.out, self.host)
        for key in ("GTEST_FILTER", "ART_TEST_RUN_TEST_SKIP", "ART_TEST_DATA", "ANDROID_DATA",
                    "LD_PRELOAD", "ART_TOOLS_BUILD_VAR_CACHE"):
            self.assertNotIn(key, env)
        self.assertEqual(env["ANDROID_BUILD_TOP"], str(self.source))
        self.assertEqual(env["ANDROID_I18N_ROOT"], str(self.host / "com.android.i18n"))

    def test_run_test_cache_rejects_wrong_tree(self):
        values = {"HOST_OUT_EXECUTABLES": str(self.host / "bin"), "SOONG_OUT_DIR": str(self.out / "soong"),
                  "HOST_PREFER_32_BIT": "false", "ANDROID_JAVA_TOOLCHAIN": "jdk/bin"}
        self.write(self.source / "jdk/bin/javac", "javac")
        self.write(self.source / "art/tools/build/var_list", "\n".join(values))
        path = self.base / "build-vars"
        self.write(path, "\n".join(f"{key}='{value}'" for key, value in values.items()))
        self.assertEqual(h.run_test_cache(path, self.source, self.out, self.host), path.read_text() + "\n")
        path.write_text(path.read_text().replace(str(self.out / "soong"), "/other/soong"))
        with self.assertRaisesRegex(ValueError, "another output"):
            h.run_test_cache(path, self.source, self.out, self.host)

    def test_upstream_dump_cache_blank_lines_are_normalized(self):
        values = {"HOST_OUT_EXECUTABLES": str(self.host / "bin"), "SOONG_OUT_DIR": str(self.out / "soong"),
                  "HOST_PREFER_32_BIT": "", "ANDROID_JAVA_TOOLCHAIN": "jdk/bin"}
        self.write(self.source / "jdk/bin/javac", "javac")
        self.write(self.source / "art/tools/build/var_list", "\n".join(values))
        canonical = "\n".join(f"{key}='{value}'" for key, value in values.items()) + "\n"
        path = self.base / "dump-cache.txt"
        path.write_text(canonical + "\n")  # Exact upstream print(already-newline-terminated-text) shape.
        original = path.read_bytes()
        normalized = h.run_test_cache(path, self.source, self.out, self.host)
        self.assertEqual(normalized, canonical)
        self.assertEqual(path.read_bytes(), original)
        # Exercise the same split operation used by upstream _build_dict().
        self.assertEqual(dict(line.split("=", 1) for line in normalized.splitlines()),
                         {key: "'" + value + "'" for key, value in values.items()})

    def test_run_test_csv_success_and_rejections(self):
        fields = ["target", "run", "prebuild", "compiler", "relocate", "trace", "gc", "jni",
                  "image", "debuggable", "jvmti", "test", "address_size", "result"]
        rows = [["host", "debug", "prebuild", compiler, "no-relocate", "ntrace", "cms", "checkjni",
                 "picimage", "ndebuggable", "no-jvmti", "001-HelloWorld", bits, "PASS"]
                for compiler in ("optimizing", "jit", "interpreter", "interp-ac", "speed-profile")
                for bits in ("32", "64")]
        csv_path, log = self.base / "run.csv", self.base / "run.log"
        def save(data):
            with csv_path.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(fields)
                writer.writerows(data)
        save(rows)
        log.write_text("10/10 (100%) tests passed.\n")
        self.assertEqual(h.verify_run_test(csv_path, log, "001-HelloWorld")["passed"], 10)
        for data in ([], rows[:-1], rows + [rows[0]], [row[:-1] + ["SKIP"] for row in rows],
                     [rows[0][:-1] + ["FAIL"]] + rows[1:]):
            save(data)
            with self.assertRaises(ValueError):
                h.verify_run_test(csv_path, log, "001-HelloWorld")
        save(rows)
        log.write_text("9/10 (90%) tests passed.\n")
        with self.assertRaises(ValueError):
            h.verify_run_test(csv_path, log, "001-HelloWorld")

    def image_record(self):
        record_dir = self.base / "images-record"
        record_dir.mkdir()
        path = record_dir / "images.json"
        destination = self.host / h.host_art_boot.IMAGE_DIRECTORY
        record = {"schema": 1, "complete": True, "source_root": str(self.source),
                  "out_dir": str(self.out), "host_out": str(self.host),
                  "mount": {"source": str(record_dir / "generated/javalib"),
                            "destination": str(destination), "readonly": True},
                  "generated_images": h.image_inventory(destination),
                  "installed_jars": [h.file_record(p) for p in h.ordered_jars(self.host)],
                  "commands": {isa: {"inputs": [h.file_record(self.host / "bin/dex2oatd")]}
                               for isa in h.ISAS.values()}}
        path.write_text(json.dumps(record))
        return path

    def test_overlay_requires_hashes_readonly_and_current_inputs(self):
        path = self.image_record()
        with mock.patch.object(h.os, "statvfs", return_value=types.SimpleNamespace(f_flag=os.ST_RDONLY)):
            h.validate_overlay(path, self.source, self.out, self.host)
        with mock.patch.object(h.os, "statvfs", return_value=types.SimpleNamespace(f_flag=0)), \
                self.assertRaisesRegex(ValueError, "read-only"):
            h.validate_overlay(path, self.source, self.out, self.host)
        self.write(self.host / h.host_art_boot.IMAGE_DIRECTORY / "x86/boot.oat", "different")
        with self.assertRaisesRegex(ValueError, "not installed"):
            h.validate_overlay(path, self.source, self.out, self.host)

    def test_retained_xml_rejects_copy_hash_mismatch(self):
        source, archive = self.base / "source.xml", self.base / "retained.xml"
        source.write_bytes(b"completed original XML")
        original = h.file_record(source)
        with mock.patch.object(h.shutil, "copyfileobj", side_effect=lambda src, dst: dst.write(b"wrong bytes")), \
                self.assertRaisesRegex(ValueError, "Retained XML hash differs"):
            h.retain_xml(original, archive)
        self.assertEqual(h.sha256(source), original["sha256"])

    def test_retained_xml_rejects_source_changed_during_copy(self):
        source, archive = self.base / "source.xml", self.base / "retained.xml"
        source.write_bytes(b"completed original XML")
        original = h.file_record(source)
        copy = h.shutil.copyfileobj
        def replace_source(incoming, retained):
            copy(incoming, retained)
            source.write_bytes(b"a later run replaced the original")
        with mock.patch.object(h.shutil, "copyfileobj", side_effect=replace_source), \
                self.assertRaisesRegex(ValueError, "File changed since capture"):
            h.retain_xml(original, archive)
        self.assertEqual(h.sha256(archive), original["sha256"])

    def test_retained_xml_never_overwrites_an_existing_archive(self):
        source, archive = self.base / "source.xml", self.base / "retained.xml"
        source.write_bytes(b"new completed XML")
        archive.write_bytes(b"earlier retained XML")
        with self.assertRaises(FileExistsError):
            h.retain_xml(h.file_record(source), archive)
        self.assertEqual(archive.read_bytes(), b"earlier retained XML")

    def run_fixture(self, module):
        images = self.image_record()
        record_dir = self.base / "run-record"
        names = CENSUS_FIXTURES.get(module, ['Probe.Test'])
        for bits in h.ISAS:
            self.write(self.host / ("nativetest" if bits == 32 else "nativetest64") / module / module,
                       "mock native binary, never executed")
        original_run = subprocess.run
        native_commands = []
        def fake_native(argv, **kwargs):
            if argv[0] != "timeout":
                return original_run(argv, **kwargs)
            native_commands.append(argv)
            if module == "art_rc_graph_tests":
                self.assertFalse(any(arg.startswith("-j") for arg in argv))
            else:
                self.assertIn("-j4", argv)
            output = Path(next(arg.split("xml:", 1)[1] for arg in argv if arg.startswith("--gtest_output=")))
            xml, log = census_evidence(names)
            ET.ElementTree(xml).write(output)
            kwargs["stdout"].write(log.format(
                jobs=' (4 jobs)' if h.RUNNERS[module] == "isolated" else '').encode())
            return subprocess.CompletedProcess(argv, 0)
        with mock.patch.object(h.os, "statvfs", return_value=types.SimpleNamespace(f_flag=os.ST_RDONLY)), \
             mock.patch.object(h.subprocess, "run", side_effect=fake_native):
            h.run(argparse.Namespace(source_root=self.source, out_dir=self.out, images_record=images,
                                     record_dir=record_dir, jobs=4, module=[module], run_test=None))
        self.assertEqual(len(native_commands), 2)
        record = json.loads((record_dir / module / "run-record.json").read_text())
        self.assertEqual([run["bits"] for run in record["runs"]], [32, 64])
        self.assertEqual([run["runner"] for run in record["runs"]], [h.RUNNERS[module]] * 2)
        self.assertTrue(json.loads((record_dir / "run-summary.json").read_text())["complete"])
        self.assertIn(f"{len(names)} passed", (record_dir / module / "verification.log").read_text())
        for run in record["runs"]:
            original, archive = Path(run["xml"]["path"]), Path(run["xml_archive"]["path"])
            self.assertEqual(archive, record_dir / module / f"run-{run['bits']}.xml")
            self.assertEqual(run["xml_archive"]["sha256"], run["xml"]["sha256"])
            self.assertEqual(archive.read_bytes(), original.read_bytes())
            original.write_bytes(b"later native run replaced the packaging XML")
            self.assertEqual(h.sha256(archive), run["xml"]["sha256"])

    def test_run_uses_fresh_pair_and_real_evidence_verifier(self):
        self.run_fixture("art_runtime_tests")

    def test_root_adapter_uses_exact_isolated_inventory(self):
        self.run_fixture("art_rc_root_adapter_tests")

    def test_stock_graph_runner_omits_isolation_jobs(self):
        self.run_fixture("art_rc_graph_tests")

    def test_focused_run_test_does_not_touch_native_results(self):
        images = self.image_record()
        record_dir = self.base / "hello-only"
        cache = self.base / "build-vars"
        values = {"HOST_OUT_EXECUTABLES": str(self.host / "bin"), "SOONG_OUT_DIR": str(self.out / "soong"),
                  "HOST_PREFER_32_BIT": "", "ANDROID_JAVA_TOOLCHAIN": "jdk/bin"}
        self.write(self.source / "jdk/bin/javac", "javac")
        self.write(self.source / "art/tools/build/var_list", "\n".join(values))
        cache.write_text("\n".join(f"{k}='{v}'" for k, v in values.items()) + "\n\n")
        previous = self.host / "obj/PACKAGING/art-host-gtest_intermediates/art_runtime_tests32.xml"
        self.write(previous, "prior native evidence must stay untouched")
        old_hash = h.sha256(previous)
        commands = []
        def fake_test(argv, **kwargs):
            commands.append(argv)
            self.assertEqual(argv[1], str(self.source / "art/test.py"))
            self.assertIn("--no-build-dependencies", argv)
            self.assertNotIn("-b", argv)
            self.assertNotIn("\n\n", kwargs["env"]["ART_TOOLS_BUILD_VAR_CACHE"])
            csv_path = Path(argv[argv.index("--csv-results") + 1])
            with csv_path.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["target", "run", "prebuild", "compiler", "relocate", "trace", "gc",
                                 "jni", "image", "debuggable", "jvmti", "test", "address_size", "result"])
                for compiler in ("optimizing", "jit", "interpreter", "interp-ac", "speed-profile"):
                    for bits in ("32", "64"):
                        writer.writerow(["host", "debug", "prebuild", compiler, "no-relocate", "ntrace",
                                         "cms", "checkjni", "picimage", "ndebuggable", "no-jvmti",
                                         "001-HelloWorld", bits, "PASS"])
            kwargs["stdout"].write(b"10/10 (100%) tests passed.\n")
            return subprocess.CompletedProcess(argv, 0)
        with mock.patch.object(h.os, "statvfs", return_value=types.SimpleNamespace(f_flag=os.ST_RDONLY)), \
             mock.patch.object(h.subprocess, "run", side_effect=fake_test), \
             mock.patch.object(h.subprocess, "check_output", side_effect=AssertionError("No native prepare or Ninja")):
            h.run(argparse.Namespace(source_root=self.source, out_dir=self.out, images_record=images,
                                     record_dir=record_dir, jobs=4, module=[], run_test="001-HelloWorld",
                                     run_test_build_vars=cache))
        self.assertEqual(len(commands), 1)
        self.assertEqual(h.sha256(previous), old_hash)
        summary = json.loads((record_dir / "run-summary.json").read_text())
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["scope"], "run_test_only")
        self.assertEqual(summary["modules"], [])
        self.assertEqual(summary["run_test"]["verification"]["passed"], 10)
        self.assertEqual(cache.read_text()[-2:], "\n\n")


if __name__ == "__main__":
    unittest.main()
