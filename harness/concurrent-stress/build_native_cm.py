"""Build a frozen, tested CM candidate; all versions are explicit inputs."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path
import runner as r

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--rust-version', required=True)
p.add_argument('--core-version', required=True)
p.add_argument('--native-version', required=True)
p.add_argument('--label', required=True)
args = p.parse_args()
O = r.O; A = Path(r.C['art']); B = Path(r.C['output'])
native_path = O / ('native-cm-source-manifest-' + args.native_version + '.json')
native = json.loads(native_path.read_text())
for name, digest in native['files'].items(): assert r.sha(A/name) == digest, name
core_path = O / ('core-cm-test-summary-' + args.core_version + '.json')
core = json.loads(core_path.read_text())
assert core['tests_selected'] == core['tests_passed'] == 12
assert len(core['results']) == core['strict_selectors'] == 10
assert sum(row['selected'] for row in core['results']) == 12
assert all(row['selected'] == row['passed'] and row['selected'] > 0 for row in core['results'])
assert r.sha(core['source_manifest']) == core['source_manifest_sha256']
for row in core['results']:
    checked = json.loads(Path(row['validated_receipt']).read_text())
    assert checked['valid'] and checked['expected'] == row['selected'], row['name']
audits = core['audit_sanity_tests']
assert len(audits) >= 2 and all(count == 1 for count in audits.values())
audit_logs = []
for name in audits:
    assert json.loads((O/(name+'.json')).read_text())['exit_code'] == 0, name
    log = (O/(name+'.log')).read_text()
    assert 'running 1 test' in log and 'test result: ok. 1 passed; 0 failed;' in log, name
    audit_logs.append(log)
assert any('clean_and_mutant_compiled_slot_after_owner_scan_gate' in log for log in audit_logs)
assert any('mock_test_lxr_initial_interrupted_rc_final_native_and_weak_order' in log for log in audit_logs)
for name, digest in json.loads(Path(core['source_manifest']).read_text()).items():
    assert r.sha(O/'core-cm-staging'/name) == digest, name
manifest_path = O / ('rust-source-' + args.rust_version + '.json')
rust = json.loads((O/('rust-build-receipt-' + args.rust_version + '.json')).read_text())
assert rust.get('sanity_enabled') is True, 'This stress candidate requires genuine MMTk sanity'
assert rust.get('profile', 'release') == 'release'
assert 'headless_sanity' in rust['features']
assert r.sha(manifest_path) == rust['source_manifest_sha256']
for name, digest in json.loads(manifest_path.read_text()).items(): assert r.sha(O/name) == digest, name
rust_command = json.loads((O/(rust['build'] + '.json')).read_text())['argv']
target_dir = next(arg.split('=', 1)[1] for arg in rust_command if arg.startswith('CARGO_TARGET_DIR='))
assert target_dir.startswith('/record/')
archive = O/target_dir.removeprefix('/record/')/'release/libmmtk_art_headless_host.a'
assert r.sha(archive) == rust['archive_sha256']
shutil.copy2(archive, A/'tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a')
subprocess.run(['git', '-C', str(A), 'add', '-A'], check=True)
base = json.loads((O/'source-build-split-v1.json').read_text())['tree']
subprocess.run(['git', '-C', str(A), 'diff', '--cached', '--check', base], check=True)
tree = subprocess.check_output(['git', '-C', str(A), 'write-tree'], text=True).strip()
H = r.C['container_output'] + '/host/linux-x86/'
targets = [H+n for n in ['lib64/libart.so', 'lib64/libartd.so',
    'lib64/libart_headless_smoke.so', 'lib64/libart_headless_smoked.so',
    'bin/dex2oat64', 'bin/dex2oatd64', 'lib64/libmmtk_art_headless_host.so']]
provenance = {'tree': tree, 'rust_source_manifest_sha256': r.sha(manifest_path),
    'core_test_summary_sha256': r.sha(core_path), 'native_manifest_sha256': r.sha(native_path),
    'driver_sha256': r.sha(__file__), 'compiler_tools_pending': False}
r.save(O/('source-build-' + args.label + '.json'), provenance)
argv = ['env', 'JAVA_HOME=/src/prebuilts/jdk/jdk21/linux-x86',
    'PATH=/src/prebuilts/jdk/jdk21/linux-x86/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
    '/src/prebuilts/build-tools/linux-x86/bin/ninja', '-f',
    r.C['container_output']+'/combined-module_x86_64-build-art-host.ninja',
    '-d', 'keeprsp', '-d', 'keepdepfile', '-j6', '-k8', *targets]
r.run('native-build-' + args.label, argv, writable=True, seconds=1800)
for name, digest in native['files'].items(): assert r.sha(A/name) == digest, name
for name, digest in json.loads(manifest_path.read_text()).items(): assert r.sha(O/name) == digest, name
subprocess.run(['git', '-C', str(A), 'add', '-A'], check=True)
assert subprocess.check_output(['git', '-C', str(A), 'write-tree'], text=True).strip() == tree
result = dict(provenance, label=args.label, lxr_audit=True, concurrent_enabled=True,
    sanity_enabled=True, rust_features=rust['features'],
    execution_profile='interpreter_and_restricted_compiled',
    artifacts={target: {'path': target, 'sha256': r.sha(B/target.removeprefix(r.C['container_output']+'/'))}
               for target in targets[:-1]},
    collector={'path': targets[-1], 'sha256': r.sha(B/'host/linux-x86/lib64/libmmtk_art_headless_host.so')},
    rust_archive_sha256=rust['archive_sha256'])
r.save(O/('build-receipt-' + args.label + '.json'), result)
r.save(O/'build-receipt.json', result)
print('CONCURRENT ART READY', args.label, tree, flush=True)
