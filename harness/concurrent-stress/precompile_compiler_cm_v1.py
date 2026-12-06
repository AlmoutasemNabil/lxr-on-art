"""Compile remaining C++ static libraries while the Rust candidate is validated."""
import json
from pathlib import Path
import runner as r
O = r.O
manifest = json.loads((O/'native-cm-source-manifest-v2.json').read_text())
for name, digest in manifest['files'].items(): assert r.sha(Path(manifest['root'])/name) == digest
old = json.loads((O/'native-precompile-cm-v2.json').read_text())['argv']
argv = old[old.index('timeout')+3:-2]
names = ['libart-compiler', 'libartd-compiler', 'libdex2oat_static', 'libdex2oatd_static']
targets = [r.C['container_output']+'/host/linux-x86/obj/STATIC_LIBRARIES/' + name
           + '_intermediates/' + name + '.a' for name in names]
r.save(O/'compiler-precompile-protocol-cm-v1.json', {
    'targets': targets, 'source_manifest_sha256': r.sha(O/'native-cm-source-manifest-v2.json'),
    'purpose': 'Compile only; do not link or execute the unvalidated collector.'})
r.run('compiler-precompile-cm-v1', argv+targets, writable=True, seconds=1800)
for name, digest in manifest['files'].items(): assert r.sha(Path(manifest['root'])/name) == digest
r.save(O/'compiler-precompile-receipt-cm-v1.json', {'status': 'passed',
    'artifacts': {p: r.sha(Path(r.C['output'])/p.removeprefix(r.C['container_output']+'/'))
                  for p in targets}, 'executable_link_or_test': False})
print('COMPILER STATIC ARCHIVES READY', flush=True)
