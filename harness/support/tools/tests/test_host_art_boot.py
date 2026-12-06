#!/usr/bin/env python3
"""Pure file/argument fixtures; no ART execution or real output-tree access."""
import importlib.util
from pathlib import Path
import tempfile
import unittest


HELPER = Path(__file__).resolve().parents[1] / "host_art_boot.py"
spec = importlib.util.spec_from_file_location("host_art_boot", HELPER)
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)


class HostBootTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="art-boot-fixture-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        for name in (*boot.BOOT_JARS,
                     *(f"apex/art_boot_images/javalib/{isa}/{name}"
                       for isa in ("x86", "x86_64") for name in boot.IMAGE_FILES)):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())

    def test_absolute_locations_match_verified_dex2oat_order(self):
        runtime_root = Path("/src/out/baseline/host/linux-x86")
        for bits, isa in ((32, "x86"), (64, "x86_64")):
            config = boot.boot_configuration(self.root, bits, runtime_root)
            flags = config["runtime_flags"]
            jars = flags[0].split(":")[1:]
            self.assertEqual([Path(path).name for path in jars], [
                "core-oj.jar", "core-libart.jar", "okhttp.jar", "bouncycastle.jar",
                "apache-xml.jar", "core-icu4j.jar", "conscrypt.jar"])
            self.assertTrue(all(path.startswith(str(runtime_root) + "/") for path in jars))
            self.assertEqual(flags[1], "-Xbootclasspath-locations:" + ":".join(jars))
            self.assertEqual(flags[2], f"-Ximage:{runtime_root}/apex/art_boot_images/javalib/boot.art")
            self.assertTrue(config["required_isa_image"].endswith(f"/{isa}/boot.art"))
            self.assertIn(f"apex/art_boot_images/javalib/{isa}/boot.oat", config["files_sha256"])
            self.assertEqual(len(config["required_image_files"]), 21)
            self.assertEqual(config["schema"], 2)
            self.assertEqual({Path(name).name for name in config["required_image_files"]},
                             {f"{stem}.{suffix}" for stem in (
                                 "boot", "boot-core-libart", "boot-okhttp", "boot-bouncycastle",
                                 "boot-apache-xml", "boot-core-icu4j", "boot-conscrypt")
                              for suffix in ("art", "oat", "vdex")})

    def test_every_required_image_file_is_mandatory_for_each_isa(self):
        for bits, isa in ((32, "x86"), (64, "x86_64")):
            for name in boot.IMAGE_FILES:
                with self.subTest(bits=bits, missing=name):
                    path = self.root / boot.IMAGE_DIRECTORY / isa / name
                    data = path.read_bytes()
                    path.unlink()
                    try:
                        with self.assertRaisesRegex(ValueError, name.replace(".", r"\.")):
                            boot.boot_configuration(self.root, bits)
                    finally:
                        path.write_bytes(data)

    def test_empty_extension_image_is_rejected(self):
        (self.root / boot.IMAGE_DIRECTORY / "x86_64/boot-conscrypt.art").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "boot-conscrypt.art"):
            boot.boot_configuration(self.root, 64)

    def test_missing_selected_isa_does_not_use_other_image(self):
        (self.root / "apex/art_boot_images/javalib/x86/boot.art").unlink()
        with self.assertRaisesRegex(ValueError, "host boot input"):
            boot.boot_configuration(self.root, 32)
        boot.boot_configuration(self.root, 64)

    def test_missing_boot_jar_is_rejected(self):
        (self.root / "apex/com.android.i18n/javalib/core-icu4j.jar").unlink()
        with self.assertRaisesRegex(ValueError, "core-icu4j.jar"):
            boot.boot_configuration(self.root, 64)

    def test_hashes_cover_image_companions_and_jars(self):
        before = boot.boot_configuration(self.root, 64)
        file = self.root / "apex/art_boot_images/javalib/x86_64/boot.vdex"
        file.write_bytes(b"changed companion")
        self.assertNotEqual(before, boot.boot_configuration(self.root, 64))

    def test_fallback_is_rejected_even_among_other_output(self):
        boot.reject_imageless_fallback("ordinary stderr")
        with self.assertRaisesRegex(ValueError, "imageless fallback"):
            boot.reject_imageless_fallback("prefix\n" + boot.FALLBACK_MESSAGE + " suffix")


if __name__ == "__main__":
    unittest.main()
