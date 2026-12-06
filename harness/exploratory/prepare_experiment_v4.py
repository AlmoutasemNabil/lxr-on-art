"""Approved execution only: six 64 MiB calibrations, then two separate regression pilots.

Does not freeze a campaign, build anything, or start measurement/attribution samples.
"""
import datetime
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import uuid

from pooled_container import create_command, inspect_owned

P = Path(__file__).resolve().parent
context_path = P / 'runtime-context-v4.json'
context = json.loads(context_path.read_text())
assert context['benchmark'] == 'benchmark-v4'
plan = json.loads((P / 'campaign-v4/planned-order.json').read_text())
old_manifest = json.loads((P / 'campaign/manifest.json').read_text())
seed = next(sample['seed'] for sample in plan['samples'] if sample['replicate'] == 0)
record = P / 'v4-calibration-regression.json'
assert not record.exists(), 'Preserve first-attempt evidence; no automatic retries'
token = uuid.uuid4().hex
containers = {collector: 'lxr-signal-prepare-v4-' + token + '-' + collector.lower() for collector in ('LXR', 'MS')}
attempted = []
samples = [{'label': collector.lower() + '-' + workload + '-calibration-v4',
            'collector': collector, 'workload': workload, 'heap_mib': 64,
            'kind': 'calibration', 'flags': ['--calibrate']}
           for collector in ('LXR', 'MS') for workload in ('churn', 'list', 'cache')]
for collector, ratio in [('MS', 2), ('LXR', 4)]:
    original = next(sample for sample in old_manifest['samples']
                    if sample['collector'] == collector and sample['workload'] == 'cache'
                    and sample['heap_ratio'] == ratio and sample['replicate'] == 0)
    samples.append({'label': 'regression-v4-' + collector.lower() + '-cache-old' + str(ratio) + 'x',
                    'collector': collector, 'workload': 'cache', 'heap_mib': original['heap_mib'],
                    'kind': 'separate_regression_pilot', 'flags': ['--pilot']})
for sample in samples:
    assert not (P / 'runs' / sample['label']).exists()
    assert not (P / (sample['label'] + '-launch.json')).exists()
state = {'status': 'running', 'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'scope': 'v4 calibration and separate output-preallocation regression pilots; not measurement cells',
         'context_sha256': hashlib.sha256(context_path.read_bytes()).hexdigest(),
         'driver_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
         'runner_sha256': hashlib.sha256((P / 'sample_runner_pooled_v4.py').read_bytes()).hexdigest(),
         'pool_token': token, 'containers': containers, 'creation': [], 'cleanup': [], 'runs': [], 'active': None}


def save():
    record.write_text(json.dumps(state, indent=2) + '\n')


def stop(signum, frame):
    raise KeyboardInterrupt('Preparation interrupted by signal ' + str(signum))


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGHUP, stop)
save()
try:
    names = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}'], text=True, timeout=30).splitlines()
    assert not names, ('Active container prevents serialized preparation', names)
    for collector, name in containers.items():
        command = create_command(context, collector, P, name, token)
        creation = {'collector': collector, 'name': name, 'argv': command, 'status': 'creating'}
        state['creation'].append(creation)
        attempted.append(name)
        save()
        created = subprocess.run(command, text=True, capture_output=True, timeout=180)
        creation.update(exit_code=created.returncode, stdout=created.stdout, stderr=created.stderr)
        assert created.returncode == 0, 'Pool creation failed; no automatic retry'
        info = inspect_owned(name, token, collector)
        assert info['State']['Running']
        creation.update(status='running', container_id=info['Id'])
        save()
    for sample in samples:
        assert hashlib.sha256(context_path.read_bytes()).hexdigest() == state['context_sha256']
        assert hashlib.sha256((P / 'sample_runner_pooled_v4.py').read_bytes()).hexdigest() == state['runner_sha256']
        names = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}'], text=True, timeout=30).splitlines()
        assert set(names) == set(containers.values())
        state['active'] = sample
        save()
        command = [sys.executable, str(P / 'sample_runner_pooled_v4.py'), '--context', str(context_path),
                   '--container', containers[sample['collector']], '--pool-token', token]
        for field in ('label', 'collector', 'workload', 'heap_mib'):
            command += ['--' + field.replace('_', '-'), str(sample[field])]
        for field, value in [('seed', seed), ('live', plan['live_nodes']), ('payload', plan['payload_bytes']),
                             ('iterations', plan['timed_operations']), ('warmup', plan['warmup_operations'])]:
            command += ['--' + field, str(value)]
        command += sample['flags']
        process = subprocess.run(command)
        directory = P / 'runs' / sample['label']
        run = json.loads((directory / 'run.json').read_text()) if (directory / 'run.json').exists() else {}
        stderr = (directory / 'stderr.log').read_text(errors='replace') if (directory / 'stderr.log').exists() else ''
        output = (directory / 'stdout.jsonl').read_text().splitlines() if (directory / 'stdout.jsonl').exists() else []
        setup_seen = any(json.loads(line).get('event') == 'setup' and json.loads(line).get('logging_preallocated') is True for line in output if line.strip())
        oom = (setup_seen and run.get('status') == 'failed' and run.get('exit_code') not in (0, None)
               and run.get('android_data_cleaned') is True and not run.get('cleanup_error')
               and 'java.lang.OutOfMemoryError' in stderr)
        state['runs'].append({**sample, 'argv': command, 'exit_code': process.returncode,
                              'status': run.get('status', 'missing'), 'logging_setup_seen': setup_seen, 'capacity_failure': oom})
        state['active'] = None
        save()
        print(json.dumps(state['runs'][-1]), flush=True)
        passed = process.returncode == 0 and run.get('status') == 'passed'
        assert passed or (sample['kind'] == 'separate_regression_pilot' and oom), 'Unexpected v4 preparation failure'
    state['status'] = 'complete'
except BaseException as error:
    state.update(status='stopped', error=repr(error))
    raise
finally:
    for name in reversed(attempted):
        cleanup = {'name': name}
        try:
            lookup = subprocess.run(['docker', 'inspect', name], text=True, capture_output=True, timeout=30)
            if lookup.returncode == 0:
                inspect_owned(name, token)
                removed = subprocess.run(['docker', 'rm', '-f', name], text=True, capture_output=True, timeout=60)
                cleanup.update(status='removed' if removed.returncode == 0 else 'failed',
                               exit_code=removed.returncode, stdout=removed.stdout, stderr=removed.stderr)
            elif 'No such' in lookup.stderr:
                cleanup['status'] = 'not_present'
            else:
                cleanup.update(status='failed', stderr=lookup.stderr)
        except BaseException as error:
            cleanup.update(status='failed', error=repr(error))
        state['cleanup'].append(cleanup)
    if any(item['status'] == 'failed' for item in state['cleanup']):
        state.update(status='stopped', cleanup_error='Owned container cleanup incomplete')
    save()
    if state.get('cleanup_error'):
        raise RuntimeError(state['cleanup_error'])
