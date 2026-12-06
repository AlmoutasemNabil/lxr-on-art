#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Reuse a clean scan, optionally verifying an exact sequence of ART patches.

The caller must know no other source edits occurred after the recorded scan.
Non-ART worktree checks are deliberately reused, not repeated. Original scan
timestamps and artifacts remain the source of that evidence.
"""
import argparse
import concurrent.futures
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('source', type=Path)
parser.add_argument('record', type=Path)
parser.add_argument('--art-patch', type=Path, action='append', default=[],
                    help='ART-relative Git patch; repeat in application order')
args = parser.parse_args()
source, record = args.source.resolve(), args.record.resolve()
git_env = os.environ.copy()
# Baseline status may refresh its index opportunistically. Verification must not
# persist such changes, including when the caller supplied no patches.
git_env['GIT_OPTIONAL_LOCKS'] = '0'


def git(path, *arguments, env=None):
    return subprocess.run(
        ['git', '-c', 'core.fsmonitor=false', '-c', 'core.splitIndex=false',
         '-C', str(path), *arguments],
        env=git_env if env is None else env, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, check=True).stdout.strip()


def verify_art_patches(art, patch_paths):
    patches = []
    for path in patch_paths:
        path = path.resolve()
        data = path.read_bytes()
        patches.append({'source_path': str(path), 'data': data,
                        'sha256': hashlib.sha256(data).hexdigest()})

    # --cached alone still writes new blob objects into the real repository.
    # Borrow existing objects read-only and keep every newly created object,
    # index entry and patch input in a disposable directory instead.
    objects = Path(git(art, 'rev-parse', '--path-format=absolute', '--git-path', 'objects'))
    with tempfile.TemporaryDirectory(prefix='androidarc-expected-art-') as directory:
        temporary = Path(directory)
        (temporary / 'objects').mkdir()
        temporary_env = git_env.copy()
        temporary_env['GIT_INDEX_FILE'] = str(temporary / 'index')
        temporary_env['GIT_OBJECT_DIRECTORY'] = str(temporary / 'objects')
        # Git accepts C-style quoted alternate paths, including spaces/colons.
        temporary_env['GIT_ALTERNATE_OBJECT_DIRECTORIES'] = json.dumps(
            str(objects), ensure_ascii=False)
        git(art, 'read-tree', 'HEAD', env=temporary_env)
        for index, patch in enumerate(patches, 1):
            patch_file = temporary / f'{index:04d}.patch'
            patch_file.write_bytes(patch['data'])
            try:
                git(art, 'apply', '--cached', '--whitespace=nowarn', '--', str(patch_file),
                    env=temporary_env)
            except subprocess.CalledProcessError as error:
                raise SystemExit(
                    f'Expected ART patch {index} does not apply in the supplied order: '
                    f'{patch["source_path"]}\n{error.stderr.strip()}') from error
        expected_tree = git(art, 'write-tree', env=temporary_env)
        try:
            git(art, '-c', 'core.fileMode=true', '-c', 'core.symlinks=true',
                'diff', '--exit-code', '--name-status', '--no-ext-diff', '--no-textconv', '--',
                env=temporary_env)
        except subprocess.CalledProcessError as error:
            raise SystemExit('ART worktree differs from the expected patch sequence\n'
                             + error.stdout.strip() + '\n' + error.stderr.strip()) from error
        unexpected = git(art, 'ls-files', '--others', '--exclude-standard', '-z',
                         env=temporary_env)
        if unexpected:
            raise SystemExit('ART has unexpected untracked files outside the expected patch sequence')
    return patches, expected_tree


completed = json.loads((record / 'source-checks-complete.json').read_text())
if completed['status_exit_code'] != 0 or completed['diff_exit_code'] != 0:
    raise SystemExit('Prior source verification did not complete successfully')
for name in ['manifest.xml', 'status.txt', 'changes.diff']:
    if hashlib.sha256((record / name).read_bytes()).hexdigest() != completed['sha256'][name]:
        raise SystemExit(f'Prior verification artifact changed: {name}')
if (record / 'status.txt').read_text().strip() != 'nothing to commit (working directory clean)':
    raise SystemExit('Prior source status is not a successful clean scan')
if (record / 'changes.diff').read_bytes():
    raise SystemExit('Prior source diff is not empty')
projects = ET.parse(record / 'manifest.xml').getroot().findall('project')
if not projects:
    raise SystemExit('Prior manifest contains no projects')
paths = [project.get('path') or project.get('name') for project in projects]
if len(set(paths)) != len(paths) or paths.count('art') != 1:
    raise SystemExit('Prior manifest must have unique paths and exactly one ART project')
current_paths = set((source / '.repo/project.list').read_text().splitlines())
if set(paths) != current_paths:
    raise SystemExit('Checkout project inventory changed since the source scan')

def check_head(project):
    relative = project.get('path') or project.get('name')
    path = (source / relative).resolve()
    if not path.is_relative_to(source):
        raise ValueError(f'Project outside source tree: {relative}')
    expected = project.get('revision')
    actual = git(path, 'rev-parse', '--verify', 'HEAD')
    if actual != expected:
        raise ValueError(f'Project revision changed since source scan: {relative}')
    return {'path': relative, 'head': actual}

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    verified = list(pool.map(check_head, projects))
patches = []
if args.art_patch:
    patches, expected_tree = verify_art_patches(source / 'art', args.art_patch)
elif git(source / 'art', 'status', '--porcelain'):
    raise SystemExit('ART has local changes; refusing a baseline build')
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
evidence = {
    'checked_utc': stamp,
    'original_source_record': str(record),
    'scope': 'current project HEADs and fresh ART status; other worktree checks reused',
    'caller_assertion': 'No source edits since the completed clean scan',
    'artifacts': {
        name: {'sha256': hashlib.sha256((record / name).read_bytes()).hexdigest(),
               'mtime_utc': datetime.fromtimestamp((record / name).stat().st_mtime,
                                                   timezone.utc).isoformat()}
        for name in ['manifest.xml', 'status.txt', 'changes.diff']
    },
    'projects': verified,
}
if patches:
    # Only successful verification creates this archive. A unique directory
    # prevents two invocations in the same second from replacing patch evidence.
    archive = Path(tempfile.mkdtemp(prefix=f'reuse-{stamp}-', dir=record))
    archived_patches = []
    for index, patch in enumerate(patches, 1):
        name = f'{index:04d}.patch'
        (archive / name).write_bytes(patch['data'])
        archived_patches.append({
            'order': index, 'source_path': patch['source_path'], 'archive_path': name,
            'sha256': patch['sha256'], 'bytes': len(patch['data']),
        })
    evidence.update({
        'scope': 'current project HEADs and ART worktree verified against expected patches; '
                 'non-ART worktree checks reused from the original scan',
        'caller_assertion': 'No source edits outside the supplied ART patches since the '
                            'completed clean scan',
        'art_verification': {
            'base_head': next(project['head'] for project in verified if project['path'] == 'art'),
            'expected_tree': expected_tree,
            'method': 'temporary index from HEAD, sequential git apply --cached, '
                      'git diff against worktree, unexpected-untracked check',
            'untracked_policy': 'reject files absent from expected index unless ignored by '
                                'standard Git rules',
            'patches': archived_patches,
        },
    })
    output = archive / 'reuse.json'
else:
    output = record / f'reuse-{stamp}.json'
output.write_text(json.dumps(evidence, indent=2) + '\n')
print(f'Reusing earlier clean source scan; {len(verified)} project HEADs verified: {output}',
      flush=True)
