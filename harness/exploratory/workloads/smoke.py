"""Host HotSpot functional checks only. Run from this directory."""
import json
from pathlib import Path
import subprocess

JAVA_HOME = Path('<ANDROID_STUDIO>/Contents/jbr/Contents/Home')
LOGS = Path('logs')
LOGS.mkdir(exist_ok=True)
Path('classes').mkdir(exist_ok=True)

def invoke(name, command, success=True):
    result = subprocess.run(command, text=True, capture_output=True)
    (LOGS / (name + '.log')).write_text(result.stdout + result.stderr)
    assert (result.returncode == 0) == success, (name, result.returncode)
    return result.stdout

invoke('javac-version', [str(JAVA_HOME / 'bin/javac'), '-version'])
invoke('java-version', [str(JAVA_HOME / 'bin/java'), '-version'])
invoke('compile', [str(JAVA_HOME / 'bin/javac'), '--release', '8', '-d', 'classes',
                   'AllocationSignal.java'])
base = [str(JAVA_HOME / 'bin/java'), '-cp', 'classes', 'AllocationSignal']
checks = []
for mode in ('churn', 'list', 'cache'):
    for live, payload, iterations, seed, warmup in (
            (128, 64, 10001, 42, 101), (1, 1, 11, 0, 0),
            (7, 257, 101, -9223372036854775808, 5)):
        args = [mode, *map(str, (live, payload, iterations, seed, warmup))]
        name = f'{mode}-live{live}'
        records = []
        for repeat in (1, 2):
            output = invoke(f'{name}-repeat{repeat}', base + args)
            events = [json.loads(line) for line in output.splitlines()]
            assert [event['event'] for event in events] == ['begin', 'end']
            for event in events:
                assert event['before_live_count'] == event['after_live_count'] == live
                assert event['operations'] == iterations
                assert event['scope'] == 'workload_smoke'
            end = events[1]
            assert end['elapsed_nanos'] >= 0
            if mode == 'cache':
                hits = sum((warmup + i) % 2 == 0 for i in range(iterations))
                assert end['cache_hits'] == hits
                assert end['allocations'] == end['evictions'] == iterations - hits
            else:
                assert end['allocations'] == iterations
                assert end['cache_hits'] == end['evictions'] == 0
            for event in events:
                event.pop('elapsed_nanos')
            records.append(events)
        assert records[0] == records[1], name + ' nondeterministic data'
        checks.append(name + ': counts, operations, allocations, checksum determinism PASS')
for name, args in (
        ('bad-mode', ['other', '1', '1', '1', '1']),
        ('zero-live', ['churn', '0', '1', '1', '1']),
        ('oversize-payload', ['churn', '1', '1048577', '1', '1']),
        ('oversize-total', ['churn', '1000000', '1024', '1', '1']),
        ('too-many-iterations', ['list', '1', '1', '1000000001', '1']),
        ('negative-warmup', ['cache', '1', '1', '1', '1', '-1'])):
    invoke(name, base + args, success=False)
    checks.append(name + ': rejected PASS')
summary = 'HOST HOTSPOT FUNCTIONAL CHECKS ONLY; NO LXR/CMC RESULTS\n' + '\n'.join(checks) + '\n'
(LOGS / 'summary.txt').write_text(summary)
print(summary, end='')
