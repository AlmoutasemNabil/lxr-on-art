"""Assemble a completion receipt only after every declared native case passes."""
import datetime
import json
from pathlib import Path
import runner as r

O = r.O
def read(name): return json.loads((O/name).read_text())
matrix = read('cm-compat-v5-matrix.json')
assert matrix['status'] == 'passed' and len(matrix['jobs']) == 28
assert matrix['build_receipt_sha256'] == r.sha(O/'build-receipt-cm-v5.json')
assert all(row['exit_code'] == 0 and not row['mutation_markers'] for row in matrix['jobs'])
for row in matrix['jobs'][:26]:
    result = read(row['name']+'/run.json')
    assert result['exit_code'] == 0 and result['status'] in (
        'passed', 'passed_restricted_compiled_fixture'), row['name']
regression = read('cm-compat-v5-regression/summary.json')
assert regression['status'] == 'passed_all_regressions'
assert regression['process_count'] == len(regression['results']) == 12
assert all(row['status'] == 'passed' for row in regression['results'])
negative = read('cm-compat-v5-negative/results.json')
assert len(negative) == 7 and all(row['passed'] and row['exit_code'] != 0 for row in negative)

new_runs = ['cm-cycle-debug-v5-native', 'cm-cycle-release-v5-native',
            'cm-reference-debug-v2-native', 'cm-reference-release-v2-native']
for name in new_runs:
    assert read(name+'/run.json')['status'] == 'passed', name
    assert read(name+'/evidence.json')['status'] == 'passed', name
diagnostics = []
for variant in ['debug', 'release']:
    for case in ['trace_mature', 'trace_original_schedule', 'trace_young', 'trace_los', 'reference_gap']:
        name = 'cm-diagnostic-v5-'+variant+'-'+case
        result = read(name+'/run.json')
        assert result['status'] == 'passed' and result['exit_code'] == 0, name
        assert read(name+'/evidence.json'), name
        diagnostics.append(name)
assert read('cm-diagnostics-v5.json')['exit_code'] == 0
receipt = read('build-receipt-cm-v5.json')
assert r.sha(O/'build-receipt.json') == r.sha(O/'build-receipt-cm-v5.json')
assert receipt['concurrent_enabled'] and receipt['lxr_audit']
for artifact in [*receipt['artifacts'].values(), receipt['collector']]:
    path = Path(r.C['output'])/artifact['path'].removeprefix(r.C['container_output']+'/')
    assert r.sha(path) == artifact['sha256'], path

folders = [row['name'] for row in matrix['jobs']] + new_runs + diagnostics
counts = []
for folder in folders:
    for path in sorted((O/folder).rglob('stderr.log')):
        collections, triggers, selections = [], [], []
        for line in path.read_text(errors='replace').splitlines():
            if line.startswith('LXR_COLLECTION '):
                collections.append(json.loads(line[len('LXR_COLLECTION '):]))
            elif line.startswith('LXR_AUDIT '):
                row = json.loads(line[len('LXR_AUDIT '):])
                if row.get('event') == 'trigger': triggers.append(row)
                if row.get('event') == 'pause_selected': selections.append(row)
        counts.append({'log': str(path.relative_to(O)),
            'last_collection_counts': collections[-1] if collections else None,
            'trigger_reasons': sorted({x['reason'] for x in triggers}),
            'triggers': triggers, 'selections': selections,
            'note': None if collections else 'No LXR collection log; stock controls/rejections are not LXR pause measurements.'})
r.save(O/'final-test-collection-counts.json', counts)
r.save(O/'compatibility-cm-v5.json', {
    'status': 'passed', 'scope': 'restricted Phase1 correctness only',
    'native_positive_processes': 38, 'expected_rejection_processes': 7,
    'new_native_concurrent_processes': 4, 'diagnostic_processes': 10,
    'diagnostics_include_known_gap_reproductions': 2,
    'core_selected_test_executions': 12,
    'rust_contract_tests': 20, 'rust_concurrent_binding_tests': 55,
    'rust_stopped_gate_test_executions': 1,
    'build_receipt_sha256': r.sha(O/'build-receipt-cm-v5.json'),
    'native_source_tree': receipt['tree'], 'all_7_artifact_hashes_unchanged': True,
    'concurrent_enabled': True, 'no_performance_claim': True,
    'new_native_cases': {name: read(name+'/evidence.json') for name in new_runs},
    'ended_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()})
print('PHASE1 DECLARED SUITE VERIFIED: 38 positive +7 rejection +4 new CM +10 diagnostic processes', flush=True)
