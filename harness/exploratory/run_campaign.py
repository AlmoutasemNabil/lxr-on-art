"""Run frozen samples serially; retain failures and stop on unexpected errors."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

P = Path(__file__).resolve().parent
D = P / 'campaign'
manifest_path = D / 'manifest.json'
manifest = json.loads(manifest_path.read_text())
assert manifest['status'] == 'frozen'
assert len(manifest['samples']) == 120
started = datetime.datetime.now(datetime.timezone.utc).isoformat()
state = {'status': 'running', 'started_utc': started,
         'manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
         'completed': [], 'active': None}
state_path = D / 'state.json'
assert not state_path.exists(), 'Use a new campaign for reruns; preserve first-attempt evidence'

def save():
    state['updated_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    temporary = D / 'state.tmp'
    temporary.write_text(json.dumps(state, indent=2) + '\n')
    temporary.replace(state_path)

save()
try:
    for index, sample in enumerate(manifest['samples']):
        assert hashlib.sha256((P / 'sample_runner.py').read_bytes()).hexdigest() == manifest['runner_sha256']
        assert hashlib.sha256((P / 'runtime-context-v3.json').read_bytes()).hexdigest() == manifest['context_sha256']
        # Exclude build activity and parallel ART tests. Other host load remains a limitation.
        names = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}'], text=True).splitlines()
        assert not names, ('Active container prevents serialized sample', names)
        assert not (P / (sample['label'] + '-launch.json')).exists()
        state['active'] = sample
        save()
        argv = [sys.executable, str(P / 'sample_runner.py'), '--context', str(P / 'runtime-context-v3.json')]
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
        capacity_failure = run.get('status') == 'failed' and 'java.lang.OutOfMemoryError' in raw_error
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
    save()
