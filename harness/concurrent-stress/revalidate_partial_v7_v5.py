"""Reclassify saved evidence with a corrected validator; never rewrite old runs."""
import concurrent.futures
import datetime
import hashlib
import json
from pathlib import Path
from validate_stress_case_v5 import validate

O = Path(__file__).resolve().parent
C = O / 'seed-stress-v7-native'
D = O / 'partial-v7-revalidation-v5'
KNOWN = 'seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326'

def read(path): return json.loads(Path(path).read_text())
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path, data): Path(path).write_text(json.dumps(data, indent=2) + '\n')
def key(row): return tuple(row[n] for n in ('case', 'mode', 'variant', 'mutation', 'iteration', 'seed'))

def main():
    assert read(O / 'validator-v5-order-selfcheck/summary.json')['status'] == 'passed'
    assert read(O / 'integrity-v7-after-partial.json')['status'] == 'passed'
    original = read(C / 'summary.json')
    assert original['status'] == 'failed_partial' and original['completed'] == 25380
    assert original['matched_expected'] == 25379
    ctx = read(C / 'protocol.json')['candidate']
    plan = read(O / 'planned-stress-seeds-v2.json')
    assert sha(O / 'planned-stress-seeds-v2.json') == original['manifest_sha256']
    assert sha(O / 'build-receipt.json') == ctx['native_receipt_sha256']
    assert sha(O / 'fixtures-candidate-v5/receipt.json') == ctx['java_receipt_sha256']
    assert sha(O / 'harness-candidate-v4/validate_stress_case.py') == ctx['validator_sha256']
    rows = [json.loads(line) for line in (C / 'results.jsonl').read_text().splitlines()]
    planned = {key(row): row for row in plan['rows']}
    assert len(rows) == len({key(row) for row in rows}) == 25380
    assert set(key(row) for row in rows) <= set(planned)
    failures = [row for row in rows if row['status'] == 'failed']
    assert len(failures) == 1 and failures[0]['run'] == KNOWN
    D.mkdir()
    save(D / 'protocol.json', {'scope': 'offline_revalidation_only_no_new_ART_runs',
         'original_summary_sha256': sha(C / 'summary.json'),
         'original_results_sha256': sha(C / 'results.jsonl'),
         'native_receipt_sha256': ctx['native_receipt_sha256'],
         'java_receipt_sha256': ctx['java_receipt_sha256'],
         'old_validator_sha256': ctx['validator_sha256'],
         'validator_sha256': sha(O / 'validate_stress_case_v5.py'),
         'known_original_failure': KNOWN,
         'hypothesis_protocol': 'gate-order-investigation-v1.json',
         'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()})

    def check(row):
        p = O / row['run']; run = read(p / 'run.json')
        for n in ('case', 'mode', 'variant', 'mutation', 'seed', 'status'):
            assert run[n] == row[n], (row['run'], n)
        for n in ('native_receipt_sha256', 'java_receipt_sha256', 'driver_sha256', 'validator_sha256'):
            assert run[n] == ctx[n], (row['run'], n)
        collector = ctx['collectors'][row['variant']]
        assert run['collector_profile'] == row['variant'] == collector['profile']
        assert run['collector_path'] == collector['path'] and run['collector_sha256'] == collector['sha256']
        fresh = json.loads(json.dumps(validate(p, row['case'], row['mode'], row['seed'], row['mutation'], run['exit_code'])))
        assert fresh['status'] == planned[key(row)]['expected_status']
        if row['status'] == 'failed':
            assert row['run'] == KNOWN and run['exit_code'] == 0
            assert run['error'] == "AssertionError('gate/native observation ordering')"
            assert not (p / 'evidence.json').exists()
        else:
            assert row['status'] == fresh['status']
            assert fresh == read(p / 'evidence.json')
        stderr = (p / 'stderr.log').read_text()
        resolved = [json.loads(line.removeprefix('LXR_COLLECTOR_LIBRARY ')) for line in stderr.splitlines()
                    if line.startswith('LXR_COLLECTOR_LIBRARY ')]
        assert resolved == [{'path': collector['path']}]
        hashes = {name: sha(p / name) for name in ('run.json', 'stdout.jsonl', 'stderr.log')}
        code = {file.name: sha(file) for file in (p / 'code').glob('*.bin')}
        if row['status'] != 'failed': assert code == run.get('code', {})
        return {'run': row['run'], 'seed': row['seed'], 'original_status': row['status'],
                'revalidated_status': fresh['status'], 'evidence': fresh,
                'original_file_hashes': hashes, 'code_hashes_at_revalidation': code,
                'completed_collections': run['completed_collections'],
                'selected_collections': run['selected_collections']}

    count = clean = faults = changed = 0
    with (D / 'records.jsonl').open('x') as out:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            for row in pool.map(check, rows):
                out.write(json.dumps(row) + '\n'); count += 1
                clean += row['revalidated_status'] == 'passed'
                faults += row['revalidated_status'] == 'expected_premature_reclamation'
                changed += row['original_status'] != row['revalidated_status']
                if count % 1000 == 0: out.flush(); print('offline revalidated', count, 'of25380', flush=True)
    assert (count, clean, faults, changed) == (25380, 13748, 11632, 1)
    summary = {'status': 'passed', 'offline_only': True, 'records': count,
         'validated_clean': clean, 'detected_omissions': faults,
         'original_validator_failures': 1, 'reclassified_instrumentation_failures': changed,
         'original_campaign_status': original['status'], 'known_failure': KNOWN,
         'native_receipt_sha256': ctx['native_receipt_sha256'],
         'java_receipt_sha256': ctx['java_receipt_sha256'],
         'validator_sha256': sha(O / 'validate_stress_case_v5.py'),
         'records_sha256': sha(D / 'records.jsonl'),
         'original_results_sha256': sha(C / 'results.jsonl')}
    save(D / 'summary.json', summary)
    done = {key(row) for row in rows}
    remaining = [row for row in plan['rows'] if key(row) not in done]
    assert len(remaining) == 22620
    save(O / 'remainder-plan-v7-validator-v5.json', {'scope': 'original unused seeds only',
         'rows': remaining, 'groups': 48, 'remaining': len(remaining), 'completed_prefix': count,
         'original_manifest_sha256': sha(O / 'planned-stress-seeds-v2.json'),
         'revalidation_summary_sha256': sha(D / 'summary.json'),
         'native_receipt_sha256': ctx['native_receipt_sha256'],
         'java_receipt_sha256': ctx['java_receipt_sha256'],
         'validator_sha256': summary['validator_sha256']})
    print('verified25380 saved runs; declared22620 unused seeds', flush=True)

if __name__ == '__main__':
    try: main()
    except BaseException as error:
        with (O / 'failures.jsonl').open('a') as f:
            f.write(json.dumps({'id': 'PARTIAL-V7-REVALIDATION-V5', 'status': 'open',
                 'category': 'evidence_revalidation', 'summary': repr(error),
                 'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
        raise
