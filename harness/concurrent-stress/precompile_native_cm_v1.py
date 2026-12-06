"""Compile reviewed C++ static archives only. Does not link/run a CM runtime."""
import json
import shutil
import subprocess
from pathlib import Path
import runner as r

O = r.O
A = Path(r.C['art'])
assert json.loads((O / 'compatibility-split-v1.json').read_text())['status'] == 'passed'
manifest_path = O / 'native-cm-source-manifest-v1.json'
manifest = json.loads(manifest_path.read_text())
for name, digest in manifest['files'].items():
    source = O / manifest['stage'] / name
    assert r.sha(source) == digest, name
    if r.sha(A / name) != digest:
        shutil.copy2(source, A / name)
subprocess.run(['git', '-C', str(A), 'add', '-A'], check=True)
base = json.loads((O / 'source-build-split-v1.json').read_text())['tree']
subprocess.run(['git', '-C', str(A), 'diff', '--cached', '--check', base], check=True)
tree = subprocess.check_output(['git', '-C', str(A), 'write-tree'], text=True).strip()
targets = [r.C['container_output'] + '/host/linux-x86/obj/STATIC_LIBRARIES/' + name +
           '_intermediates/' + name + '.a' for name in ('libart-runtime', 'libartd-runtime')]
r.save(O / 'native-precompile-protocol-cm-v1.json', {
    'hypothesis': 'Reviewed concurrent native callbacks compile with ART lock annotations and ABI checks.',
    'falsifier': 'Compiler or static archive construction error.',
    'native_tree': tree, 'source_manifest_sha256': r.sha(manifest_path),
    'targets': targets, 'executable_link_or_runtime_test': False,
    'rust_archive': 'The prior stopped archive remains installed; it is not linked by these targets.'})
argv = ['env', 'JAVA_HOME=/src/prebuilts/jdk/jdk21/linux-x86',
        'PATH=/src/prebuilts/jdk/jdk21/linux-x86/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
        '/src/prebuilts/build-tools/linux-x86/bin/ninja', '-f',
        r.C['container_output'] + '/combined-module_x86_64-build-art-host.ninja',
        '-d', 'keeprsp', '-j6', '-k8', *targets]
r.run('native-precompile-cm-v1', argv, writable=True, seconds=3600)
for name, digest in manifest['files'].items():
    assert r.sha(A / name) == digest, name
r.save(O / 'native-precompile-receipt-cm-v1.json', {
    'status': 'passed', 'native_tree': tree, 'executable_link_or_runtime_test': False,
    'artifacts': {p: r.sha(Path(r.C['output']) / p.removeprefix(r.C['container_output'] + '/'))
                  for p in targets}})
print('NATIVE CM STATIC ARCHIVES COMPILED; NOT LINKED OR RUN', flush=True)
