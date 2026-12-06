"""Build only the new close-out fixtures; preserve all accepted inputs."""
import datetime, hashlib, json, struct, subprocess, sys
from pathlib import Path

D = Path(__file__).resolve().parent
O = D.parent
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p, x): Path(p).write_text(json.dumps(x, indent=2) + '\n')
label = sys.argv[1]
out = D / label
out.mkdir()
(out / 'classes').mkdir()
(out / 'dex').mkdir()
(out / 'sources').mkdir()
sources = sorted((D / 'sources').glob('*.java'))
for f in sources: (out / 'sources' / f.name).write_bytes(f.read_bytes())
manifest = {f.name: sha(f) for f in sources}
jdk = Path('<ANDROID_STUDIO>/Contents/jbr/Contents/Home/bin')
config = json.loads((O / 'config.json').read_text())
d8 = Path(config['output']) / 'host/linux-x86/framework/d8.jar'
commands = [[str(jdk / 'javac'), '--release', '11', '-Xlint:all', '-d', str(out / 'classes'),
             *map(str, sorted((out / 'sources').glob('*.java')))]]
try:
    with (out / 'build.log').open('x') as log:
        subprocess.run(commands[0], stdout=log, stderr=subprocess.STDOUT, check=True)
        commands.append([str(jdk / 'java'), '-cp', str(d8), 'com.android.tools.r8.D8',
                         '--min-api', '28', '--output', str(out / 'dex'),
                         *map(str, sorted((out / 'classes').glob('*.class')))])
        subprocess.run(commands[-1], stdout=log, stderr=subprocess.STDOUT, check=True)
    dex = out / 'dex/classes.dex'
    save(out / 'receipt.json', {'status': 'built', 'sources': manifest, 'commands': commands,
         'dex_sha256': sha(dex), 'dex_checksum': struct.unpack_from('<I', dex.read_bytes(), 8)[0],
         'd8_sha256': sha(d8), 'build_script_sha256': sha(__file__)})
    print('BUILT', label, flush=True)
except BaseException as e:
    with (O / 'failures.jsonl').open('a') as log:
        log.write(json.dumps({'id': 'CLOSEOUT-BUILD-' + label, 'category': 'fixture_build',
            'status': 'open', 'summary': repr(e), 'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
    raise
