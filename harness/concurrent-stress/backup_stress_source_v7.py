"""Save frozen candidate source separately from unfinished stress evidence."""
import hashlib
import json
import shutil
import subprocess
import tarfile
from pathlib import Path
import runner as r

O = r.O
D = O / 'source-checkpoint-v7'
backup = Path('<USER_HOME><PROJECT_WORKSPACE>/checkpoints/AndroidARC-lxr-stress-source-v7-20261115.tar.gz')
assert not D.exists() and not backup.exists()
assert json.loads((O / 'integrity-v7-during-start.json').read_text())['status'] == 'passed'
D.mkdir()
base = '8869db5bd8f4aa16a97cc0be1b993cc663e44372'
head = json.loads((O / 'build-receipt.json').read_text())['tree']
patch = subprocess.check_output(['git', 'diff', '--binary', base, head, '--', '.',
        ':(exclude)tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a'], cwd=r.C['art'])
assert patch and b'GIT binary patch' not in patch
subprocess.run(['git', 'apply', '--reverse', '--check', '-'], cwd=r.C['art'], input=patch, check=True)
(D / 'art-stress-v7.patch').write_bytes(patch)

def copy(source, target):
    assert source.is_file() and not source.is_symlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    assert r.sha(source) == r.sha(target)

for folder in ('stress-v7-source-snapshot', 'fixtures-candidate-v5', 'harness-candidate-v4'):
    for p in sorted((O / folder).rglob('*')):
        if p.is_file() and '__pycache__' not in p.parts:
            copy(p, D / p.relative_to(O))
for name in ('config.json', 'protocol.json', 'build-receipt-stress-v4.json',
             'rust-build-receipt-stress-v7.json', 'rust-build-receipt-stress-v7-debug.json',
             'rust-test-receipt-stress-v7.json', 'rust-source-stress-v7.json',
             'core-cm-source-manifest-stress-v7.json', 'core-cm-test-summary-stress-v7.json',
             'native-cm-source-manifest-stress-v3.json', 'integrity-v7-during-start.json',
             'seed-manifest-audit-v2.json'):
    copy(O / name, D / 'receipts' / name)
for p in sorted(O.glob('*.py')):
    copy(p, D / 'drivers' / p.name)
(D / 'README.md').write_text('''# Frozen LXR source candidate v7

This is a source backup made while the Phase 1 seed campaign is still running.
It is not a completion report, performance result, or complete Android distribution.

The native source patch is relative to the earlier concurrent checkpoint ART tree
8869db5bd8f4aa16a97cc0be1b993cc663e44372. It excludes the rebuilt Rust archive.
The native build receipt records the full resulting tree and binary hashes.
The core and binding source snapshots are frozen v7; Java fixtures are candidate v5.
The harness snapshot is v4 and includes the predeclared 48,000 seed plan.

Use the earlier lxr-concurrent-phase1 source export and its AOSP prerequisites,
then apply art-stress-v7.patch and rebuild the Rust/native artifacts from this source.
Build paths and the pinned container image are recorded in receipts/config.json.
Restore the original core-cm-staging and rust-cm-staging relative directory layout,
or adapt paths in a new working copy. Historical drivers are included for auditability;
their labels are not interchangeable with the current build receipts.

The backup excludes generated native binaries, boot images, Cargo caches and the
unfinished stress-run logs. These remain in their original results/build locations.
Do not infer that a test completed merely because its source or seed is present here.
''')
manifest = {str(p.relative_to(D)): r.sha(p) for p in sorted(D.rglob('*')) if p.is_file()}
r.save(D / 'MANIFEST.json', manifest)
backup.parent.mkdir(parents=True, exist_ok=True)
with tarfile.open(backup, 'w:gz') as archive:
    archive.add(D, arcname=D.name)
with tarfile.open(backup, 'r:gz') as archive:
    members = {m.name: m for m in archive.getmembers() if m.isfile()}
    complete = {**manifest, 'MANIFEST.json': r.sha(D / 'MANIFEST.json')}
    assert len(members) == len(complete)
    for name, expected in complete.items():
        assert hashlib.sha256(archive.extractfile(members[D.name + '/' + name]).read()).hexdigest() == expected, name
r.save(O / 'source-checkpoint-v7.json', {'status': 'verified_source_backup',
       'phase1_complete': False, 'export': str(D), 'backup': str(backup),
       'archive_sha256': r.sha(backup), 'archive_bytes': backup.stat().st_size,
       'files': len(complete), 'art_base_tree': base, 'art_candidate_tree': head,
       'patch_reverse_check': 'passed', 'all_archive_files_verified': True})
print(json.dumps({'backup': str(backup), 'files': len(complete), 'bytes': backup.stat().st_size}), flush=True)
