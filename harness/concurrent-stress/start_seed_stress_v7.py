"""Check actual prerequisite outcomes, then launch the frozen correctness campaign."""
import datetime
import json
import time
from pathlib import Path
import runner as r

O = Path(__file__).resolve().parent
def read(name):
    return json.loads((O / name).read_text())

deadline = time.monotonic() + 1200
while True:
    matrix = read('legacy-v7-matrix.json')
    assert all(x.get('exit_code') == 0 for x in matrix['jobs']), 'legacy failure'
    if matrix['status'] == 'passed':
        break
    assert time.monotonic() < deadline, 'legacy prerequisite did not complete'
    time.sleep(5)
assert len(matrix['jobs']) == 28
positive = []
for variant in ('debug', 'release'):
    names = [f'legacy-v7-{variant}-{case}' for case in
             ('allocation_pressure', 'small_allocation_pressure', 'acyclic',
              'cycle', 'weak_reference', 'jni_weak')]
    names += [f'legacy-v7-{variant}-{kind}-{mode}'
              for kind, modes in [('full', ('stock', 'conservative', 'optimized', 'inline')),
                                  ('rc', ('conservative', 'optimized', 'inline'))]
              for mode in modes]
    for name in names:
        result = read(name + '/run.json')
        assert result['status'] in ('passed', 'passed_restricted_compiled_fixture')
        assert result['exit_code'] == 0
        positive.append(name)
regression = read('legacy-v7-regression/summary.json')
assert regression['status'] == 'passed_all_regressions' and regression['process_count'] == 12
assert all(x['status'] == 'passed' for x in regression['results'])
rejects = read('legacy-v7-negative/results.json')
assert len(rejects) == 7 and all(x['passed'] and x['exit_code'] != 0 for x in rejects)
diagnostics = read('diagnostics-v7-summary.json')
assert diagnostics['status'] == 'passed' and len(diagnostics['runs']) == 10
for label in ('seed-pilot-v7-native', 'seed-pilot-v7-jobs8-native'):
    pilot = read(label + '/summary.json')
    assert pilot['status'] == 'passed' and pilot['completed'] == pilot['matched_expected'] == 48
for name, digest in read('harness-candidate-v4/manifest.json').items():
    assert r.sha(O / name) == digest, 'frozen harness changed: ' + name
r.save(O / 'legacy-v7-verified.json', {
    'status': 'passed', 'scope': 'correctness_only', 'native_receipt_sha256': r.sha(O / 'build-receipt.json'),
    'positive_count': len(positive) + regression['process_count'],
    'positive_runs': positive, 'regression': 'legacy-v7-regression/summary.json',
    'expected_rejections': 7, 'diagnostics': 10,
    'profile_note': 'Legacy suite uses ART debug/release with the release Rust collector; seeded campaign uses matched ART/Rust profiles.'})
state = read('active-state.json')
state.update(updated_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
             pending_run='seed-stress-v7: 48,000 executions, eight processes, stop first unexpected failure',
             campaign='seed-stress-v7-native', legacy='legacy-v7-verified.json')
r.save(O / 'active-state.json', state)
r.run('seed-stress-v7', ['python3', '/record/run_seed_campaign.py',
      'seed-stress-v7-native', '--profiles', 'collector-profiles-stress-v7',
      '--iterations', '1000', '--jobs', '8'], images='boot-images-v4', seconds=57600)
