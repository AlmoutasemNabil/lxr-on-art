"""All 48 existing outcomes on diagnostic audit-on/sanity-off binaries."""
import json
import sys
from pathlib import Path
sys.path.insert(0, '/record')
sys.path.insert(0, '/measurement')
from diagnostic_case_v2 import run_case, sha, save
sys.path.insert(0, '/tools')
import host_art_boot as boot

P = Path('/measurement')
O = Path('/record')
H = Path('/src/out/mmtk-headless-v2/host/linux-x86')
native_path = O / 'closeout/native-fix-v2-receipt.json'
native = json.loads(native_path.read_text())
java_path = O / 'fixtures-candidate-v5/receipt.json'
java = json.loads(java_path.read_text())
assert sha(O / 'dex/classes.dex') == java['dex_sha256']
collectors = {}
for profile in ('debug', 'release'):
    receipt = P / ('collector-diagnostic-' + profile) / 'receipt.json'
    item = json.loads(receipt.read_text())
    assert item['profile'] == profile and not item['sanity_enabled'] and item['audit_enabled']
    assert sha(item['path']) == item['sha256'] and sha(item['wrapper']) == item['wrapper_sha256']
    assert item['base_native_receipt_sha256'] == sha(native_path)
    collectors[profile] = item
assert collectors['debug']['source_manifest_sha256'] == collectors['release']['source_manifest_sha256']
ctx = {'native': native, 'java': java, 'java_label': 'fixtures-candidate-v5',
       'profile_label': 'diagnostic_audit_on_sanity_off', 'collectors': collectors,
       'boot': boot.boot_configuration(H, 64), 'native_receipt_sha256': sha(native_path),
       'java_receipt_sha256': sha(java_path), 'driver_sha256': sha(P / 'diagnostic_case_v2.py'),
       'validator_sha256': sha(P / 'diagnostic_validate_stress_case.py')}
label = sys.argv[1]
out = P / label
out.mkdir()
rows = []
for variant in ('debug', 'release'):
    for case in ('cycle', 'references', 'satb', 'weak-java', 'weak-jni'):
        modes = ('interpreted',) if case in ('cycle', 'references') else (
            ('conservative', 'optimized', 'inline') if case == 'satb' else
            ('interpreted', 'conservative', 'optimized', 'inline'))
        mutations = ('none',) if case in ('cycle', 'references') else (
            'none', {'satb': 'compiled-satb', 'weak-java': 'java-weak', 'weak-jni': 'jni-weak'}[case])
        for mode in modes:
            for mutation in mutations:
                run_label = '/'.join((label, '-'.join((variant, case, mode, mutation))))
                result = run_case(variant, case, mode, 835029184671, mutation, run_label, ctx)
                rows.append(result)
                save(out / 'summary.json', {'status': 'running', 'completed': len(rows), 'runs': rows})
                print(len(rows), variant, case, mode, mutation, result['status'], flush=True)
assert len(rows) == 48
bad = [x for x in rows if x['status'] not in ('passed', 'expected_premature_reclamation')]
summary = {'status': 'passed' if not bad else 'failed', 'completed': 48,
           'scope': 'separate audit-on/sanity-off diagnostic build; not measurement binary',
           'clean': sum(x['status'] == 'passed' for x in rows),
           'expected_faults': sum(x['status'] == 'expected_premature_reclamation' for x in rows),
           'failures': len(bad), 'runs': rows}
save(out / 'summary.json', summary)
sys.exit(bool(bad))
