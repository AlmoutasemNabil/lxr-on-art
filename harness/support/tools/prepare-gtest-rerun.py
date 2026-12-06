#!/usr/bin/env python3
"""Preserve exact prior host gtest XML and require a subsequent fresh run."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("module")
    parser.add_argument("--archive-root", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.module):
        parser.error("module must be a simple module name")
    out = args.out_dir.resolve(strict=True)
    if not out.is_dir():
        parser.error("out_dir must be an existing directory")
    packaging = out / "host/linux-x86/obj/PACKAGING/art-host-gtest_intermediates"
    if packaging.resolve() != packaging:
        parser.error("the gtest packaging directory must not contain symlinks")
    expected = [packaging / f"{args.module}{arch}.xml" for arch in (32, 64)]
    # Preflight every source before preserving any of them. No glob can move
    # another module's results, and a symlink must never redirect the archive.
    for path in expected:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            parser.error(f"expected a regular XML file or absent path: {path}")
    archive_root = args.archive_root.resolve()
    archive_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = Path(tempfile.mkdtemp(prefix=f"{args.module}-{stamp}-", dir=archive_root))
    prior = []
    for path in expected:
        if not path.exists():
            continue
        before = path.stat()
        sha = digest(path)
        saved = archive / path.name
        # The results archive may be on another volume. Copy and verify before
        # removing the old output, so a failed copy leaves the original intact.
        shutil.copy2(path, saved, follow_symlinks=False)
        if digest(saved) != sha:
            raise RuntimeError(f"archive hash mismatch; original preserved: {path}")
        with saved.open("rb") as stream:
            os.fsync(stream.fileno())
        after = path.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_ino, after.st_size, after.st_mtime_ns) or digest(path) != sha:
            raise RuntimeError(f"XML changed during preparation; original preserved: {path}")
        prior.append({"path": str(path), "archived_as": str(saved), "sha256": sha,
                      "size_bytes": before.st_size, "mtime_ns": before.st_mtime_ns})
        path.unlink()
    if any(path.exists() or path.is_symlink() for path in expected):
        raise RuntimeError("gtest outputs reappeared during preparation; refusing a receipt")
    receipt = {
        "schema": 1,
        "module": args.module,
        "out_dir": str(out),
        "packaging_dir": str(packaging),
        "expected_files": [str(path) for path in expected],
        "prepared_at_ns": time.time_ns(),
        "archive_dir": str(archive),
        "prior_records": prior,
    }
    receipt_path = archive / "receipt.json"
    with receipt_path.open("x") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    # stdout is deliberately just the path, for shell command substitution.
    print(receipt_path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        raise SystemExit(f"Cannot prepare gtest rerun: {error}") from error
