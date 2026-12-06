"""Offline audit of the 48,000 planned seeds across a corrected prefix and a new remainder.

This never launches ART. It preserves the original failed_partial result and documents
two documented validator false positives; every raw run is independently replayed with v6.
"""
import concurrent.futures
import datetime
import hashlib
import json
from collections import Counter, deque
from pathlib import Path

from validate_stress_case_v6 import validate

O = Path(__file__).resolve().parent
D = O / 'campaign-combined-audit-v3'
OLD = O / 'seed-stress-v7-native'
REVALIDATED = O / 'partial-v7-revalidation-v6'
MIDDLE = O / 'seed-remainder-v7-v5-native'
REMAINDER = O / 'seed-tail-v7-v6-native'
PLAN = O / 'planned-stress-seeds-v2.json'
KNOWN = {
    'seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326': "AssertionError('gate/native observation ordering')",
    'seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093': "AssertionError('missing completed Initial/Final pair or Full fallback')",
}
KEY_FIELDS = ('case', 'mode', 'variant', 'mutation', 'iteration', 'seed')
COUNT_FIELDS = ('RefCount', 'Initial', 'Final', 'Full')
KIND_FIELDS = ('RefCount', 'InitialMark', 'FinalMark', 'Full')


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def rows(path):
    with Path(path).open() as source:
        for line_number, line in enumerate(source, 1):
            if line.strip():
                yield json.loads(line)


def key(row):
    return tuple(row[field] for field in KEY_FIELDS)


def group_key(row):
    return '/'.join(str(row[field]) for field in ('case', 'mode', 'variant', 'mutation'))


def expected_run(prefix, row):
    return (f'{prefix}/{row["iteration"]:04d}-{row["case"]}-{row["mode"]}-'
            f'{row["variant"]}-{row["mutation"]}-s{row["seed"]}')


def collection_logs(path):
    selected = Counter()
    completed = None
    resolved = []
    with path.open() as source:
        for line in source:
            if line.startswith('LXR_AUDIT '):
                event = json.loads(line[len('LXR_AUDIT '):])
                if event.get('event') == 'pause_selected':
                    selected[event['kind']] += 1
            elif line.startswith('LXR_COLLECTION '):
                completed = json.loads(line[len('LXR_COLLECTION '):])
            elif line.startswith('LXR_COLLECTOR_LIBRARY '):
                resolved.append(json.loads(line[len('LXR_COLLECTOR_LIBRARY '):]))
    assert completed is not None, path
    return ({kind: selected[kind] for kind in KIND_FIELDS},
            {kind: completed[kind] for kind in COUNT_FIELDS}, resolved)


def candidate_checks(contexts, summaries, protocols, revalidated_summary):
    reference = contexts[OLD.name]
    for folder, count, matched, status, frozen in (
            (OLD, 25380, 25379, 'failed_partial', 'harness-candidate-v4'),
            (MIDDLE, 8513, 8512, 'failed_partial', 'harness-candidate-v5'),
            (REMAINDER, 14107, 14107, 'passed', 'harness-candidate-v7')):
        context, summary, protocol = contexts[folder.name], summaries[folder.name], protocols[folder.name]
        assert {k:v for k,v in context.items() if k != 'validator_sha256'} == {
                k:v for k,v in reference.items() if k != 'validator_sha256'}
        assert context['profile_label'] == 'collector-profiles-stress-v7'
        assert context['java_label'] == 'fixtures-candidate-v5'
        assert context['validator_sha256'] == sha(O / frozen / 'validate_stress_case.py')
        assert (summary['status'], summary['completed'], summary['matched_expected']) == (status, count, matched)
        assert summary['native_receipt_sha256'] == context['native_receipt_sha256'] == sha(O / 'build-receipt.json')
        assert summary['java_receipt_sha256'] == context['java_receipt_sha256'] == sha(O / 'fixtures-candidate-v5/receipt.json')
        assert context['driver_sha256'] == sha(O / 'run_stress_case.py')
        assert summary.get('manifest_sha256', summary.get('original_manifest_sha256')) == sha(PLAN)
        assert protocol.get('manifest_sha256', protocol.get('original_manifest_sha256')) == sha(PLAN)
    new_context = contexts[REMAINDER.name]
    assert sha(O / 'validate_stress_case_v6.py') == sha(O / 'validate_stress_case.py') == new_context['validator_sha256']
    assert revalidated_summary['status'] == 'passed'
    assert (revalidated_summary['records'], revalidated_summary['original_validator_failures'],
            revalidated_summary['reclassified_instrumentation_failures']) == (33893, 2, 2)
    assert (revalidated_summary['validated_clean'], revalidated_summary['detected_omissions']) == (18360, 15533)
    for field in ('native_receipt_sha256','java_receipt_sha256','validator_sha256'):
        assert revalidated_summary[field] == new_context[field]
    assert sha(O / 'validate_cm_cycle_v6.py') == revalidated_summary['cycle_validator_sha256']
    modules = protocols[REMAINDER.name]['validator_modules_sha256']
    assert set(modules) == {'validate_stress_case.py','validate_stress_case_v6.py','validate_cm_cycle_v6.py','cm_reference_validator.py'}
    assert modules == summaries[REMAINDER.name]['validator_modules_sha256']
    frozen = read(O / 'harness-candidate-v7/manifest.json')
    assert all(sha(O / name) == frozen[name] == digest for name,digest in modules.items())
    guard = read(O / 'v6-validator-integrity-after-replay.json')
    assert guard['status'] == 'passed' and guard['validator_modules_sha256'] == modules

    assert sha(REVALIDATED / 'records.jsonl') == revalidated_summary['records_sha256']
    for folder in (OLD, MIDDLE):
        assert sha(folder / 'results.jsonl') == revalidated_summary['original_results_sha256'][folder.name]
        assert sha(folder / 'summary.json') == read(REVALIDATED / 'protocol.json')['original_summaries_sha256'][folder.name]
    assert protocols[REMAINDER.name]['revalidation_summary_sha256'] == sha(REVALIDATED / 'summary.json')
    assert sha(O / 'tail-plan-v7-validator-v6.json') == protocols[REMAINDER.name]['tail_plan_sha256']
    assert summaries[REMAINDER.name]['tail_plan_sha256'] == protocols[REMAINDER.name]['tail_plan_sha256']


def audit_ledger(input_rows):
    faults = {}
    native = []
    original_run_ledger = []
    for entry in rows(O / 'failures.jsonl'):
        identifier = entry.get('id', '')
        if identifier.startswith(('EXPECTED-FAULT-seed-stress-v7-native/',
                                  'EXPECTED-FAULT-seed-remainder-v7-v5-native/',
                                  'EXPECTED-FAULT-seed-tail-v7-v6-native/')):
            run = entry['run']
            assert run not in faults, ('duplicate fault ledger row', run)
            faults[run] = entry
        if identifier.startswith(('NATIVE-seed-stress-v7-native/',
                                  'NATIVE-seed-remainder-v7-v5-native/',
                                  'NATIVE-seed-tail-v7-v6-native/')):
            native.append(entry)
        if identifier in ('RUN-seed-stress-v7', 'RUN-seed-remainder-v7-v5'):
            original_run_ledger.append(entry)
    planned_faults = {row['run']: row for row in input_rows.values() if row['mutation'] != 'none'}
    assert len(faults) == len(planned_faults) == 22000
    assert set(faults) == set(planned_faults)
    for run, entry in faults.items():
        planned = planned_faults[run]
        assert entry['id'] == 'EXPECTED-FAULT-' + run
        assert entry['status'] == 'detected_expected_fault'
        assert entry['category'] == 'intentional_marking_omission'
        assert all(entry[field] == planned[field] for field in ('seed', 'case', 'mode', 'variant', 'mutation'))
    # The ledger is append-only: the original open row and later resolution
    # intentionally share an id. Count the historical failure once.
    assert all(entry['run'] in KNOWN and entry['id'] == 'NATIVE-' + entry['run'] for entry in native)
    original = [entry for entry in native if entry['status'] == 'open']
    resolved = [entry for entry in native if entry['status'] == 'resolved_validator_false_positive']
    assert len(original) == len(resolved) == 2
    assert {entry['run'] for entry in original} == {entry['run'] for entry in resolved} == set(KNOWN)
    for entry in original:
        assert entry['exit_code'] == 0 and entry['summary'] == KNOWN[entry['run']]
    for identifier in ('RUN-seed-stress-v7', 'RUN-seed-remainder-v7-v5'):
        history = [entry for entry in original_run_ledger if entry['id'] == identifier]
        assert {entry['status'] for entry in history} >= {'open', 'explained_stop_after_validator_failure'}

    return len(faults), len(original)


def main():
    assert not D.exists(), f'refusing to overwrite {D}'
    folders = (OLD, MIDDLE, REMAINDER)
    summaries = {p.name: read(p / 'summary.json') for p in folders}
    protocols = {p.name: read(p / 'protocol.json') for p in folders}
    contexts = {n: protocol['candidate'] for n, protocol in protocols.items()}
    old_context, new_context = contexts[OLD.name], contexts[REMAINDER.name]
    revalidated_summary = read(REVALIDATED / 'summary.json')
    candidate_checks(contexts, summaries, protocols, revalidated_summary)
    plan = read(PLAN)
    expected = {key(row): row for row in plan['rows']}
    assert len(expected) == len(plan['rows']) == 48000 and plan['groups'] == 48
    segment_rows = {p.name: list(rows(p / 'results.jsonl')) for p in folders}
    old_rows = segment_rows[OLD.name] + segment_rows[MIDDLE.name]
    new_rows = segment_rows[REMAINDER.name]
    assert len(old_rows) == 33893 and len(new_rows) == 14107
    input_rows = {}
    for source in folders:
        for row in segment_rows[source.name]:
            prefix = source.name
            identity = key(row)
            assert identity in expected and identity not in input_rows, ('missing or duplicate plan key', identity)
            assert all(row[field] == expected[identity][field]
                       for field in KEY_FIELDS + ('expected_status',))
            assert row['run'] == expected_run(prefix, row), row['run']
            input_rows[identity] = row
    assert len(input_rows) == 48000 and set(input_rows) == set(expected)
    prior = {}
    for record in rows(REVALIDATED / 'records.jsonl'):
        assert record['run'] not in prior
        prior[record['run']] = record
    assert len(prior) == 33893 and set(prior) == {row['run'] for row in old_rows}
    assert set(revalidated_summary['known_failures']) == set(KNOWN)
    assert {row['run'] for row in old_rows if row['status'] == 'failed'} == set(KNOWN)
    assert {r['run'] for r in prior.values() if r['original_status'] != r['revalidated_status']} == set(KNOWN)
    assert protocols[REMAINDER.name]['revalidation_summary_sha256'] == sha(REVALIDATED / 'summary.json')
    old_keys = {key(row) for row in old_rows}
    assert read(O / 'tail-plan-v7-validator-v6.json')['rows'] == [
        row for row in plan['rows'] if key(row) not in old_keys]
    fault_count, native_failure_count = audit_ledger(input_rows)
    D.mkdir()
    save(D / 'protocol.json', {
        'scope': 'offline_replay_only_no_new_ART_runs',
        'original_campaign_status': 'failed_partial',
        'segment_statuses': {n: summaries[n]['status'] for n in summaries},
        'known_original_harness_failures': list(KNOWN),
        'original_summary_sha256': {p.name: sha(p / 'summary.json') for p in (OLD,MIDDLE)},
        'original_results_sha256': {p.name: sha(p / 'results.jsonl') for p in (OLD,MIDDLE)},
        'revalidation_summary_sha256': sha(REVALIDATED / 'summary.json'),
        'revalidation_records_sha256': sha(REVALIDATED / 'records.jsonl'),
        'remainder_summary_sha256': sha(REMAINDER / 'summary.json'),
        'remainder_results_sha256': sha(REMAINDER / 'results.jsonl'),
        'manifest_sha256': sha(PLAN),
        'native_receipt_sha256': old_context['native_receipt_sha256'],
        'java_receipt_sha256': old_context['java_receipt_sha256'],
        'historical_validator_sha256': {n: contexts[n]['validator_sha256'] for n in (OLD.name,MIDDLE.name)},
        'validator_sha256': new_context['validator_sha256'],
        'driver_sha256': old_context['driver_sha256'],
        'collector_profiles': old_context['collectors'],
        'validator_modules_sha256': protocols[REMAINDER.name]['validator_modules_sha256'],
        'expected': 48000,
        'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })

    def check(row):
        identity = key(row)
        planned = expected[identity]
        prefix = row['run'].split('/', 1)[0]
        source = 'original_revalidated' if prefix in (OLD.name,MIDDLE.name) else 'tail'
        context = contexts[prefix]
        path = O / row['run']
        run = read(path / 'run.json')
        assert all(run[field] == row[field] for field in ('case', 'mode', 'variant', 'mutation', 'seed', 'status'))
        assert run['status'] == ('failed' if row['run'] in KNOWN else planned['expected_status'])
        for field in ('native_receipt_sha256', 'java_receipt_sha256',
                      'driver_sha256', 'validator_sha256'):
            assert run[field] == context[field], (row['run'], field)
        collector = context['collectors'][row['variant']]
        assert run['collector_profile'] == row['variant'] == collector['profile']
        assert run['collector_path'] == collector['path']
        assert run['collector_sha256'] == collector['sha256']
        assert run['sanity_required'] is True and run['ended_ns'] > run['started_ns']
        if row['run'] in KNOWN:
            assert run['exit_code'] == 0 and run['error'] == KNOWN[row['run']]
            assert not (path / 'evidence.json').exists()
        else:
            assert run.get('error') is None
        fresh = json.loads(json.dumps(validate(path, row['case'], row['mode'], row['seed'],
                                               row['mutation'], run['exit_code'])))
        assert fresh['status'] == planned['expected_status'], row['run']
        selected, completed, resolved = collection_logs(path / 'stderr.log')
        assert selected == run['selected_collections']
        assert completed == run['completed_collections']
        assert resolved == [{'path': collector['path']}]
        file_hashes = {name: sha(path / name) for name in ('run.json', 'stdout.jsonl', 'stderr.log')}
        code_hashes = {file.name: sha(file) for file in (path / 'code').glob('*.bin')}
        if source == 'original_revalidated':
            saved = prior[row['run']]
            assert saved['seed'] == row['seed'] and saved['original_status'] == row['status']
            assert saved['revalidated_status'] == fresh['status'] and saved['evidence'] == fresh
            assert saved['original_file_hashes'] == file_hashes
            assert saved['code_hashes_at_revalidation'] == code_hashes
            assert saved['completed_collections'] == completed
            assert saved['selected_collections'] == selected
        if row['run'] not in KNOWN:
            assert fresh == read(path / 'evidence.json')
            file_hashes['evidence.json'] = sha(path / 'evidence.json')
            assert code_hashes == run.get('code', {})
        assert len(code_hashes) == (0 if row['mode'] == 'interpreted' or row['case'] in ('cycle', 'references') else 2)
        sanity = fresh.get('sanity', [])
        if row['mutation'] == 'none':
            assert sanity and all(item['counts']['visited_objects'] > 0 and
                                  item['counts']['root_slots'] + item['counts']['root_nodes'] > 0
                                  for item in sanity), row['run']
        else:
            assert fresh['status'] == 'expected_premature_reclamation'
        return {
            'run': row['run'], 'source': source,
            'case': row['case'], 'mode': row['mode'], 'variant': row['variant'],
            'mutation': row['mutation'], 'iteration': row['iteration'], 'seed': row['seed'],
            'original_status': row['status'], 'validated_status': fresh['status'],
            'original_harness_failure': row['run'] in KNOWN,
            'collector_profile': run['collector_profile'],
            'collector_path': run['collector_path'], 'collector_sha256': run['collector_sha256'],
            'selected_collections': selected, 'completed_collections': completed,
            'nonempty_sanity_cycles': len(sanity),
            'raw_hashes': file_hashes, 'code_hashes': code_hashes,
            'files': {**{str((path / name).relative_to(O)): digest for name, digest in file_hashes.items()},
                      **{str((path / 'code' / name).relative_to(O)): digest for name, digest in code_hashes.items()}},
        }

    groups = {}
    for planned in expected.values():
        name = group_key(planned)
        group = groups.setdefault(name, {'planned': 0, 'completed': 0,
            'validated_outcomes': 0, 'clean_passes': 0, 'detected_omissions': 0,
            'original_harness_failures': 0, 'collector_failures': 0})
        group.setdefault('expected_status', planned['expected_status'])
        assert group['expected_status'] == planned['expected_status']
        group['planned'] += 1
    assert len(groups) == 48 and all(group['planned'] == 1000 for group in groups.values())
    counts = Counter()
    with (D / 'records.jsonl').open('x') as output:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            planned_rows = iter(plan['rows'])
            pending = deque()
            for _ in range(8):
                row = next(planned_rows, None)
                if row is not None:
                    pending.append(pool.submit(check, input_rows[key(row)]))
            while pending:
                record = pending.popleft().result()
                output.write(json.dumps(record, sort_keys=True) + '\n')
                counts['records'] += 1
                group = groups[group_key(record)]
                group['completed'] += 1
                group['validated_outcomes'] += 1
                if record['validated_status'] == 'passed':
                    counts['clean_passes'] += 1
                    group['clean_passes'] += 1
                else:
                    counts['detected_omissions'] += 1
                    group['detected_omissions'] += 1
                if record['original_harness_failure']:
                    counts['original_harness_failures'] += 1
                    group['original_harness_failures'] += 1
                counts['nonempty_sanity_cycles'] += record['nonempty_sanity_cycles']
                if counts['records'] % 1000 == 0:
                    output.flush()
                    print('combined offline replay', counts['records'], 'of 48000', flush=True)
                row = next(planned_rows, None)
                if row is not None:
                    pending.append(pool.submit(check, input_rows[key(row)]))
    assert counts['records'] == 48000
    assert (counts['clean_passes'], counts['detected_omissions'],
            counts['original_harness_failures']) == (26000, 22000, 2)
    assert all(group['planned'] == group['completed'] == group['validated_outcomes'] == 1000 and
               group['clean_passes'] + group['detected_omissions'] == 1000 and
               group['collector_failures'] == 0 for group in groups.values())
    affected = {'weak-jni/conservative/release/none', 'cycle/interpreted/release/none'}
    assert all(group['original_harness_failures'] == (1 if name in affected else 0)
               for name, group in groups.items())
    assert fault_count == 22000 and native_failure_count == 2
    for folder in (OLD,MIDDLE):
        assert sha(folder / 'results.jsonl') == read(D / 'protocol.json')['original_results_sha256'][folder.name]
    assert sha(REVALIDATED / 'records.jsonl') == read(D / 'protocol.json')['revalidation_records_sha256']
    assert sha(REMAINDER / 'results.jsonl') == read(D / 'protocol.json')['remainder_results_sha256']
    validator_modules = read(D / 'protocol.json')['validator_modules_sha256']
    assert {name: sha(O / name) for name in validator_modules} == validator_modules
    summary = {
        'status': 'passed_with_documented_validator_correction',
        'scope': 'offline_replay_only_no_new_ART_runs',
        'original_campaign_status': 'failed_partial',
        'segment_statuses': {n: summaries[n]['status'] for n in summaries},
        'known_original_harness_failures': list(KNOWN),
        'expected': 48000, 'records': counts['records'], 'completed': counts['records'],
        'validated_outcomes': counts['records'], 'clean': 26000,
        'clean_passes': counts['clean_passes'],
        'detected_omissions': counts['detected_omissions'],
        'original_harness_failures': counts['original_harness_failures'],
        'collector_correctness_failures': 0,
        'intentional_failures_present_in_ledger': fault_count,
        'nonempty_sanity_cycles': counts['nonempty_sanity_cycles'],
        'manifest_sha256': sha(PLAN),
        'native_receipt_sha256': old_context['native_receipt_sha256'],
        'java_receipt_sha256': old_context['java_receipt_sha256'],
        'driver_sha256': old_context['driver_sha256'],
        'historical_validator_sha256': {n: contexts[n]['validator_sha256'] for n in (OLD.name,MIDDLE.name)},
        'validator_sha256': new_context['validator_sha256'],
        'collector_profiles': old_context['collectors'],
        'groups': groups,
        'records_sha256': sha(D / 'records.jsonl'),
        'validator_modules_sha256': validator_modules,
        'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    save(D / 'summary.json', summary)
    print('combined audit passed with documented validator correction: 48000/48000', flush=True)


if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        with (O / 'failures.jsonl').open('a') as ledger:
            ledger.write(json.dumps({
                'id': 'CAMPAIGN-COMBINED-AUDIT-V3', 'status': 'open',
                'category': 'evidence_revalidation', 'summary': repr(error),
                'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }) + '\n')
        raise
