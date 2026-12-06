#!/usr/bin/env python3
"""Explicit modern host ART boot inputs; this helper never starts ART."""
import argparse
import hashlib
import json
from pathlib import Path


# Verified against the generated linux_glibc host boot-image dex2oat command,
# including --dex-location order (not Android.common_path.mk dependency order).
BOOT_JARS = (
    "apex/com.android.art/javalib/core-oj.jar",
    "apex/com.android.art/javalib/core-libart.jar",
    "apex/com.android.art/javalib/okhttp.jar",
    "apex/com.android.art/javalib/bouncycastle.jar",
    "apex/com.android.art/javalib/apache-xml.jar",
    "apex/com.android.i18n/javalib/core-icu4j.jar",
    "apex/com.android.conscrypt/javalib/conscrypt.jar",
)
IMAGE_DIRECTORY = Path("apex/art_boot_images/javalib")
BOOT_CONFIG_SCHEMA = 2
IMAGE_STEMS = ("boot", "boot-core-libart", "boot-okhttp", "boot-bouncycastle",
               "boot-apache-xml", "boot-core-icu4j", "boot-conscrypt")
IMAGE_FILES = tuple(f"{stem}.{suffix}" for stem in IMAGE_STEMS
                    for suffix in ("art", "oat", "vdex"))
FALLBACK_MESSAGE = "Attempting to fall back to imageless running"
ANDROID_LOG_TAGS = "*:w"


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def boot_configuration(host_out, bits, runtime_root=None):
    """Check physical files while retaining the original absolute runtime paths."""
    host_out = Path(host_out)
    runtime_root = Path(runtime_root) if runtime_root is not None else host_out
    if bits not in (32, 64) or not host_out.is_absolute() or not runtime_root.is_absolute():
        raise ValueError("Host boot configuration requires absolute paths and 32/64 bitness")
    isa = "x86_64" if bits == 64 else "x86"
    image = IMAGE_DIRECTORY / isa / "boot.art"
    required_images = [str(IMAGE_DIRECTORY / isa / name) for name in IMAGE_FILES]
    required = [*BOOT_JARS, *required_images]
    for relative in required:
        path = host_out / relative
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Missing or empty host boot input: {path}")
    artifacts = sorted(path for path in (host_out / IMAGE_DIRECTORY / isa).iterdir()
                       if path.is_file() and path.suffix in (".art", ".oat", ".vdex"))
    relative_files = sorted(set(BOOT_JARS) | {
        str(path.relative_to(host_out)) for path in artifacts
    })
    classpath = ":".join(str(runtime_root / relative) for relative in BOOT_JARS)
    image_base = str(runtime_root / IMAGE_DIRECTORY / "boot.art")
    return {
        "schema": BOOT_CONFIG_SCHEMA, "host_out": str(runtime_root), "bitness": bits, "isa": isa,
        "image_base": image_base, "required_isa_image": str(runtime_root / image),
        "required_image_files": required_images,
        "bootclasspath_order": list(BOOT_JARS),
        "android_log_tags": ANDROID_LOG_TAGS,
        "runtime_flags": [f"-Xbootclasspath:{classpath}",
                          f"-Xbootclasspath-locations:{classpath}", f"-Ximage:{image_base}"],
        "files_sha256": {relative: digest(host_out / relative) for relative in relative_files},
        "selection": "Explicit absolute locations matching host boot-image dex2oat order",
    }


def reject_imageless_fallback(stderr):
    if FALLBACK_MESSAGE in stderr:
        raise ValueError("ART reported imageless fallback; image-backed validation failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    flags = sub.add_parser("flags")
    flags.add_argument("--host-out", type=Path, required=True)
    flags.add_argument("--bits", type=int, choices=(32, 64), required=True)
    flags.add_argument("--record", type=Path, required=True)
    check = sub.add_parser("check-stderr")
    check.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "flags":
            record = boot_configuration(args.host_out, args.bits)
            args.record.write_text(json.dumps(record, indent=2) + "\n")
            print("\n".join(record["runtime_flags"]))
        else:
            reject_imageless_fallback(args.path.read_text(errors="replace"))
    except (OSError, ValueError) as error:
        raise SystemExit(f"Host ART boot configuration failed: {error}") from error


if __name__ == "__main__":
    main()
