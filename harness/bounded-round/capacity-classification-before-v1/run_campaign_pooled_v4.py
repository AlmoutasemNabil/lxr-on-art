"""Run fresh ART processes serially inside two persistent owned containers."""
import datetime
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys
import time
import uuid
import signal
from collections import Counter

from pooled_container import create_command, inspect_owned

P = Path(__file__).resolve().parent
D = P / 'campaign'
manifest_path = D / 'manifest.json'
manifest = json.loads(manifest_path.read_text())
assert manifest['status'] == 'frozen'
assert len(manifest['samples']) == 120
assert manifest['execution_mode'] == 'fresh_processes_in_two_persistent_collector_containers'
assert manifest['fresh_processes_per_cell'] == 10
assert set(Counter((s['collector'], s['workload'], s['heap_ratio']) for s in manifest['samples']).values()) == {10}
context = json.loads((P / 'runtime-context-candidate.json').read_text())
token = uuid.uuid4().hex
containers = {collector: 'lxr-signal-pool-' + token + '-' + collector.lower() for collector in ('LXR', 'MS')}
attempted_containers = []
started = datetime.datetime.now(datetime.timezone.utc).isoformat()
state = {'status': 'running', 'started_utc': started,
         'manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
         'completed': [], 'active': None, 'pool_token': token, 'containers': containers,
         'execution_mode': manifest['execution_mode'],
         'process_scope': 'one fresh Python interpreter and ART process per sample; containers persist across samples',
         'container_creation': [], 'container_cleanup': []}
state_path = D / 'state.json'
assert not state_path.exists(), 'Use a new campaign for reruns; preserve first-attempt evidence'

def save():
    state['updated_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    temporary = D / 'state.tmp'
    temporary.write_text(json.dumps(state, indent=2) + '\n')
    temporary.replace(state_path)

def verify_sources():
    for name, expected in manifest['pooled_source_sha256'].items():
        assert hashlib.sha256((P / name).read_bytes()).hexdigest() == expected, 'Frozen source changed: ' + name
    assert hashlib.sha256((P / 'runtime-context-candidate.json').read_bytes()).hexdigest() == manifest['context_sha256']

def stop_signal(signum, frame):
    raise KeyboardInterrupt('Controller interrupted by signal ' + str(signum))

signal.signal(signal.SIGTERM, stop_signal)
signal.signal(signal.SIGHUP, stop_signal)
save()
try:
    verify_sources()
    names = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}'], text=True, timeout=30).splitlines()
    assert not names, ('Active container prevents campaign pool creation', names)
    for collector, name in containers.items():
        command = create_command(context, collector, P, name, token)
        creation = {'collector': collector, 'name': name, 'argv': command, 'status': 'creating'}
        state['container_creation'].append(creation)
        attempted_containers.append(name)
        save()
        result = subprocess.run(command, text=True, capture_output=True, timeout=180)
        creation.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
        assert result.returncode == 0, 'Pool container creation failed; no automatic retry'
        info = inspect_owned(name, token, collector)
        assert info['State']['Running']
        creation.update(status='running', container_id=info['Id'])
        save()
    for index, sample in enumerate(manifest['samples']):
        verify_sources()
        assert hashlib.sha256((P / 'sample_runner_pooled_v4.py').read_bytes()).hexdigest() == manifest['runner_sha256']
        assert hashlib.sha256((P / 'runtime-context-candidate.json').read_bytes()).hexdigest() == manifest['context_sha256']
        # Exclude build activity and parallel ART tests. Other host load remains a limitation.
        names = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}'], text=True, timeout=30).splitlines()
        assert set(names) == set(containers.values()), ('Only campaign-owned pool containers may run', names)
        for collector, name in containers.items():
            assert inspect_owned(name, token, collector)['State']['Running']
        assert not (P / (sample['label'] + '-launch.json')).exists()
        state['active'] = sample
        save()
        argv = [sys.executable, str(P / 'sample_runner_pooled_v4.py'), '--context', str(P / 'runtime-context-candidate.json'),
                '--container', containers[sample['collector']], '--pool-token', token]
        for key in ('label', 'collector', 'workload', 'heap_mib', 'seed'):
            argv += ['--' + key.replace('_', '-'), str(sample[key])]
        for key, value in [('live', manifest['live_nodes']), ('payload', manifest['payload_bytes']),
                           ('iterations', manifest['timed_operations']), ('warmup', manifest['warmup_operations'])]:
            argv += ['--' + key, str(value)]
        process = subprocess.run(argv)
        run_path = P / 'runs' / sample['label'] / 'run.json'
        run = json.loads(run_path.read_text()) if run_path.exists() else {}
        stderr_path = run_path.parent / 'stderr.log'
        raw_error = stderr_path.read_text(errors='replace') if stderr_path.exists() else ''
        fatal_error = re.search(
            r'Fatal|Check failed|panic|sanitizer|\b(?:SIG)?(?:SEGV|ABRT|BUS|ILL)\b|'
            r'Abort message|error=mmap', raw_error, re.IGNORECASE)
        capacity_failure = (run.get('status') == 'failed' and process.returncode == 1
                            and run.get('exit_code') == 1
                            and 'Exception in thread "main" java.lang.OutOfMemoryError' in raw_error
                            and fatal_error is None
                            and run.get('android_data_cleaned') is True
                            and not run.get('cleanup_error'))
        record = {'label': sample['label'], 'exit_code': process.returncode,
                  'status': run.get('status', 'missing'), 'capacity_failure': capacity_failure}
        state['completed'].append(record)
        state['active'] = None
        save()
        print(json.dumps({'completed': index + 1, 'total': len(manifest['samples']), **record}), flush=True)
        assert (process.returncode == 0 and run.get('status') == 'passed') or capacity_failure, 'Unexpected sample failure: investigate before continuing'
        if run.get('status') == 'passed':
            for previous in manifest['samples'][:index]:
                if (previous['workload'], previous['heap_ratio'], previous['replicate']) != (sample['workload'], sample['heap_ratio'], sample['replicate']):
                    continue
                other_path = P / 'runs' / previous['label'] / 'run.json'
                if other_path.exists():
                    other = json.loads(other_path.read_text())
                    if other.get('status') == 'passed':
                        assert other['metrics']['checksum'] == run['metrics']['checksum'], 'Paired collector endpoint checksum mismatch'
    state['status'] = 'complete'
except BaseException as error:
    state.update(status='stopped', error=repr(error))
    raise
finally:
    for name in reversed(attempted_containers):
        cleanup = {'name': name, 'status': 'removing'}
        try:
            # Names contain this controller's unpredictable UUID and were reserved only here.
            # No broad docker prune/stop, and never remove a container with another owner label.
            lookup = subprocess.run(['docker', 'inspect', name], text=True, capture_output=True, timeout=30)
            if lookup.returncode == 0:
                inspect_owned(name, token)
                result = subprocess.run(['docker', 'rm', '-f', name], text=True, capture_output=True, timeout=60)
                cleanup.update(status='removed' if result.returncode == 0 else 'failed', exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
            elif 'No such' in lookup.stderr:
                cleanup['status'] = 'not_present'
            else:
                cleanup.update(status='failed', stderr=lookup.stderr)
        except BaseException as cleanup_error:
            cleanup.update(status='failed', error=repr(cleanup_error))
        state['container_cleanup'].append(cleanup)
    if any(row['status'] == 'failed' for row in state['container_cleanup']):
        state.update(status='stopped', cleanup_error='Owned container cleanup incomplete; inspect state.json')
    save()
    if state.get('cleanup_error'):
        raise RuntimeError(state['cleanup_error'])
