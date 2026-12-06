import subprocess
from pathlib import Path
import runner as r

O = r.O
source = O / 'cm-fixture-v1/RcConcurrentFixture.java'
classes, dex = O / 'cm-classes-v1', O / 'cm-dex-v1'
classes.mkdir(); dex.mkdir()
jdk = Path('<ANDROID_STUDIO>/Contents/jbr/Contents/Home/bin')
d8 = Path('<USER_HOME><ANDROID_SDK>/sdk/build-tools/36.0.0/lib/d8.jar')
r.save(O / 'cm-fixture-protocol-v1.json', {
    'hypothesis': 'A promoted unreachable cycle survives two allocation-triggered RC pauses and retires only in FinalMark after real concurrent scanning overlaps mutator progress.',
    'falsifiers': ['premature identity retirement', 'no Initial/Final pair', 'Full fallback',
                   'no nonempty tracing packet with bracketed mutator heartbeat progress',
                   'cycle identities not retired in FinalMark'],
    'heap_mb': 64, 'pressure_limit_bytes': 512 << 20, 'deadline_per_phase_seconds': 60,
    'source_sha256': r.sha(source), 'correctness_only': True,
    'trigger': 'normal allocation policy for RC and Initial; normal worker closing request or allocation policy for Final',
    'restrictions': ['one GC worker', 'no movement', 'interpreter fixture', 'Linux Docker correctness only'],
    'known_open_gap': 'RC-only weak/finalizer processing GAP-REF-001'})
commands = [[str(jdk/'javac'), '--release', '11', '-Xlint:all', '-d', str(classes), str(source)]]
try:
    with (O / 'cm-java-v1.log').open('x') as log:
        subprocess.run(commands[0], stdout=log, stderr=subprocess.STDOUT, check=True)
        commands.append([str(jdk/'java'), '-cp', str(d8), 'com.android.tools.r8.D8',
                         '--min-api', '28', '--output', str(dex),
                         *[str(p) for p in sorted(classes.glob('*.class'))]])
        subprocess.run(commands[1], stdout=log, stderr=subprocess.STDOUT, check=True)
    r.save(O / 'cm-java-v1.json', {'commands': commands, 'source': str(source),
           'source_sha256': r.sha(source), 'dex_sha256': r.sha(dex/'classes.dex'),
           'd8_sha256': r.sha(d8)})
    print('CM FIXTURE DEX READY', flush=True)
except BaseException as error:
    r.failure('cm-java-v1', repr(error)); raise
