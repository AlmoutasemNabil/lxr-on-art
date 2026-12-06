"""Back up the reviewed Phase 1 checkpoint and its auditable seed evidence.

This is a supplement to source-checkpoint-v7, not a standalone Android tree.
It never claims that GAP-REF-001 or production readiness has been resolved.
"""
import datetime
import hashlib
import io
import json
import shutil
import tarfile
from pathlib import Path

O = Path(__file__).resolve().parent
BACKUP = Path('<USER_HOME><PROJECT_WORKSPACE>/checkpoints/AndroidARC-lxr-phase1-stress-v7-final.tar.gz')
RECEIPT = O / 'phase1-stress-backup-v7.json'

def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()

def read(p):
    return json.loads(p.read_text())

def main():
    assert not BACKUP.exists() and not RECEIPT.exists()
    audit = read(O / 'campaign-combined-audit-v3/summary.json')
    assert audit['status'] == 'passed_with_documented_validator_correction'
    assert audit['records'] == 48000 and audit['original_harness_failures'] == 2
    assert read(O / 'integrity-v7-final.json')['status'] == 'passed'
    assert (O / 'REPORT-STRESS.md').is_file()
    assert (O / 'failure-index-stress-final.json').is_file()
    files = {}
    def add(p, expected=None):
        p = Path(p)
        name = str(p.relative_to(O))
        # Bulk evidence hashes were just verified by the completed combined audit.
        # Archive verification below checks the copied bytes against those hashes.
        if expected is not None:
            digest = expected
        else:
            assert p.is_file() and not p.is_symlink(), str(p)
            digest = sha(p)
        if name in files:
            assert files[name] == digest, name
        files[name] = digest
    def add_tree(folder):
        for p in sorted((O / folder).rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts:
                add(p)
    for suffix in ('*.py', '*.json', '*.md'):
        for p in sorted(O.glob(suffix)):
            add(p)
    add(O / 'failures.jsonl')
    for folder in ('source-checkpoint-v7', 'harness-candidate-v4', 'harness-candidate-v5', 'harness-candidate-v6', 'harness-candidate-v7',
                   'fixtures-candidate-v5', 'validator-v5-order-selfcheck',
                   'partial-v7-revalidation-v5', 'partial-v7-revalidation-v6', 'validator-v6-cycle-selfcheck-v3', 'campaign-combined-audit-v3',
                   'control-matrix-v7-native', 'gate-order-v5-pair-native', 'cycle-endpoint-v6-pair-native',
                   'seed-pilot-v7-native', 'seed-pilot-v7-jobs8-native'):
        add_tree(folder)
    for prefix in ('seed-stress-v7', 'seed-remainder-v7-v5', 'seed-tail-v7-v6'):
        add(O / (prefix + '.log'))
        for name in ('summary.json', 'protocol.json', 'results.jsonl'):
            add(O / (prefix + '-native') / name)
    records = O / 'campaign-combined-audit-v3/records.jsonl'
    assert sha(records) == audit['records_sha256']
    count = 0
    with records.open() as f:
        for line in f:
            row = json.loads(line)
            for name, digest in row['files'].items():
                add(O / name, digest)
            count += 1
    assert count == 48000
    assert shutil.disk_usage(BACKUP.parent).free > 1024**3
    README = '''LXR Phase 1 concurrent-stress checkpoint supplement\n\nThis archive preserves the final report, append-only failure history, candidate\nsource backup, all three validator versions, raw seed evidence and the combined audit.\nBoth stopped campaigns retain their failed_partial status and validator errors.\nThe collector and Java candidate were unchanged when validation moved from v4\nthrough v5 and v6; see gate-order-investigation-v1.json,
cycle-endpoint-investigation-v1.json and the report.\n\nThe native source patch in source-checkpoint-v7 is relative to the earlier\nconcurrent checkpoint, not upstream AOSP. Use that earlier export and its pinned\nAOSP prerequisites to reproduce the build. Native binaries, boot images and\nCargo caches remain in the original build directories and are not in this archive.\n\nCorrectness evidence is restricted to the documented fixtures and schedules.\nGAP-REF-001 remains open. This is neither production readiness nor a performance\nresult, and Phase 2 has not been started by this checkpoint.\n'''.encode()
    manifest_bytes = (json.dumps(files, sort_keys=True, indent=2) + '\n').encode()
    with tarfile.open(BACKUP, 'w:gz', compresslevel=3) as archive:
        for index,name in enumerate(sorted(files),1):
            if index % 1000 == 0:
                assert shutil.disk_usage(BACKUP.parent).free > 1024**3, 'backup free-space floor reached'
            if index % 25000 == 0:
                print('archiving',index,'of',len(files),flush=True)
            archive.add(O / name, arcname='lxr-phase1-stress-v7/' + name, recursive=False)
        for name, data in [('BACKUP-README.txt', README), ('BACKUP-MANIFEST.json', manifest_bytes)]:
            info = tarfile.TarInfo('lxr-phase1-stress-v7/' + name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    expected_members = {**{'lxr-phase1-stress-v7/' + n: h for n, h in files.items()},
        'lxr-phase1-stress-v7/BACKUP-README.txt': hashlib.sha256(README).hexdigest(),
        'lxr-phase1-stress-v7/BACKUP-MANIFEST.json': hashlib.sha256(manifest_bytes).hexdigest()}
    seen = set()
    print('archive written; verifying every member',flush=True)
    with tarfile.open(BACKUP, 'r|gz') as archive:
        for member in archive:
            assert member.isfile() and member.name in expected_members and member.name not in seen
            h = hashlib.sha256()
            stream = archive.extractfile(member)
            for b in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(b)
            assert h.hexdigest() == expected_members[member.name], member.name
            seen.add(member.name)
            if len(seen) % 25000 == 0:
                print('verified archive members',len(seen),'of',len(expected_members),flush=True)
    assert seen == set(expected_members)
    receipt = {'status': 'verified_checkpoint_backup', 'scope': 'Phase1 scoped correctness checkpoint; GAP-REF-001 open',
        'archive': str(BACKUP), 'archive_sha256': sha(BACKUP), 'archive_bytes': BACKUP.stat().st_size,
        'files_verified': len(seen), 'seed_records': count, 'combined_audit_sha256': sha(O / 'campaign-combined-audit-v3/summary.json'),
        'report_sha256': sha(O / 'REPORT-STRESS.md'), 'all_archive_files_verified': True,
        'raw_hash_source': 'completed campaign-combined-audit-v3; every archived member reverified',
        'packaging_script_sha256': sha(Path(__file__)),
        'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    RECEIPT.write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt), flush=True)

if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        with (O / 'failures.jsonl').open('a') as f:
            f.write(json.dumps({'id': 'PHASE1-STRESS-BACKUP-V7-V2', 'category': 'checkpoint_backup',
                'status': 'open', 'summary': repr(error),
                'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
        raise
