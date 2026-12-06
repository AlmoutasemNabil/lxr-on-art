"""Run new fixtures against immutable accepted binaries, overlaying only new dex."""
import argparse, datetime, fcntl, json, subprocess, time
from pathlib import Path
D = Path(__file__).resolve().parent
O = D.parent
C = json.loads((O / 'config.json').read_text())
p = argparse.ArgumentParser()
p.add_argument('label'); p.add_argument('--build', required=True)
p.add_argument('--case', choices=('stress', 'soft'), required=True)
p.add_argument('--profile', choices=('debug', 'release'), required=True)
p.add_argument('--seconds', type=int, default=120)
p.add_argument('--seed', type=int, default=1)
a = p.parse_args()
record = D / (a.label + '.json')
assert not record.exists(), record
timeout = a.seconds + 600 if a.case == 'stress' else 600
cmd = ['docker', 'run', '--rm', '--init', '--pull=never', '--network=none', '--ulimit', 'core=0',
       '--name', O.name + '-' + a.label, '--workdir', '/src']
mounts = [(C['source'], '/src', True), (C['art'], '/src/art', True),
          (C['output'], C['container_output'], True), (str(O), '/record', False),
          (C['root'] + '/tools', '/tools', True),
          (str(O / 'boot-images-v4/generated/javalib'), C['container_output'] + '/host/linux-x86/apex/art_boot_images/javalib', True),
          (str(D / a.build / 'dex/classes.dex'), '/record/dex/classes.dex', True)]
for src, dst, ro in mounts:
    cmd += ['--mount', 'type=bind,src=' + src + ',dst=' + dst + (',readonly' if ro else '')]
cmd += [C['image'], 'timeout', '--kill-after=10s', str(timeout) + 's',
        'python3', '-u', '/record/closeout/run_fixture.py', a.label, '--build', a.build,
        '--case', a.case, '--profile', a.profile, '--seconds', str(a.seconds), '--seed', str(a.seed)]
row = {'status': 'starting', 'argv': cmd, 'started_ns': time.time_ns()}
def save(): record.write_text(json.dumps(row, indent=2) + '\n')
save()
try:
    with (O / '.docker-run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with (D / (a.label + '.log')).open('x') as log:
            child = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
            row.update(status='running', pid=child.pid); save()
            code = child.wait(timeout=timeout + 60)
    row.update(status='passed' if code == 0 else 'failed', exit_code=code)
    if code: raise RuntimeError('container exit ' + str(code))
except BaseException as e:
    row.update(status='failed', error=repr(e))
    # This name is unique to this invocation; never stop unrelated containers.
    subprocess.run(['docker', 'rm', '-f', O.name + '-' + a.label], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=30)
    with (O / 'failures.jsonl').open('a') as f:
        f.write(json.dumps({'id': 'CLOSEOUT-LAUNCH-' + a.label, 'category': 'execution', 'status': 'open',
             'summary': repr(e), 'run': 'closeout/' + a.label, 'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
    raise
finally:
    row['ended_ns'] = time.time_ns(); save()
print(json.dumps(row), flush=True)
