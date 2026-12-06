"""Explicit paired native check after the validator-only ordering correction."""
from run_stress_case import O, preflight, run_case, save, sha

prefix = 'gate-order-v5-pair-native'
D = O / prefix
D.mkdir()
ctx = preflight('fixtures-candidate-v5', 'collector-profiles-stress-v7')
assert ctx['validator_sha256'] == sha(O / 'validate_stress_case_v5.py')
save(D / 'protocol.json', {'scope': 'correctness_only_explicit_pair_not_bulk_count',
    'candidate': ctx, 'seed': 7331744187912558326,
    'hypothesis': 'Same frozen native/Java candidate retains JNI-exposed target with normal marking and detects premature retirement when only its weak-exposure marking operation is omitted.',
    'falsifier': 'Clean run fails causal gate/liveness/sanity evidence or omitted run lacks exact premature retirement.',
    'interpretation': 'The observed old log ordering is scheduling-dependent; this pair need not reproduce that log interleaving. Old raw evidence and offline corrupted-evidence checks validate the predicate correction.'})
rows = []
for mutation in ('none', 'jni-weak'):
    result = run_case('release', 'weak-jni', 'conservative', 7331744187912558326,
                      mutation, prefix + '/' + mutation, ctx)
    rows.append({k: result.get(k) for k in ('status', 'mutation', 'exit_code', 'error')})
    expected = 'passed' if mutation == 'none' else 'expected_premature_reclamation'
    ok = result['status'] == expected
    save(D / 'summary.json', {'status': 'running' if ok else 'failed_partial',
        'expected': 2, 'completed': len(rows), 'results': rows})
    assert ok, result
assert preflight('fixtures-candidate-v5', 'collector-profiles-stress-v7') == ctx
save(D / 'summary.json', {'status': 'passed', 'expected': 2, 'completed': 2, 'results': rows})
print('explicit clean/omitted pair passed; not added to bulk seed counts', flush=True)
