"""Independently replay frozen validators against every completed seed record."""
import concurrent.futures
import datetime
import hashlib
import json
from pathlib import Path
from validate_stress_case import validate

O = Path(__file__).resolve().parent
D = O / 'campaign-final-audit-v1'
C = O / 'seed-stress-v7-native'

def read(path):
    return json.loads(Path(path).read_text())

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2) + '\n')

def key(row):
    return tuple(row[n] for n in ('case', 'mode', 'variant', 'mutation', 'iteration', 'seed'))

def main():
    summary = read(C / 'summary.json')
    assert summary['status'] == 'passed' and summary['completed'] == summary['matched_expected'] == 48000
    D.mkdir()
    protocol = read(C / 'protocol.json')
    ctx = protocol['candidate']
    plan = read(O / 'planned-stress-seeds-v2.json')
    assert sha(O / 'planned-stress-seeds-v2.json') == summary['manifest_sha256'] == protocol['manifest_sha256']
    assert sha(O / 'validate_stress_case.py') == ctx['validator_sha256']
    assert sha(O / 'run_stress_case.py') == ctx['driver_sha256']
    rows = [json.loads(line) for line in (C / 'results.jsonl').read_text().splitlines()]
    expected = {key(row): row for row in plan['rows']}
    assert len(rows) == len(expected) == 48000
    assert len({key(row) for row in rows}) == 48000
    assert {key(row) for row in rows} == set(expected)
    ledger = [json.loads(line) for line in (O / 'failures.jsonl').read_text().splitlines() if line.strip()]
    recorded_faults = [row for row in ledger
                       if row.get('id', '').startswith('EXPECTED-FAULT-seed-stress-v7-native/')]
    planned_faults = {row['run']: row for row in rows if row['mutation'] != 'none'}
    assert len(recorded_faults) == len(planned_faults) == 22000
    assert {row['run'] for row in recorded_faults} == set(planned_faults)
    for fault in recorded_faults:
        planned = planned_faults[fault['run']]
        assert fault['status'] == 'detected_expected_fault'
        assert all(fault[n] == planned[n] for n in ('seed', 'case', 'mode', 'variant', 'mutation'))
    save(D / 'protocol.json', {'scope': 'offline_revalidation_only_no_new_ART_runs',
         'native_receipt_sha256': ctx['native_receipt_sha256'],
         'validator_sha256': ctx['validator_sha256'], 'expected': 48000,
         'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()})

    def check(row):
        planned = expected[key(row)]
        name = f"seed-stress-v7-native/{row['iteration']:04d}-{row['case']}-{row['mode']}-{row['variant']}-{row['mutation']}-s{row['seed']}"
        assert row['run'] == name and row['status'] == planned['expected_status']
        p = O / name
        run = read(p / 'run.json')
        for n in ('case', 'mode', 'variant', 'mutation', 'seed', 'status'):
            assert run[n] == row[n], (name, n)
        for n in ('native_receipt_sha256', 'java_receipt_sha256', 'driver_sha256', 'validator_sha256'):
            assert run[n] == ctx[n], (name, n)
        collector = ctx['collectors'][row['variant']]
        assert run['collector_profile'] == row['variant'] == collector['profile']
        assert run['collector_path'] == collector['path'] and run['collector_sha256'] == collector['sha256']
        assert run['sanity_required'] is True and run['ended_ns'] > run['started_ns']
        fresh = validate(p, row['case'], row['mode'], row['seed'], row['mutation'], run['exit_code'])
        fresh = json.loads(json.dumps(fresh))
        assert fresh == read(p / 'evidence.json'), 'revalidation differs: ' + name
        stderr = (p / 'stderr.log').read_text()
        resolved = [json.loads(line.removeprefix('LXR_COLLECTOR_LIBRARY '))
                    for line in stderr.splitlines() if line.startswith('LXR_COLLECTOR_LIBRARY ')]
        assert resolved == [{'path': collector['path']}], name
        files = {str((p / file).relative_to(O)): sha(p / file)
                 for file in ('run.json', 'stdout.jsonl', 'stderr.log', 'evidence.json')}
        for file, digest in run.get('code', {}).items():
            assert sha(p / 'code' / file) == digest
            files[str((p / 'code' / file).relative_to(O))] = digest
        return {'run': name, 'status': fresh['status'], 'seed': row['seed'],
                'completed_collections': run['completed_collections'],
                'selected_collections': run['selected_collections'],
                'sanity_cycles': len(fresh.get('sanity', [])), 'files': files}

    count = clean = faults = cycles = 0
    with (D / 'records.jsonl').open('x') as output:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            for row in pool.map(check, rows):
                output.write(json.dumps(row) + '\n')
                count += 1
                clean += row['status'] == 'passed'
                faults += row['status'] == 'expected_premature_reclamation'
                cycles += row['sanity_cycles']
                if count % 1000 == 0:
                    output.flush()
                    print('revalidated', count, 'of48000', flush=True)
    assert (count, clean, faults) == (48000, 26000, 22000)
    save(D / 'summary.json', {'status': 'passed', 'offline_only': True,
         'records': count, 'clean': clean, 'detected_omissions': faults,
         'intentional_failures_present_in_ledger': len(recorded_faults),
         'nonempty_sanity_cycles': cycles, 'records_sha256': sha(D / 'records.jsonl'),
         'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()})

if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        with (O / 'failures.jsonl').open('a') as ledger:
            ledger.write(json.dumps({'id': 'FINAL-CAMPAIGN-AUDIT-V1', 'status': 'open',
                 'category': 'evidence_revalidation', 'summary': repr(error),
                 'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
        raise
