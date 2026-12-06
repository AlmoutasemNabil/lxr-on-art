"""Compile a frozen benchmark source directory with the existing local D8."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import struct
import subprocess

P = Path(__file__).resolve().parent
J = Path('<ANDROID_STUDIO>/Contents/jbr/Contents/Home/bin')
parser = argparse.ArgumentParser()
parser.add_argument('label')
parser.add_argument('--d8', type=Path, default=Path('/tmp/lxr-signal-d8-20261120.jar'))
args = parser.parse_args()
B = P / args.label
assert B.parent == P and B.is_dir()
assert not (B / 'receipt.json').exists()
for name in ('classes', 'dex'):
    (B / name).mkdir(exist_ok=True)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
sources = sorted((B / 'sources').glob('*.java'))
manifest = {p.name: sha(p) for p in sources}
commands = [[str(J / 'javac'), '--release', '11', '-Xlint:all', '-d', str(B / 'classes'),
             *map(str, sources)]]
row = {'status': 'building', 'sources': manifest, 'commands': commands}
try:
    with (B / 'build.log').open('x') as log:
        subprocess.run(commands[0], check=True, stdout=log, stderr=subprocess.STDOUT, timeout=120)
        commands.append([str(J / 'java'), '-Xmx512m', '-cp', str(args.d8),
                         'com.android.tools.r8.D8', '--min-api', '28', '--output', str(B / 'dex'),
                         *map(str, sorted((B / 'classes').glob('*.class')))])
        subprocess.run(commands[-1], check=True, stdout=log, stderr=subprocess.STDOUT, timeout=300)
    assert {p.name: sha(p) for p in sources} == manifest, 'source changed during compilation'
    dex = B / 'dex/classes.dex'
    row.update(status='built', dex_sha256=sha(dex),
               dex_checksum=struct.unpack_from('<I', dex.read_bytes(), 8)[0],
               d8_sha256=sha(args.d8), scope='interpreted workload; native metric boundaries')
except Exception as error:
    row.update(status='failed', error=repr(error))
    with (P / 'failures.jsonl').open('a') as f:
        f.write(json.dumps({'id': 'BUILD-' + args.label, 'category': 'fixture_build',
                           'status': 'failed', 'summary': repr(error),
                           'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
    raise
finally:
    (B / 'receipt.json').write_text(json.dumps(row, indent=2) + '\n')
print('Built', args.label)
