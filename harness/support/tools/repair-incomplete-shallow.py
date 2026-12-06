#!/usr/bin/env python3
"""Seed genuinely empty failed repo clones with bounded, real shallow fetches.

repo may interpret an initialized gitdir without a shallow file as deliberately
unshallowed and retry with full history. This helper only repairs gitdirs with no
refs, no valid HEAD, and no existing shallow file. It never deletes or fabricates
Git metadata. Stop all other repo/git fetch processes for this tree before use.

Usage: repair-incomplete-shallow.py [--dry-run] SOURCE_ROOT EFFECTIVE_MANIFEST.xml
       repair-incomplete-shallow.py --self-test
Python 3.10+; standard library and Git only. Fetches run sequentially, at most
three attempts per repository, with a 30-minute timeout on each attempt.
"""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.parse
import xml.etree.ElementTree as ET


GOOGLE_BASE = "https://android.googlesource.com/"
MANIFEST_URL = GOOGLE_BASE + "platform/manifest"
SHA1 = re.compile(r"[0-9a-fA-F]{40}\Z")
SAFE_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
PAUSE_MARKER = Path(__file__).resolve().parents[1] / "results/DOWNLOADS_PAUSED"


class RepairError(Exception):
    pass


def git(args, gitdir=None, check=True, timeout=60):
    env = os.environ.copy()
    # Do not let a calling shell redirect operations into another Git repository.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                "GIT_SHALLOW_FILE"):
        env.pop(key, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    command = ["git"]
    if gitdir is not None:
        command.append("--git-dir=" + str(gitdir))
    command.extend(args)
    # A timed-out fetch must not leave git-remote-https running during the retry.
    process = subprocess.Popen(command, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=env, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
        raise
    result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    if check and result.returncode:
        raise RepairError("Git command failed: " + " ".join(command) + "\n" + result.stderr)
    return result


def safe_path(value, description):
    if (not value or not SAFE_PATH.fullmatch(value) or value.startswith("-")
            or any(part in (".", "..") for part in value.split("/"))):
        raise RepairError("Unsupported " + description + ": " + repr(value))
    return value


@dataclass(frozen=True)
class Project:
    path: str
    name: str
    revision: str
    url: str
    source_ref: str
    target_ref: str


def read_projects(root, manifest):
    tree = ET.parse(manifest).getroot()
    if tree.tag != "manifest":
        raise RepairError("Expected an effective <manifest> document")
    allowed = {"remote", "default", "project", "manifest-server", "superproject", "notice"}
    if any(child.tag not in allowed for child in tree):
        raise RepairError("Use a fully resolved effective manifest; unsupported root elements")
    remotes = tree.findall("remote")
    defaults = tree.findall("default")
    if len(remotes) != 1 or len(defaults) != 1:
        raise RepairError("Expected exactly one aosp remote and one default")
    remote, default = remotes[0], defaults[0]
    if remote.get("name") != "aosp" or remote.get("alias") not in (None, "aosp"):
        raise RepairError("Only the aosp remote is supported")
    origin = git(["config", "--get", "remote.origin.url"], root / ".repo/manifests.git").stdout.strip()
    if origin.rstrip("/") != MANIFEST_URL:
        raise RepairError("Unexpected manifest origin: " + origin)
    fetch_base = urllib.parse.urljoin(origin, remote.get("fetch", "")).rstrip("/") + "/"
    if fetch_base != GOOGLE_BASE:
        raise RepairError("Only public android.googlesource.com fetches are supported")
    projects = []
    seen = set()
    for element in tree.findall("project"):
        if any(child.tag not in {"copyfile", "linkfile", "annotation"} for child in element):
            raise RepairError("Nested or unresolved project elements are unsupported")
        name = safe_path(element.get("name"), "project name")
        path = safe_path(element.get("path", name), "project path")
        if path in seen:
            raise RepairError("Duplicate project path: " + path)
        seen.add(path)
        if element.get("remote", default.get("remote")) != "aosp":
            raise RepairError("Unsupported project remote for " + path)
        revision = element.get("revision", remote.get("revision", default.get("revision", "")))
        if SHA1.fullmatch(revision):
            revision = revision.lower()
            source = revision
            target = "refs/arc-shallow-repair/" + revision
        else:
            branch = revision.removeprefix("refs/heads/")
            if revision.startswith("refs/") and not revision.startswith("refs/heads/"):
                raise RepairError("Only branch revisions or full SHA-1 pins are supported: " + revision)
            safe_path(branch, "branch revision")
            source = "refs/heads/" + branch
            if git(["check-ref-format", source], check=False).returncode:
                raise RepairError("Invalid branch revision: " + revision)
            target = "refs/remotes/aosp/" + branch
        projects.append(Project(path, name, revision, GOOGLE_BASE + name, source, target))
    return projects


def project_gitdir(root, project):
    gitdir = root / ".repo/projects" / (project.path + ".git")
    if not gitdir.exists():
        return gitdir
    if not gitdir.is_dir() or not gitdir.resolve().is_relative_to((root / ".repo/projects").resolve()):
        raise RepairError("Project gitdir escapes .repo/projects: " + str(gitdir))
    return gitdir


def selection_reason(root, project):
    """None means safe candidate; otherwise explain why no fetch is permitted."""
    gitdir = project_gitdir(root, project)
    if not gitdir.exists():
        return "not initialized"
    if (gitdir / "shallow").exists() or (gitdir / "shallow").is_symlink():
        return "existing shallow file"
    if git(["for-each-ref", "--format=%(refname)"], gitdir).stdout.strip():
        return "existing refs (HEAD may still be unborn)"
    if git(["rev-parse", "--verify", "HEAD^{commit}"], gitdir, check=False).returncode == 0:
        return "existing HEAD commit"
    worktree = root / project.path
    if (worktree / ".git").exists():
        result = git(["-C", str(worktree), "rev-parse", "--verify", "HEAD^{commit}"], check=False)
        if result.returncode == 0:
            return "existing worktree HEAD"
    elif worktree.exists() and (not worktree.is_dir() or any(worktree.iterdir())):
        return "existing nonempty unrecognized worktree"
    if (gitdir / "index").exists():
        return "existing index"
    locks = list(gitdir.glob("*.lock"))
    if locks:
        raise RepairError("Git lock exists; stop concurrent operations: " + str(locks[0]))
    url = git(["remote", "get-url", "aosp"], gitdir).stdout.strip()
    if url != project.url:
        raise RepairError("Unexpected aosp URL for " + project.path + ": " + url)
    return None


def fetch_args(project):
    return ["fetch", "--depth=1", "--update-shallow", "--no-tags", "--no-auto-gc",
            "--recurse-submodules=no", "aosp", "+" + project.source_ref + ":" + project.target_ref]


def validate_fetch(root, project):
    gitdir = project_gitdir(root, project)
    shallow = gitdir / "shallow"
    if not shallow.is_file() or not shallow.read_text().strip():
        raise RepairError("Fetch did not create a nonempty shallow file for " + project.path)
    for line in shallow.read_text().splitlines():
        if not SHA1.fullmatch(line):
            raise RepairError("Malformed shallow boundary for " + project.path)
        git(["cat-file", "-e", line + "^{commit}"], gitdir)
    if git(["rev-parse", "--is-shallow-repository"], gitdir).stdout.strip() != "true":
        raise RepairError("Git does not recognize a shallow repository: " + project.path)
    commit = git(["rev-parse", "--verify", project.target_ref + "^{commit}"], gitdir).stdout.strip()
    fetched = git(["rev-parse", "--verify", "FETCH_HEAD^{commit}"], gitdir).stdout.strip()
    if commit != fetched or (SHA1.fullmatch(project.revision) and commit != project.revision):
        raise RepairError("Fetched commit does not match required ref/pin: " + project.path)
    return commit


def repair(root, project, fetch_timeout):
    # Recheck immediately before mutation, including after the initial dry-run plan.
    reason = selection_reason(root, project)
    if reason is not None:
        raise RepairError("Repository changed since selection: " + project.path + ": " + reason)
    error = ""
    for attempt in range(1, 4):
        if PAUSE_MARKER.exists():
            raise RepairError("Downloads are paused by " + str(PAUSE_MARKER))
        print(json.dumps({"fetch": project.path, "attempt": attempt, "depth": 1}), flush=True)
        try:
            result = git(fetch_args(project), project_gitdir(root, project),
                         check=False, timeout=fetch_timeout)
            if result.stderr:
                print(result.stderr, file=sys.stderr, end="", flush=True)
            if result.returncode == 0:
                commit = validate_fetch(root, project)
                print(json.dumps({"repaired": project.path, "commit": commit,
                                  "ref": project.target_ref, "shallow": True}), flush=True)
                return
            error = "git fetch exit " + str(result.returncode)
        except subprocess.TimeoutExpired:
            error = "git fetch timed out after " + str(fetch_timeout) + " seconds"
        except RepairError as exc:
            # A successful fetch with failed proof requires inspection, not another mutation.
            raise RepairError("Fetch validation failed; metadata retained: " + str(exc)) from exc
        if attempt < 3:
            time.sleep(2 * attempt)
    raise RepairError(project.path + ": " + error + "; stopped after 3 attempts; metadata retained")


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="arc-shallow-repair-test-")
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        git(["init", "--bare", str(self.root / ".repo/manifests.git")])
        git(["config", "remote.origin.url", MANIFEST_URL], self.root / ".repo/manifests.git")
        self.manifest = self.root / "manifest.xml"
        self.manifest.write_text('<manifest><remote name="aosp" fetch=".."/>'
                                 '<default remote="aosp" revision="main"/>'
                                 '<project name="platform/build" path="build/make"/></manifest>')
        self.project = read_projects(self.root, self.manifest)[0]
        self.gitdir = project_gitdir(self.root, self.project)
        git(["init", "--bare", str(self.gitdir)])
        git(["remote", "add", "aosp", self.project.url], self.gitdir)
        self.seed = self.root / "seed"
        git(["init", "-b", "main", str(self.seed)])
        git(["-C", str(self.seed), "-c", "user.name=Fixture", "-c", "user.email=<REDACTED_EMAIL>",
             "commit", "--allow-empty", "-m", "Local fixture"])

    def test_empty_initialized_is_selected(self):
        self.assertIsNone(selection_reason(self.root, self.project))

    def test_fetched_refs_with_unborn_head_are_skipped(self):
        git(["fetch", "--no-tags", str(self.seed), "main:refs/remotes/aosp/main"], self.gitdir)
        self.assertNotEqual(git(["rev-parse", "--verify", "HEAD"], self.gitdir, check=False).returncode, 0)
        self.assertIn("existing refs", selection_reason(self.root, self.project))

    def test_genuine_shallow_unborn_head_is_skipped_and_validated(self):
        git(["fetch", "--depth=1", "--no-tags", self.seed.as_uri(),
             "main:refs/remotes/aosp/main"], self.gitdir)
        self.assertNotEqual(git(["rev-parse", "--verify", "HEAD"], self.gitdir, check=False).returncode, 0)
        self.assertEqual(selection_reason(self.root, self.project), "existing shallow file")
        self.assertRegex(validate_fetch(self.root, self.project), SHA1)

    def test_detached_head_without_refs_is_skipped(self):
        git(["fetch", "--no-tags", str(self.seed), "main"], self.gitdir)
        commit = git(["rev-parse", "FETCH_HEAD"], self.gitdir).stdout.strip()
        git(["update-ref", "--no-deref", "HEAD", commit], self.gitdir)
        self.assertEqual(selection_reason(self.root, self.project), "existing HEAD commit")

    def test_excluded_project_does_not_appear(self):
        git(["init", "--bare", str(self.root / ".repo/projects/excluded.git")])
        self.assertEqual([p.path for p in read_projects(self.root, self.manifest)], ["build/make"])

    def test_bad_remote_and_path_are_rejected(self):
        git(["remote", "set-url", "aosp", "https://example.invalid/platform/build"], self.gitdir)
        with self.assertRaises(RepairError):
            selection_reason(self.root, self.project)
        self.manifest.write_text(self.manifest.read_text().replace('path="build/make"', 'path="../escape"'))
        with self.assertRaises(RepairError):
            read_projects(self.root, self.manifest)

    def test_pin_and_unsupported_revision(self):
        xml = self.manifest.read_text()
        pin = "a" * 40
        self.manifest.write_text(xml.replace('revision="main"', 'revision="' + pin + '"'))
        project = read_projects(self.root, self.manifest)[0]
        self.assertEqual(fetch_args(project)[-1], "+" + pin + ":refs/arc-shallow-repair/" + pin)
        self.manifest.write_text(xml.replace('revision="main"', 'revision="refs/tags/test"'))
        with self.assertRaises(RepairError):
            read_projects(self.root, self.manifest)

    def test_pause_marker_prevents_fetch(self):
        pause = self.root / "DOWNLOADS_PAUSED"
        pause.touch()
        with mock.patch.dict(repair.__globals__, {"PAUSE_MARKER": pause}):
            with mock.patch(__name__ + ".fetch_args", side_effect=AssertionError("fetch attempted")):
                with self.assertRaisesRegex(RepairError, "Downloads are paused"):
                    repair(self.root, self.project, 5)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source_root", nargs="?", type=Path)
    parser.add_argument("effective_manifest", nargs="?", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="validate and print selection without fetching")
    parser.add_argument("--self-test", action="store_true", help="run local-only Git fixture tests")
    parser.add_argument("--fetch-timeout", type=int, default=1800, help="seconds per fetch attempt (default: 1800)")
    args = parser.parse_args()
    if args.self_test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(SelectionTests)
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    if args.source_root is None or args.effective_manifest is None:
        parser.error("SOURCE_ROOT and EFFECTIVE_MANIFEST.xml are required")
    if args.fetch_timeout <= 0:
        parser.error("--fetch-timeout must be positive")
    root = args.source_root.resolve(strict=True)
    projects = read_projects(root, args.effective_manifest)
    candidates = []
    skipped = {}
    for project in projects:
        reason = selection_reason(root, project)
        if reason is None:
            candidates.append(project)
        else:
            skipped[reason] = skipped.get(reason, 0) + 1
    print(json.dumps({"dry_run": args.dry_run, "source_root": str(root),
                      "selected": [{"path": p.path, "revision": p.revision, "url": p.url,
                                    "refspec": fetch_args(p)[-1]} for p in candidates],
                      "skipped": skipped}, indent=2), flush=True)
    if not args.dry_run:
        for project in candidates:
            repair(root, project, args.fetch_timeout)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RepairError, OSError, ET.ParseError, subprocess.TimeoutExpired) as error:
        print("repair-incomplete-shallow: " + str(error), file=sys.stderr)
        sys.exit(1)
