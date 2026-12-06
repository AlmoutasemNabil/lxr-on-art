import json
from pathlib import Path
import runner as r
old = json.loads((r.O/'native-precompile-cm-v1.json').read_text())['argv']
argv = old[old.index('timeout') + 3:]
manifest = json.loads((r.O/'native-cm-source-manifest-v2.json').read_text())
for name, digest in manifest['files'].items(): assert r.sha(Path(manifest['root'])/name) == digest
r.run('native-precompile-cm-v2', argv, writable=True, seconds=600)
for name, digest in manifest['files'].items(): assert r.sha(Path(manifest['root'])/name) == digest
targets = json.loads((r.O/'native-precompile-protocol-cm-v1.json').read_text())['targets']
r.save(r.O/'native-precompile-receipt-cm-v2.json', {'status': 'passed',
       'manifest_sha256': r.sha(r.O/'native-cm-source-manifest-v2.json'),
       'executable_link_or_runtime_test': False,
       'artifacts': {p: r.sha(Path(r.C['output'])/p.removeprefix(r.C['container_output']+'/'))
                     for p in targets}})
print('NATIVE STATIC ARCHIVES PASSED; NO CM RUNTIME RUN YET', flush=True)
