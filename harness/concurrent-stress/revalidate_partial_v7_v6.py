"""Replay both stopped native segments; preserve two original validator failures."""
import concurrent.futures
import datetime
import hashlib
import json
from collections import deque
from pathlib import Path

O = Path(__file__).resolve().parent
D = O / 'partial-v7-revalidation-v6'
SEGMENTS = ('seed-stress-v7-native', 'seed-remainder-v7-v5-native')
KNOWN = {
    'seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326':
        "AssertionError('gate/native observation ordering')",
    'seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093':
        "AssertionError('missing completed Initial/Final pair or Full fallback')",
}
FIELDS = ('case', 'mode', 'variant', 'mutation', 'iteration', 'seed')

def read(p): return json.loads(p.read_text())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p, value): p.write_text(json.dumps(value, indent=2) + '\n')
def key(r): return tuple(r[n] for n in FIELDS)
def rows(p): return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]

def main():
    from validate_stress_case_v6 import validate
    assert not D.exists()
    assert read(O / 'validator-v6-cycle-selfcheck-v3/summary.json')['status'] == 'passed'
    assert read(O / 'integrity-v7-after-second-partial.json')['status'] == 'passed'
    manifest_path = O / 'planned-stress-seeds-v2.json'
    plan = read(manifest_path)
    expected = {key(r): r for r in plan['rows']}
    assert len(expected) == len(plan['rows']) == 48000
    prior = read(O / 'partial-v7-revalidation-v5/summary.json')
    assert prior['status'] == 'passed' and prior['records'] == 25380
    assert sha(O / 'partial-v7-revalidation-v5/records.jsonl') == prior['records_sha256']
    prior_records = {r['run']: r for r in rows(O / 'partial-v7-revalidation-v5/records.jsonl')}
    contexts, inputs, input_hashes, original_summaries = {}, [], {}, {}
    for segment, count, matched, frozen in zip(SEGMENTS, (25380, 8513), (25379, 8512),
                                              ('harness-candidate-v4', 'harness-candidate-v5')):
        source = O / segment
        summary = read(source / 'summary.json')
        assert (summary['status'], summary['completed'], summary['matched_expected']) == ('failed_partial', count, matched)
        context = read(source / 'protocol.json')['candidate']
        assert context['native_receipt_sha256'] == sha(O / 'build-receipt.json')
        assert context['java_receipt_sha256'] == sha(O / 'fixtures-candidate-v5/receipt.json')
        assert context['driver_sha256'] == sha(O / 'run_stress_case.py')
        assert context['validator_sha256'] == sha(O / frozen / 'validate_stress_case.py')
        assert summary.get('manifest_sha256', summary.get('original_manifest_sha256')) == sha(manifest_path)
        contexts[segment] = context
        segment_rows = rows(source / 'results.jsonl')
        assert len(segment_rows) == count
        inputs.extend(segment_rows)
        input_hashes[segment] = sha(source / 'results.jsonl')
        original_summaries[segment] = sha(source / 'summary.json')
    a, b = (contexts[n] for n in SEGMENTS)
    assert {k:v for k,v in a.items() if k != 'validator_sha256'} == {k:v for k,v in b.items() if k != 'validator_sha256'}
    assert input_hashes[SEGMENTS[0]] == prior['original_results_sha256']
    assert len(inputs) == len({key(r) for r in inputs}) == 33893
    assert set(key(r) for r in inputs) <= set(expected)
    assert {r['run'] for r in inputs if r['status'] == 'failed'} == set(KNOWN)
    D.mkdir()
    save(D / 'protocol.json', {'scope': 'offline_revalidation_only_no_new_ART_runs',
        'original_results_sha256': input_hashes, 'original_summaries_sha256': original_summaries,
        'known_original_failures': KNOWN, 'validator_sha256': sha(O / 'validate_stress_case_v6.py'),
        'cycle_validator_sha256': sha(O / 'validate_cm_cycle_v6.py'),
        'hypothesis_protocol': 'cycle-endpoint-investigation-v1.json',
        'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()})
    def check(row):
        name = row['run']; p = O / name
        ctx = contexts[name.split('/', 1)[0]]
        run = read(p / 'run.json')
        assert all(run[n] == row[n] for n in ('case','mode','variant','mutation','seed','status'))
        assert all(run[n] == ctx[n] for n in ('native_receipt_sha256','java_receipt_sha256','driver_sha256','validator_sha256'))
        collector = ctx['collectors'][row['variant']]
        assert run['collector_profile'] == row['variant'] == collector['profile']
        assert run['collector_path'] == collector['path'] and run['collector_sha256'] == collector['sha256']
        assert run['sanity_required'] is True
        fresh = json.loads(json.dumps(validate(p,row['case'],row['mode'],row['seed'],row['mutation'],run['exit_code'])))
        assert fresh['status'] == expected[key(row)]['expected_status']
        if name in KNOWN:
            assert run['exit_code'] == 0 and run['error'] == KNOWN[name]
            assert not (p / 'evidence.json').exists()
        else:
            assert run.get('error') is None and run['status'] == fresh['status']
            assert fresh == read(p / 'evidence.json'), ('old successful evidence differs', name)
        hashes = {n:sha(p/n) for n in ('run.json','stdout.jsonl','stderr.log')}
        code = {f.name:sha(f) for f in (p / 'code').glob('*.bin')}
        if name not in KNOWN: assert code == run.get('code', {})
        if name in prior_records:
            old = prior_records[name]
            assert hashes == old['original_file_hashes'] and code == old['code_hashes_at_revalidation']
            assert fresh == old['evidence'], ('prior v5 revalidated evidence differs', name)
        resolved = [json.loads(l.removeprefix('LXR_COLLECTOR_LIBRARY '))
            for l in (p / 'stderr.log').read_text().splitlines() if l.startswith('LXR_COLLECTOR_LIBRARY ')]
        assert resolved == [{'path': collector['path']}]
        return {'run':name, 'seed':row['seed'],'original_status':row['status'],
            'revalidated_status':fresh['status'],'evidence':fresh,'original_file_hashes':hashes,
            'code_hashes_at_revalidation':code,'completed_collections':run['completed_collections'],
            'selected_collections':run['selected_collections']}
    count = clean = faults = changed = 0
    with (D / 'records.jsonl').open('x') as output, concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        todo = iter(inputs); pending = deque()
        for _ in range(8): pending.append(pool.submit(check, next(todo)))
        while pending:
            r = pending.popleft().result(); output.write(json.dumps(r) + '\n')
            count += 1; clean += r['revalidated_status'] == 'passed'
            faults += r['revalidated_status'] == 'expected_premature_reclamation'
            changed += r['original_status'] != r['revalidated_status']
            if count % 1000 == 0: output.flush(); print('v6 replay',count,'of33893',flush=True)
            row = next(todo, None)
            if row is not None: pending.append(pool.submit(check,row))
    assert (count,clean,faults,changed) == (33893,18360,15533,2)
    assert all(sha(O/n/'results.jsonl') == h for n,h in input_hashes.items())
    summary = {'status':'passed','offline_only':True,'records':count,'validated_clean':clean,
        'detected_omissions':faults,'original_validator_failures':2,'reclassified_instrumentation_failures':changed,
        'known_failures':list(KNOWN),'original_results_sha256':input_hashes,
        'native_receipt_sha256':a['native_receipt_sha256'],'java_receipt_sha256':a['java_receipt_sha256'],
        'validator_sha256':sha(O/'validate_stress_case_v6.py'),'cycle_validator_sha256':sha(O/'validate_cm_cycle_v6.py'),
        'records_sha256':sha(D/'records.jsonl')}
    save(D/'summary.json',summary)
    done = {key(r) for r in inputs}; remaining = [r for r in plan['rows'] if key(r) not in done]
    assert len(remaining) == 14107
    save(O/'tail-plan-v7-validator-v6.json', {'scope':'exact original unused seeds after two documented validator corrections',
        'rows':remaining,'groups':48,'remaining':14107,'completed_prefix':33893,
        'original_manifest_sha256':sha(manifest_path),'revalidation_summary_sha256':sha(D/'summary.json'),
        'native_receipt_sha256':a['native_receipt_sha256'],'java_receipt_sha256':a['java_receipt_sha256'],
        'validator_sha256':summary['validator_sha256']})
    print('v6 replay passed33893; exact unused tail14107 declared',flush=True)

if __name__ == '__main__':
    try: main()
    except BaseException as error:
        with (O/'failures.jsonl').open('a') as f:
            f.write(json.dumps({'id':'PARTIAL-V7-REVALIDATION-V6','status':'open','category':'evidence_revalidation',
                'summary':repr(error),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
        raise
