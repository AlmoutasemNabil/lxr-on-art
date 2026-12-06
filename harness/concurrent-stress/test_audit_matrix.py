"""Run the unchanged checkpoint suite; preserve every mutant outcome for review."""
import argparse, json
import runner as r

p = argparse.ArgumentParser()
p.add_argument('label')
p.add_argument('--mutation', choices=['none', 'null-prewrite', 'publish-root'], default='none')
p.add_argument('--compiled-only', action='store_true')
a = p.parse_args()
jobs = []
for variant in ['debug', 'release']:
    if not a.compiled_only:
        for case in ['allocation_pressure', 'small_allocation_pressure', 'acyclic', 'cycle', 'weak_reference', 'jni_weak']:
            name = f'{a.label}-{variant}-{case}'
            jobs.append((name, ['python3', '/record/run_rc_cases.py', variant, case, name], 360))
    for pressure in ['0', '1']:
        for mode in (['stock', 'conservative', 'optimized', 'inline'] if pressure == '0' else ['conservative', 'optimized', 'inline']):
            name = f'{a.label}-{variant}-{"rc" if pressure == "1" else "full"}-{mode}'
            jobs.append((name, ['env', 'ART_ARC_BOOT_IMAGES=boot-images-v4',
                'ART_LXR_TEST_RC_PRESSURE=' + pressure,
                'ART_ARC_CASE_FAST_LOG=' + ('1' if mode == 'inline' else '0'),
                'python3', '/record/run_cases.py', variant,
                'optimized' if mode == 'inline' else mode, name], 360))
if not a.compiled_only:
    name = a.label + '-regression'
    jobs.append((name, ['env', 'ART_LXR_TEST_INTERLEAVE_RC=1', 'python3', '/record/regression_container.py', name], 1200))
    name = a.label + '-negative'
    jobs.append((name, ['python3', '/record/negative_cases.py', name], 480))

summary = {'scope': 'correctness_only', 'mutation': a.mutation,
           'build_receipt_sha256': r.sha(r.O / 'build-receipt.json'), 'jobs': []}
for name, argv, seconds in jobs:
    receipt = r.O / (name + '.json')
    if not receipt.exists():
        try:
            r.run(name, argv, seconds=seconds, images='boot-images-v4')
        except Exception as error:
            print('RETAINED FAILURE', name, str(error), flush=True)
    outcome = json.loads(receipt.read_text())
    texts = [(r.O / (name + '.log')).read_text(errors='replace')]
    if (r.O / name).exists():
        texts.extend(x.read_text(errors='replace') for x in (r.O / name).rglob('stderr.log'))
    markers = sorted({line for text in texts for line in text.splitlines() if line.startswith('LXR_MUTATION ')})
    item = {'name': name, 'exit_code': outcome.get('exit_code'), 'error': outcome.get('error'), 'mutation_markers': markers}
    summary['jobs'].append(item)
    summary['status'] = 'running'
    r.save(r.O / (a.label + '-matrix.json'), summary)
    if a.mutation == 'none' and outcome.get('exit_code') != 0:
        raise SystemExit('Clean control failed: ' + name)
summary['status'] = 'completed_outcomes_pending_review' if a.mutation != 'none' else 'passed'
r.save(r.O / (a.label + '-matrix.json'), summary)
print(json.dumps(summary, indent=2), flush=True)
