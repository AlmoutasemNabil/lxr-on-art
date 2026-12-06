"""One isolated ART process. Measurements are exploratory container evidence only."""
import argparse
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

P = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--context', required=True)
parser.add_argument('--label', required=True)
parser.add_argument('--collector', choices=('LXR', 'MS'), required=True)
parser.add_argument('--workload', choices=('churn', 'list', 'cache'), required=True)
parser.add_argument('--heap-mib', type=float, required=True)
parser.add_argument('--live', type=int, default=32768)
parser.add_argument('--payload', type=int, default=64)
parser.add_argument('--iterations', type=int, default=1000000)
parser.add_argument('--warmup', type=int, default=10000)
parser.add_argument('--seed', type=int, default=11020)
parser.add_argument('--calibrate', action='store_true')
parser.add_argument('--pilot', action='store_true')
parser.add_argument('--inner', action='store_true')
parser.add_argument('--detail', action='store_true', help='Separate diagnostic attribution; never a measurement sample')
args = parser.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_.-]+', args.label), 'simple result label required'
assert args.heap_mib > 0
heap_kib = round(args.heap_mib * 1024)
assert heap_kib * 1024 == args.heap_mib * 1024 * 1024 and heap_kib % 4 == 0, 'heap must be page-aligned'

def save(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')

def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

def failure(kind, error):
    with (P / 'failures.jsonl').open('a') as stream:
        stream.write(json.dumps({'id': args.label, 'category': kind, 'status': 'failed',
                                'summary': repr(error),
                                'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')

context = json.loads(Path(args.context).read_text())
selected = context['collectors'][args.collector]
timeout = 600 if args.calibrate else 1200

if not args.inner:
    record = P / (args.label + '-launch.json')
    assert not record.exists()
    argv = ['docker', 'run', '--rm', '--init', '--pull=never', '--network=none',
            '--ulimit', 'core=0', '--name', 'lxr-signal-' + args.label,
            '--cpuset-cpus', context['cpus'], '--memory=4g', '--memory-swap=4g',
            '--tmpfs', '/tmp:rw,exec,size=512m', '--workdir', '/src']
    mounts = [(context['source'], '/src', True),
              (selected['art_host'], '/src/art', True),
              (selected['output_host'], selected['output_container'], True),
              (context['old_record'], '/record', True),
              (str(P), '/round', False), (context['baseline'], '/measurement', True), (context['tools'], '/tools', True)]
    if selected.get('boot_overlay'):
        mounts.append((selected['boot_overlay'], selected['output_container'] +
                       '/host/linux-x86/apex/art_boot_images/javalib', True))
    for source, destination, readonly in mounts:
        argv += ['--mount', 'type=bind,src=' + source + ',dst=' + destination +
                 (',readonly' if readonly else '')]
    inner = ['python3', '-u', '/round/final_profile_runner.py', '--inner',
             '--context', '/round/' + Path(args.context).name]
    for key in ('label', 'collector', 'workload', 'heap_mib', 'live', 'payload',
                'iterations', 'warmup', 'seed'):
        inner += ['--' + key.replace('_', '-'), str(getattr(args, key))]
    if args.calibrate:
        inner.append('--calibrate')
    if args.pilot:
        inner.append('--pilot')
    if args.detail:
        inner.append('--detail')
    argv += [context['image'], 'timeout', '--kill-after=10s', str(timeout + 60) + 's', *inner]
    row = {'status': 'running', 'argv': argv, 'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    save(record, row)
    try:
        with (P / (args.label + '-launch.log')).open('x') as log:
            result = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=timeout + 180)
        row['exit_code'] = result.returncode
        assert result.returncode == 0, 'container sample failed; inspect raw logs'
        row['status'] = 'passed'
    except BaseException as error:
        row.update(status='failed', error=repr(error))
        failure('sample_launch', error)
        subprocess.run(['docker', 'rm', '-f', 'lxr-signal-' + args.label],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        raise
    finally:
        save(record, row)
    print(args.label, row['status'], flush=True)
    sys.exit(0)

sys.path.insert(0, '/tools')
import host_art_boot as boot
H = Path(selected['output_container']) / 'host/linux-x86'
D = P / 'runs' / args.label
D.mkdir(parents=True)
row = {'status': 'starting', 'configuration': vars(args), 'scope': 'diagnostic_pause_profile_only',
       'compiled_workload': False, 'diagnostic_attribution': args.detail, 'runner_sha256': sha(__file__), 'context_sha256': sha(args.context)}
save(D / 'run.json', row)
try:
    configuration = boot.boot_configuration(H, 64)
    build = P / context['benchmark']
    fixture = json.loads((build / 'receipt.json').read_text())
    assert fixture['status'] == 'built' and sha(build / 'dex/classes.dex') == fixture['dex_sha256']
    helper = P / selected['metrics_library']
    assert helper.is_file()
    argv = ['bash', str(H / 'bin/art'), '--64', '--no-compile']
    if args.collector == 'LXR':
        collector = json.loads((P / selected['collector_receipt']).read_text())
        assert collector['sanity_enabled'] is False
        assert collector.get('audit_enabled') is False
        has_detail = 'headless_measurement_detail' in collector['rust_features']
        assert has_detail == args.detail, 'detail feature/run mismatch'
        row['collector_sha256'] = collector['sha256']
        assert sha(collector['path']) == collector['sha256']
        argv += ['--invoke-with', collector['wrapper']]
    argv += configuration['runtime_flags'] + [
        '-Xint', '-Xusejit:false', '-Xgc:MS', '-XX:BackgroundGC=MS',
        '-Xms' + str(heap_kib) + 'k', '-Xmx' + str(heap_kib) + 'k',
        '-XX:HeapGrowthLimit=' + str(heap_kib) + 'k',
        '-XX:ParallelGCThreads=0', '-XX:ConcGCThreads=0',
        '-XX:LongPauseLogThreshold=0', '-XX:LongGCLogThreshold=0',
        '-Dsignal.metrics.library=' + str(helper)]
    if args.collector == 'LXR':
        argv.append('-XX:MMTkHostTrial')
    if args.calibrate:
        argv.append('-Dsignal.calibrate=true')
    argv += ['-cp', str(build / 'dex/classes.dex'), 'AllocationSignal', args.workload,
             str(args.live), str(args.payload), str(args.iterations), str(args.seed), str(args.warmup)]
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('MMTK_', 'ART_ARC_', 'ART_LXR_', 'LXR_MEASUREMENT'))
           and key not in ('LD_LIBRARY_PATH', 'LD_PRELOAD', 'LD_AUDIT', 'JAVA_TOOL_OPTIONS',
                           '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS', 'ANDROID_DATA')}
    env.update(ANDROID_HOST_OUT=str(H), ANDROID_BUILD_TOP='/src', ANDROID_LOG_TAGS='*:i', LC_ALL='C')
    if args.collector == 'LXR':
        env.update(ART_ARC_PROCESS_GUARD='fork-token', ART_LXR_CONCURRENT_AUDIT='0',
                   ART_LXR_COLLECTION_LOG='0', ART_LXR_AUDIT_MUTATION='none', LXR_MEASUREMENT_METRICS='1')
    if args.detail:
        assert args.collector == 'LXR'
        env['LXR_MEASUREMENT_DETAIL'] = '1'
        env['LXR_PAUSE_PROFILE'] = '1'
        row['profiler_environment'] = {'LXR_MEASUREMENT_DETAIL':'1','LXR_PAUSE_PROFILE':'1','LXR_MEASUREMENT_METRICS':'1'}
    row.update(status='running', argv=argv, helper_sha256=sha(helper),
               dex_sha256=fixture['dex_sha256'], boot=configuration)
    save(D / 'run.json', row)
    started = time.monotonic()
    with (D / 'stdout.jsonl').open('x') as stdout, (D / 'stderr.log').open('x') as stderr:
        proc = subprocess.run(argv, env=env, cwd=D, stdout=stdout, stderr=stderr, timeout=timeout)
    row.update(exit_code=proc.returncode, whole_process_wall_seconds=time.monotonic() - started)
    assert proc.returncode == 0, 'ART process failed'
    error_text = (D / 'stderr.log').read_text()
    boot.reject_imageless_fallback(error_text)
    assert 'Using CollectorTypeMS GC.' in error_text, 'unexpected ART collector configuration'
    if args.collector == 'LXR':
        assert 'LXR_MEAS_WORKER event=start' in error_text, 'missing external collector worker'
    else:
        assert 'LXR_MEAS_' not in error_text, 'unexpected external collector in stock MS'
    output = [json.loads(line) for line in (D / 'stdout.jsonl').read_text().splitlines() if line.strip()]
    if args.calibrate:
        assert len(output) == 1 and output[0]['event'] == 'calibration'
        assert output[0]['live_nodes'] == args.live and output[0]['graph_bytes'] > 0
        assert output[0]['runtime_max_memory'] == args.heap_mib * 1024 * 1024, 'runtime heap maximum mismatch'
        row.update(status='passed', calibration=output[0])
    else:
        ends = [x for x in output if x['event'] == 'end']
        windows = [x for x in output if x['event'] == 'native_window']
        assert len(ends) == len(windows) == 1
        end = ends[0]
        assert end['before_live_count'] == end['after_live_count'] == args.live
        assert end['operations'] == args.iterations
        expected_allocations = args.iterations if args.workload != 'cache' else (args.warmup + args.iterations) // 2 - args.warmup // 2
        assert end['allocations'] == expected_allocations, 'workload allocation count mismatch'
        if args.workload == 'cache':
            assert end['evictions'] == expected_allocations
            assert end['cache_hits'] == args.iterations - expected_allocations
        assert windows[0]['runtime_max_memory'] == args.heap_mib * 1024 * 1024, 'runtime heap maximum mismatch'
        begin, finish = windows[0]['begin'], windows[0]['end']
        assert len(begin) == len(finish) == 7
        assert finish[0] > begin[0] and finish[1] > begin[1]
        expected_count = finish[4] - begin[4]
        assert expected_count > 0 or args.pilot, 'no GC inside timed window'
        lines = error_text.splitlines()
        markers = [i for i, line in enumerate(lines) if line.startswith('SIGNAL_WINDOW ')]
        assert len(markers) == 2 and markers[0] < markers[1]
        assert 'stage=1' in lines[markers[0]] and 'stage=2' in lines[markers[1]]
        pauses = []
        phase_rows = []
        if args.collector == 'LXR':
            for line in lines:
                if not line.startswith('LXR_MEAS_PAUSE '):
                    continue
                item = {key: int(value) for key, value in re.findall(r'(\w+)=(-?\d+)', line)}
                if begin[0] <= item['start_wall_ns'] and item['end_wall_ns'] <= finish[0]:
                    pauses.append(item['wall_ns'])
                    phase_rows.append(item)
            assert begin[6] >= 0 and finish[6] >= begin[6], 'GC worker CPU unavailable'
            gc_cpu = finish[6] - begin[6]
        else:
            units = {'ns': 1, 'us': 1000, 'µs': 1000, 'μs': 1000, 'ms': 1000000, 's': 1000000000}
            gc_lines = [line for line in lines[markers[0]+1:markers[1]] if ' GC freed ' in line]
            for line in gc_lines:
                match = re.search(r'paused (.+?) total ', line)
                assert match, 'missing stock pause duration'
                for value, unit in re.findall(r'([0-9.]+)(ns|us|µs|μs|ms|s)', match.group(1)):
                    pauses.append(round(float(value) * units[unit]))
            assert len(gc_lines) == expected_count, ('GC count/log mismatch', len(gc_lines), expected_count)
            gc_cpu = finish[3] - begin[3]
        assert pauses or args.pilot, 'missing timed GC pause evidence'
        assert gc_cpu >= 0 and gc_cpu <= (finish[1] - begin[1]) * 1.01, 'invalid GC CPU share'
        def percentile(q):
            values = sorted(pauses)
            return values[max(0, math.ceil(q * len(values)) - 1)] if values else None
        row.update(status='passed', metrics={
            'wall_seconds': (finish[0] - begin[0]) / 1e9,
            'workload_wall_seconds': end['elapsed_nanos'] / 1e9,
            'process_cpu_seconds': (finish[1] - begin[1]) / 1e9,
            'gc_cpu_seconds': gc_cpu / 1e9,
            'gc_cpu_share': gc_cpu / (finish[1] - begin[1]),
            'gc_count': expected_count, 'pause_count': len(pauses),
            'pause_p50_ns': percentile(.5), 'pause_p99_ns': percentile(.99),
            'pause_max_ns': max(pauses) if pauses else None,
            'peak_rss_kib': finish[2], 'rss_scope': 'process_lifetime_high_water',
            'checksum': end['consumed_checksum'], 'graph_bytes': windows[0]['graph_bytes'],
            'aligned_graph_bytes': windows[0]['aligned_graph_bytes'],
            'pauses_ns': pauses, 'lxr_pause_phases': phase_rows,
        }, endpoint=end, native_window=windows[0])
except BaseException as error:
    row.update(status='failed', error=repr(error))
    failure('native_sample', error)
    raise
finally:
    save(D / 'run.json', row)
print(args.label, row['status'], flush=True)
