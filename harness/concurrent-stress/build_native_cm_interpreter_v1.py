"""Link the validated collector into interpreter ART; compiled-mode tools remain pending."""
import json
import shutil
import subprocess
from pathlib import Path
import runner as r
O = r.O; A = Path(r.C['art']); B = Path(r.C['output'])
native = json.loads((O/'native-cm-source-manifest-v2.json').read_text())
for name, digest in native['files'].items(): assert r.sha(A/name) == digest
core = json.loads((O/'core-cm-test-summary-v12.json').read_text())
assert core['status'] == 'passed' and core['selected_test_executions'] == 9
assert all(row['valid'] for row in core['results'])
manifest_path = O/'rust-source-cm-stage-v4.json'
rust = json.loads((O/'rust-build-receipt-cm-stage-v4.json').read_text())
assert r.sha(manifest_path) == rust['source_manifest_sha256']
for name, digest in json.loads(manifest_path.read_text()).items(): assert r.sha(O/name) == digest
rust_command = json.loads((O/'rust-release-cm-stage-v4.json').read_text())['argv']
target_dir = next(arg.split('=', 1)[1] for arg in rust_command
                  if arg.startswith('CARGO_TARGET_DIR='))
assert target_dir.startswith('/record/')
archive = O/target_dir.removeprefix('/record/')/'release/libmmtk_art_headless_host.a'
assert r.sha(archive) == rust['archive_sha256']
shutil.copy2(archive, A/'tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a')
subprocess.run(['git', '-C', str(A), 'add', '-A'], check=True)
base = json.loads((O/'source-build-split-v1.json').read_text())['tree']
subprocess.run(['git', '-C', str(A), 'diff', '--cached', '--check', base], check=True)
tree = subprocess.check_output(['git', '-C', str(A), 'write-tree'], text=True).strip()
H = r.C['container_output']+'/host/linux-x86/'
targets = [H+'lib64/'+name for name in ['libart.so', 'libartd.so',
           'libart_headless_smoke.so', 'libart_headless_smoked.so', 'libmmtk_art_headless_host.so']]
r.save(O/'source-build-cm-interpreter-v1.json', {'tree': tree,
       'rust_source_manifest_sha256': r.sha(manifest_path),
       'core_test_summary_sha256': r.sha(O/'core-cm-test-summary-v12.json'),
       'native_manifest_sha256': r.sha(O/'native-cm-source-manifest-v2.json'),
       'execution_profile': 'interpreter_only', 'compiler_tools_pending': True})
prior = json.loads((O/'native-precompile-cm-v2.json').read_text())['argv']
argv = prior[prior.index('timeout')+3:-2] + targets
r.run('native-link-cm-interpreter-v1', argv, writable=True, seconds=1200)
for name, digest in native['files'].items(): assert r.sha(A/name) == digest
subprocess.run(['git', '-C', str(A), 'add', '-A'], check=True)
assert subprocess.check_output(['git', '-C', str(A), 'write-tree'], text=True).strip() == tree
result = {'tree': tree, 'label': 'cm-interpreter-v1', 'lxr_audit': True,
          'concurrent_enabled': True, 'execution_profile': 'interpreter_only',
          'compiler_tools_pending': True, 'artifacts': {}, 'rust_archive_sha256': rust['archive_sha256']}
for target in targets[:-1]:
    result['artifacts'][target] = {'path': target,
        'sha256': r.sha(B/target.removeprefix(r.C['container_output']+'/'))}
result['collector'] = {'path': targets[-1],
    'sha256': r.sha(B/'host/linux-x86/lib64/libmmtk_art_headless_host.so')}
r.save(O/'build-receipt-cm-interpreter-v1.json', result)
r.save(O/'build-receipt.json', result)
print('CONCURRENT INTERPRETER RUNTIME READY', tree, flush=True)
