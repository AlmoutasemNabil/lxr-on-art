"""Start the isolated diagnostic controls; preserve all historical evidence."""
import datetime
import json
from pathlib import Path
import subprocess
import sys
import time
P = Path(__file__).resolve().parent
C = json.loads((P / 'runtime-context.json').read_text())
S = C['collectors']['LXR']
label = sys.argv[1]
assert '/' not in label
record = P / (label + '-launch.json')
assert not record.exists()
argv = ['docker', 'run', '--rm', '--init', '--pull=never', '--network=none',
        '--name', 'lxr-signal-' + label, '--ulimit', 'core=0', '--workdir', '/src',
        '--tmpfs', '/tmp:rw,exec,size=512m']
for source, target, readonly in [
    (C['source'], '/src', True), (S['art_host'], '/src/art', True),
    (S['output_host'], S['output_container'], True), (C['old_record'], '/record', True),
    (str(P), '/measurement', False), (C['tools'], '/tools', True),
    (S['boot_overlay'], S['output_container'] + '/host/linux-x86/apex/art_boot_images/javalib', True)]:
    argv += ['--mount', 'type=bind,src=' + source + ',dst=' + target + (',readonly' if readonly else '')]
argv += [C['image'], 'timeout', '--kill-after=10s', '2400s', 'python3', '-u',
         '/measurement/run_diagnostic_controls_v2.py', label]
row = {'status': 'running', 'argv': argv, 'started_ns': time.time_ns()}
record.write_text(json.dumps(row, indent=2) + '\n')
try:
    with (P / (label + '-launch.log')).open('x') as log:
        result = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=2460)
    row['exit_code'] = result.returncode
    assert result.returncode == 0, 'diagnostic controls failed'
    row['status'] = 'passed'
except BaseException as error:
    row.update(status='failed', error=repr(error))
    with (P / 'failures.jsonl').open('a') as f:
        f.write(json.dumps({'id': label, 'category': 'diagnostic_control_launch', 'status': 'failed',
                           'summary': repr(error), 'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
    raise
finally:
    row['ended_ns'] = time.time_ns()
    record.write_text(json.dumps(row, indent=2) + '\n')
print(label, row['status'])
