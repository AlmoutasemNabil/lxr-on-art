"""Freeze current reference fixture and its actual v2 validator, then rebuild DEX."""
import json
import shutil
import subprocess
from pathlib import Path
import runner as r

O = r.O
S = O/'cm-reference-staging'
D = S/'reference-java-v3'
D.mkdir()
(D/'classes').mkdir(); (D/'dex').mkdir()
old = json.loads((S/'reference-java-v1-source.json').read_text())
# Java, JNI wrapper and the pretest hypotheses are unchanged; the old unused
# v1 validator mismatch is preserved rather than rewriting its old manifest.
for name in ['ReferenceConcurrentFixture.java', 'jni_wrappers.cc.inc', 'pretest-protocol.json']:
    assert r.sha(S/name) == old['files'][name], name
assert r.sha(S/'validate_reference_v1.py') == r.sha(S/'reference-java-v1/validator-at-failed-preflight.py')
names = ['ReferenceConcurrentFixture.java', 'jni_wrappers.cc.inc',
         'pretest-protocol.json', 'validate_reference_v2.py']
manifest = S/'reference-java-v3-source.json'
r.save(manifest, {'label': 'reference-java-v3', 'status': 'source_frozen_before_javac',
    'files': {name: r.sha(S/name) for name in names},
    'reason': 'New immutable artifact uses the actual v2 validator; v1 preflight mismatch remains recorded.'})
jdk = Path('<ANDROID_STUDIO>/Contents/jbr/Contents/Home/bin')
d8 = Path(r.C['output'])/'host/linux-x86/framework/d8.jar'
r.save(D/'toolchain.json', {'d8_jar': str(d8), 'd8_sha256': r.sha(d8), 'javac': str(jdk/'javac'), 'java': str(jdk/'java'), 'build_driver_sha256': r.sha(__file__)})
commands = [[str(jdk/'javac'), '--release', '11', '-Xlint:all', '-d', str(D/'classes'),
             str(S/'ReferenceConcurrentFixture.java')]]
try:
    with (D/'build.log').open('x') as log:
        subprocess.run(commands[0], stdout=log, stderr=subprocess.STDOUT, check=True)
        commands.append([str(jdk/'java'), '-cp', str(d8), 'com.android.tools.r8.D8',
                         '--min-api', '28', '--output', str(D/'dex'),
                         *map(str, sorted((D/'classes').glob('*.class')))])
        subprocess.run(commands[-1], stdout=log, stderr=subprocess.STDOUT, check=True)
    prior = json.loads((S/'reference-java-v1/build-receipt.json').read_text())
    # Matching bytecode hashes preserve the independently checked guard-field
    # read/write evidence, despite the corrected validator packaging.
    for name, digest in prior['artifacts'].items():
        if name.startswith(('classes/', 'dex/')): assert r.sha(D/name) == digest, name
    for name, digest in json.loads(manifest.read_text())['files'].items():
        assert r.sha(S/name) == digest, name
    r.save(D/'build-receipt.json', {'label': 'reference-java-v3', 'status': 'java_dex_built_unrun',
        'source_manifest_sha256': r.sha(manifest), 'commands': commands, 'toolchain_receipt_sha256': r.sha(D/'toolchain.json'),
        'artifacts': {str(p.relative_to(D)): r.sha(p) for sub in ['classes', 'dex']
                      for p in (D/sub).iterdir() if p.is_file()},
        'bytecode_identical_to_v1': True, 'bytecode_evidence': prior['bytecode_evidence'],
        'prior_receipt_sha256': r.sha(S/'reference-java-v1/build-receipt.json')})
    print('REFERENCE FIXTURE V3 READY; bytecode identical to v1', flush=True)
except BaseException as error:
    r.failure('reference-java-v3', repr(error))
    raise
