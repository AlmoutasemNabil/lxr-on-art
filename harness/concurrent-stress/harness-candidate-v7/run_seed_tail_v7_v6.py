"""Run the unused original seed tail after validator-v6 prefix revalidation.

This is a tail checkpoint. Passing it is not a combined 48,000-row campaign
claim; all three result segments must be audited together.
"""
import argparse
import concurrent.futures
import datetime
import json
import time
from pathlib import Path

from run_stress_case import O, preflight, run_case, save, sha

DEFAULT_PLAN = 'tail-plan-v7-validator-v6.json'
ORIGINAL_MANIFEST = 'planned-stress-seeds-v2.json'
PREFIX_CAMPAIGNS = (
    ('seed-stress-v7-native', 25380, 25379, 48000),
    ('seed-remainder-v7-v5-native', 8513, 8512, 22620),
)
REVALIDATION_SUMMARY = 'partial-v7-revalidation-v6/summary.json'
COMBINED_PREFIX_COUNT = 33893
TAIL_COUNT = 14107
TOTAL_ROWS = 48000
GROUP_COUNT = 48


def row_key(row):
    return (row['case'], row['mode'], row['variant'], row['mutation'],
            row['iteration'], row['seed'])


def group_key(row):
    return row['case'] + '/' + row['mode'] + '/' + row['variant'] + '/' + row['mutation']


p = argparse.ArgumentParser()
p.add_argument('prefix')
p.add_argument('--profiles', required=True)
p.add_argument('--jobs', type=int, default=8)
p.add_argument('--plan', default=DEFAULT_PLAN)
p.add_argument('--java', default='fixtures-candidate-v5')
a = p.parse_args()
assert 1 <= a.jobs <= 8

D = O / a.prefix
assert not D.exists(), f'refusing to overwrite {D}'
plan_path = Path(a.plan)
if not plan_path.is_absolute():
    plan_path = O / plan_path
plan = json.loads(plan_path.read_text())
plan_sha256 = sha(plan_path)
assert plan['groups'] == GROUP_COUNT
assert plan['remaining'] == TAIL_COUNT
assert plan['completed_prefix'] == COMBINED_PREFIX_COUNT

manifest = O / ORIGINAL_MANIFEST
assert sha(manifest) == plan['original_manifest_sha256']
original = json.loads(manifest.read_text())
assert original['groups'] == GROUP_COUNT and len(original['rows']) == TOTAL_ROWS
original_rows = {row_key(r): r for r in original['rows']}
assert len(original_rows) == TOTAL_ROWS

revalidation_path = O / REVALIDATION_SUMMARY
assert sha(revalidation_path) == plan['revalidation_summary_sha256']
revalidation = json.loads(revalidation_path.read_text())
assert revalidation.get('status') == 'passed'
assert revalidation['records'] == COMBINED_PREFIX_COUNT
assert revalidation['original_validator_failures'] == 2
assert revalidation['reclassified_instrumentation_failures'] == 2
assert set(revalidation['known_failures']) == {
    'seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326',
    'seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093'}
assert sha(O / 'partial-v7-revalidation-v6/records.jsonl') == revalidation['records_sha256']
for field in ('native_receipt_sha256', 'java_receipt_sha256', 'validator_sha256'):
    assert revalidation[field] == plan[field]

assert plan['remaining'] == TAIL_COUNT
assert plan['completed_prefix'] == COMBINED_PREFIX_COUNT
prior_rows = []
expected_results_hashes = revalidation['original_results_sha256']
assert set(expected_results_hashes) == {name for name, _, _, _ in PREFIX_CAMPAIGNS}
for campaign, expected_count, expected_matched, expected_total in PREFIX_CAMPAIGNS:
    summary_path = O / campaign / 'summary.json'
    result_path = O / campaign / 'results.jsonl'
    prefix_summary = json.loads(summary_path.read_text())
    assert prefix_summary.get('status') == 'failed_partial'
    assert prefix_summary.get('expected') == expected_total
    assert prefix_summary.get('completed') == expected_count
    assert prefix_summary.get('matched_expected') == expected_matched
    assert sha(result_path) == expected_results_hashes[campaign]
    campaign_rows = []
    with result_path.open() as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            prior = json.loads(line)
            key = row_key(prior)
            assert key in original_rows, ('prior result absent from original manifest', campaign, line_number, key)
            campaign_rows.append(key)
    assert len(campaign_rows) == expected_count, (campaign, len(campaign_rows))
    assert len(set(campaign_rows)) == expected_count, ('duplicate result in prefix', campaign)
    prior_rows.extend(campaign_rows)
assert len(prior_rows) == COMBINED_PREFIX_COUNT
assert len(set(prior_rows)) == COMBINED_PREFIX_COUNT, 'overlapping prefix result keys'
failed_prefix_rows = []
for campaign, _, _, _ in PREFIX_CAMPAIGNS:
    with (O / campaign / 'results.jsonl').open() as source:
        for line in source:
            if line.strip():
                result = json.loads(line)
                if result.get('status') == 'failed':
                    failed_prefix_rows.append(result)
assert len(failed_prefix_rows) == 2, 'expected the two known validator-classified prefix failures'
assert {r.get('run') for r in failed_prefix_rows} == {
    'seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326',
    'seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093',
}, 'prefix failures differ from the two records for validator-v6 revalidation'

planned_rows = plan['rows']
assert len(planned_rows) == TAIL_COUNT
planned_keys = [row_key(r) for r in planned_rows]
assert len(set(planned_keys)) == len(planned_keys), 'duplicate tail plan row'
assert all(key in original_rows for key in planned_keys), 'tail row absent from manifest'
assert all(row == original_rows[row_key(row)] for row in planned_rows), 'tail row changed'
assert set(planned_keys) == set(original_rows) - set(prior_rows), 'plan is not exact two-prefix complement'
rows = [original_rows[key] for key in planned_keys]
rows.sort(key=lambda r: (r['iteration'], r['case'], r['mode'], r['variant'], r['mutation']))

validator_module_names = ('validate_stress_case.py', 'validate_stress_case_v6.py', 'validate_cm_cycle_v6.py', 'cm_reference_validator.py')
validator_modules = {name: sha(O / name) for name in validator_module_names}
assert validator_modules['validate_stress_case.py'] == validator_modules['validate_stress_case_v6.py'] == revalidation['validator_sha256']
assert validator_modules['validate_cm_cycle_v6.py'] == revalidation['cycle_validator_sha256']
context = preflight(a.java, a.profiles)
assert context['native_receipt_sha256'] == plan['native_receipt_sha256']
assert context['java_receipt_sha256'] == plan['java_receipt_sha256']
assert context['validator_sha256'] == plan['validator_sha256']
assert a.java == 'fixtures-candidate-v5'
assert a.profiles == 'collector-profiles-stress-v7'

revalidation_ref = str(revalidation_path.relative_to(O))
D.mkdir()
save(D / 'protocol.json', {
    'scope': 'correctness_only_seed_campaign_tail',
    'jobs': a.jobs,
    'expected': len(rows),
    'groups': GROUP_COUNT,
    'planned_tail_rows_per_group': 'actual exact-complement plan count',
    'completed_prefix_rows': COMBINED_PREFIX_COUNT,
    'original_manifest': str(manifest.relative_to(O)),
    'original_manifest_sha256': plan['original_manifest_sha256'],
    'prefix_campaigns': [{'campaign': c, 'completed': n, 'matched_expected': m,
        'results': f'{c}/results.jsonl'} for c, n, m, _ in PREFIX_CAMPAIGNS],
    'revalidation_summary': revalidation_ref,
    'revalidation_summary_sha256': plan['revalidation_summary_sha256'],
    'plan': str(plan_path.relative_to(O)),
    'tail_plan_sha256': plan_sha256,
    'native_receipt_sha256': plan['native_receipt_sha256'],
    'java_receipt_sha256': plan['java_receipt_sha256'],
    'validator_sha256': plan['validator_sha256'],
    'candidate': context,
    'validator_modules_sha256': validator_modules,
    'stop_on_first_unexpected_failure': True,
    'no_automatic_retries': True,
    'aggregate_48000_row_campaign_claim': 'pending combined audit of both revalidated prefixes and this tail',
    'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
})

groups = {}
for row in rows:
    key = group_key(row)
    value = groups.setdefault(key, {'planned': 0, 'completed': 0, 'matched_expected': 0,
        'expected_status': row['expected_status'], 'clean_passes': 0,
        'detected_omissions': 0, 'failures': []})
    assert value['expected_status'] == row['expected_status']
    value['planned'] += 1
assert len(groups) == GROUP_COUNT
assert sum(group['planned'] for group in groups.values()) == TAIL_COUNT
assert all(group['planned'] in (293,294) for group in groups.values())
assert sum(r['mutation']=='none' for r in rows) == 7640

results = []
failed = False

def checkpoint(status):
    value = {'status': status, 'scope': 'tail_only', 'expected': len(rows),
        'completed': len(results),
        'matched_expected': sum(x['matched_expected'] for x in groups.values()),
        'clean_passes': sum(x['clean_passes'] for x in groups.values()),
        'detected_omissions': sum(x['detected_omissions'] for x in groups.values()),
        'groups': groups,
        'completed_prefix_rows': COMBINED_PREFIX_COUNT,
        'tail_plan_sha256': plan_sha256,
        'original_manifest_sha256': plan['original_manifest_sha256'],
        'revalidation_summary_sha256': plan['revalidation_summary_sha256'],
        'native_receipt_sha256': context['native_receipt_sha256'],
        'java_receipt_sha256': context['java_receipt_sha256'],
        'validator_sha256': context['validator_sha256'],
        'validator_modules_sha256': validator_modules}
    temporary = D / 'summary.pending.json'
    save(temporary, value)
    temporary.replace(D / 'summary.json')


def execute(row):
    name = (f'{a.prefix}/{row["iteration"]:04d}-{row["case"]}-{row["mode"]}-'
            f'{row["variant"]}-{row["mutation"]}-s{row["seed"]}')
    result = run_case(row['variant'], row['case'], row['mode'], row['seed'],
                      row['mutation'], name, context)
    return row, name, result


remaining = iter(rows)
pending = {}
checkpoint('running')
with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:
    for _ in range(a.jobs):
        row = next(remaining, None)
        if row is not None:
            pending[pool.submit(execute, row)] = row
    while pending:
        done, _ = concurrent.futures.wait(pending, return_when=concurrent.futures.FIRST_COMPLETED)
        for future in done:
            pending.pop(future)
            row, name, result = future.result()
            group = groups[group_key(row)]
            group['completed'] += 1
            compact = {**row, 'run': name, 'status': result['status'], 'error': result.get('error')}
            results.append(compact)
            with (D / 'results.jsonl').open('a') as output:
                output.write(json.dumps(compact) + '\n')
            if result['status'] == row['expected_status']:
                group['matched_expected'] += 1
                group['clean_passes' if row['mutation'] == 'none' else 'detected_omissions'] += 1
            else:
                group['failures'].append(compact)
                failed = True
        checkpoint('draining_after_failure' if failed else 'running')
        if failed or len(results) % 48 == 0:
            print(json.dumps({'completed': len(results), 'expected': len(rows),
                              'failed': sum(len(g['failures']) for g in groups.values())}), flush=True)
        if not failed:
            while len(pending) < a.jobs:
                row = next(remaining, None)
                if row is None:
                    break
                pending[pool.submit(execute, row)] = row

assert preflight(a.java, a.profiles) == context, 'candidate changed across tail campaign'
assert {name: sha(O / name) for name in validator_module_names} == validator_modules, 'validator dependency changed across tail campaign'
assert sha(plan_path) == plan_sha256, 'tail plan changed during execution'
status = 'failed_partial' if failed else 'passed'
if not failed:
    assert len(results) == len(rows)
    assert all(g['completed'] == g['matched_expected'] == g['planned'] for g in groups.values())
checkpoint(status)
print(status, len(results), 'of', len(rows), '(tail rows only)', flush=True)
raise SystemExit(1 if failed else 0)
