"""Verify the frozen source/binary identity without rebuilding or changing files."""
import json
import subprocess
import sys
from pathlib import Path
import runner as r

O = r.O
label = sys.argv[1]
harness = sys.argv[2] if len(sys.argv) > 2 else 'harness-candidate-v4'
out = O / (label + '.json')
assert not out.exists()
native = json.loads((O / 'build-receipt.json').read_text())
rust = json.loads((O / 'rust-build-receipt-stress-v7.json').read_text())
source = O / 'rust-source-stress-v7.json'
core = O / 'core-cm-source-manifest-stress-v7.json'
assert r.sha(source) == native['rust_source_manifest_sha256'] == rust['source_manifest_sha256']
assert r.sha(core) == rust['core_manifest_sha256']
sources = json.loads(source.read_text())
for name, digest in sources.items():
    assert r.sha(O / name) == digest, name
    root, relative = name.split('/', 1)
    frozen = O / 'stress-v7-source-snapshot' / {'core-cm-staging': 'core', 'rust-cm-staging': 'rust'}[root] / relative
    assert r.sha(frozen) == digest, str(frozen)
native_manifest = O / 'native-cm-source-manifest-stress-v3.json'
assert r.sha(native_manifest) == native['native_manifest_sha256']
manifest = json.loads(native_manifest.read_text())
for name, digest in manifest['files'].items():
    assert r.sha(Path(manifest['root']) / name) == digest, name
subprocess.run(['git', 'diff', '--quiet', native['tree'], '--'], cwd=r.C['art'], check=True)
for row in [*native['artifacts'].values(), native['collector']]:
    host = Path(r.C['output']) / Path(row['path']).relative_to(r.C['container_output'])
    assert r.sha(host) == row['sha256'], str(host)
profile = json.loads((O / 'collector-profiles-stress-v7/debug/receipt.json').read_text())
for key in ('path', 'wrapper'):
    host = O / Path(profile[key]).relative_to('/record')
    digest = profile['sha256' if key == 'path' else 'wrapper_sha256']
    assert r.sha(host) == digest
for name, digest in json.loads((O / harness / 'manifest.json').read_text()).items():
    assert r.sha(O / name) == digest, name
r.save(out, {'status': 'passed', 'native_tree': native['tree'],
    'native_receipt_sha256': r.sha(O / 'build-receipt.json'),
    'rust_core_source_files': len(sources), 'native_manifest_files': len(manifest['files']),
    'source_snapshot_matches': True, 'tracked_art_matches_tree': True,
    'native_artifact_hashes_match': True, 'debug_collector_hash_matches': True,
    'frozen_harness_matches': True, 'harness': harness, 'scope': 'identity_verification_only'})
print(out.name, 'passed', flush=True)
