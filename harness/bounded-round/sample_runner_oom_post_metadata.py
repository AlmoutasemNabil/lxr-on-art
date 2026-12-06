"""One post-metadata cache OOM diagnosis; never a performance/optimization run."""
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
import fcntl
import shutil
import tempfile

from pooled_container import inspect_owned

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
parser.add_argument('--container', required=True)
parser.add_argument('--pool-token', required=True)
args = parser.parse_args()
assert re.fullmatch(r'[A-Za-z0-9_.-]+', args.label), 'simple result label required'
assert re.fullmatch(r'[a-f0-9]{32}', args.pool_token), 'pool token must be a UUID hex token'
assert args.collector == 'LXR' and not args.detail and not args.calibrate and not args.pilot, 'Post-metadata cache diagnosis only'
assert args.workload == 'cache' and args.seed == 579556872186 and args.live == 32768 and args.payload == 64
assert args.iterations == 1000000 and args.warmup == 100000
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
assert heap_kib * 1024 == 8634368
assert context['diagnostic_scope'] == 'post-metadata cache OOM diagnosis; never performance or optimization'
assert context['expected_metadata_change_applied'] is True
selected = context['collectors'][args.collector]
timeout = 600 if args.calibrate else 1200

if not args.inner:
    record = P / (args.label + '-launch.json')
    assert not record.exists()
    assert not (P / 'runs' / args.label).exists(), 'Preserve prior first-attempt evidence'
    info = inspect_owned(args.container, args.pool_token, args.collector)
    assert info['State']['Running'] and info['Config']['Image'] == context['image']
    assert info['HostConfig']['CpusetCpus'] == '0,1'
    assert info['HostConfig']['Memory'] == info['HostConfig']['MemorySwap'] == 4 * 1024**3
    inner = ['python3', '-u', '/measurement/sample_runner_oom_post_metadata.py', '--inner',
             '--context', '/measurement/' + Path(args.context).name,
             '--container', args.container, '--pool-token', args.pool_token]
    for key in ('label', 'collector', 'workload', 'heap_mib', 'live', 'payload',
                'iterations', 'warmup', 'seed'):
        inner += ['--' + key.replace('_', '-'), str(getattr(args, key))]
    for flag in ('calibrate', 'pilot', 'detail'):
        if getattr(args, flag):
            inner.append('--' + flag)
    argv = ['docker', 'exec', args.container, 'timeout', '--kill-after=10s',
            str(timeout + 60) + 's', *inner]
    row = {'status': 'running', 'argv': argv, 'container_id': info['Id'],
           'container_name': args.container, 'pool_token': args.pool_token,
           'process_scope': 'fresh Python interpreter and fresh ART process per sample; persistent collector container',
           'runner_sha256': sha(__file__), 'layout_sha256': sha(P / 'pooled_container.py'),
           'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    save(record, row)
    # Shared by both collector containers: reject a second active sample, do not queue it.
    with (P / ('pool-' + args.pool_token + '.lock')).open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with (P / (args.label + '-launch.log')).open('x') as log:
                result = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=timeout + 180)
            row['exit_code'] = result.returncode
            assert result.returncode == 0, 'pooled process sample failed; inspect raw logs'
            row['status'] = 'passed'
        except BaseException as error:
            row.update(status='failed', error=repr(error))
            failure('sample_launch', error)
            raise
        finally:
            save(record, row)
    print(args.label, row['status'], flush=True)
    sys.exit(0)

sys.path.insert(0, '/tools')
import host_art_boot as boot
H = Path(selected['output_container']) / 'host/linux-x86'
D = P / 'runs' / args.label
D.mkdir(parents=True, exist_ok=False)
row = {'status': 'starting', 'configuration': vars(args), 'scope': 'diagnostic_post_metadata_cache_oom_not_measurement',
       'metadata_change_applied': True, 'capacity_classifier_sha256': sha(P / 'capacity_failure.py'),
       'process_scope': 'fresh Python interpreter and fresh ART process; persistent collector container',
       'container_name': args.container, 'pool_token': args.pool_token, 'python_pid': os.getpid(),
       'layout_sha256': sha(P / 'pooled_container.py'),
       'validation_origin_sha256': sha(P / 'sample_runner.py'),
       'compiled_workload': False, 'diagnostic_attribution': False, 'diagnostic_oom': True, 'runner_sha256': sha(__file__), 'context_sha256': sha(args.context)}
save(D / 'run.json', row)
android_data = None
try:
    configuration = boot.boot_configuration(H, 64)
    build = P / context['benchmark']
    fixture = json.loads((build / 'receipt.json').read_text())
    assert fixture['status'] == 'built' and sha(build / 'dex/classes.dex') == fixture['dex_sha256']
    helper = P / selected['metrics_library']
    assert helper.is_file()
    assert sha(helper) == context['expected_helper_sha256'], 'Current helper differs from failed minimum probe'
    assert fixture['dex_sha256'] == context['expected_dex_sha256'], 'Immutable benchmark differs from failed minimum probe'
    argv = ['bash', str(H / 'bin/art'), '--64', '--no-compile']
    if args.collector == 'LXR':
        collector = json.loads((P / selected['collector_receipt']).read_text())
        assert collector['sanity_enabled'] is True and collector['oom_diagnostics_compiled'] is True
        assert collector.get('audit_enabled') is True and collector['metadata_change_applied'] is True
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
    android_data = tempfile.mkdtemp(prefix='signal-' + args.label + '-', dir='/tmp')
    env['ANDROID_DATA'] = android_data
    row['android_data'] = android_data
    env.update(ANDROID_HOST_OUT=str(H), ANDROID_BUILD_TOP='/src', ANDROID_LOG_TAGS='*:i', LC_ALL='C')
    if args.collector == 'LXR':
        env.update(ART_ARC_PROCESS_GUARD='fork-token', ART_LXR_CONCURRENT_AUDIT='1',
                   ART_LXR_COLLECTION_LOG='1', ART_LXR_AUDIT_MUTATION='none', LXR_MEASUREMENT_METRICS='1')
    env.update(LXR_OOM_DIAGNOSTICS='1', MMTK_COUNT_LIVE_BYTES_IN_GC='true')
    row['diagnostic_environment'] = {key: env[key] for key in ['LXR_OOM_DIAGNOSTICS', 'MMTK_COUNT_LIVE_BYTES_IN_GC', 'ART_LXR_CONCURRENT_AUDIT', 'ART_LXR_COLLECTION_LOG']}
    if args.detail:
        assert args.collector == 'LXR'
        env['LXR_MEASUREMENT_DETAIL'] = '1'
    row.update(status='running', argv=argv, helper_sha256=sha(helper),
               dex_sha256=fixture['dex_sha256'], boot=configuration)
    save(D / 'run.json', row)
    started = time.monotonic()
    with (D / 'stdout.jsonl').open('x') as stdout, (D / 'stderr.log').open('x') as stderr:
        proc = subprocess.run(argv, env=env, cwd=D, stdout=stdout, stderr=stderr, timeout=timeout)
    row.update(exit_code=proc.returncode, whole_process_wall_seconds=time.monotonic() - started)
    error_text = (D / 'stderr.log').read_text()
    boot.reject_imageless_fallback(error_text)
    assert 'Using CollectorTypeMS GC.' in error_text
    resolved = [json.loads(line.removeprefix('LXR_COLLECTOR_LIBRARY '))
                for line in error_text.splitlines() if line.startswith('LXR_COLLECTOR_LIBRARY ')]
    row['resolved_collector_libraries'] = resolved
    assert not resolved or resolved == [{'path': collector['path']}], ('Wrong audit collector DSO', resolved, collector['path'])
    mapped_collectors = set()
    for line in error_text.splitlines():
        if not line.startswith('LXR_OOM_EXEC_MAP '):
            continue
        fields = line.partition(' mapping=')[2].split(None, 5)
        if len(fields) == 6 and 'x' in fields[1] and 'libmmtk_art_headless_host.so' in fields[5]:
            mapped_collectors.add(fields[5])
    row['mapped_collector_libraries'] = sorted(mapped_collectors)
    if proc.returncode != 0:
        assert mapped_collectors == {collector['path']}, ('Wrong mapped diagnostic collector DSO', mapped_collectors, collector['path'])
        row['collector_path_proof'] = 'unique executable collector mapping from OOM capture'
    else:
        assert resolved == [{'path': collector['path']}], 'Successful non-OOM run requires independent loader proof'
        row['collector_path_proof'] = 'fixture collector library audit row'
    output = [json.loads(line) for line in (D / 'stdout.jsonl').read_text().splitlines() if line.strip()]
    setup = [event for event in output if event.get('event') == 'setup']
    row['setup'] = setup[0] if len(setup) == 1 else None
    if proc.returncode != 0:
        # Classify only after actual per-run ANDROID_DATA cleanup succeeds.
        # The shared classifier permits exact known GC records interleaved into
        # the uncaught main-thread OOM header and rejects fatal/crash/mmap cases.
        try:
            shutil.rmtree(android_data)
        except BaseException as cleanup_error:
            row.update(android_data_cleaned=False, cleanup_error=repr(cleanup_error))
            raise
        android_data = None
        row['android_data_cleaned'] = True
        from capacity_failure import classify_java_oom
        candidate = dict(row, status='failed')
        assert classify_java_oom(candidate, error_text), 'Unexpected diagnostic process failure'
        row['capacity_failure_proof'] = 'shared classifier; raw ART exit1 after successful ANDROID_DATA cleanup'
        assert len(setup) == 1 and setup[0].get('logging_preallocated') is True
        subprocess.run([sys.executable, str(P / 'validate_oom_evidence.py'), str(D / 'stderr.log'),
                        '--output', str(D / 'oom-evidence.json')], check=True)
        row.update(status='captured_oom', evidence_path=str(D / 'oom-evidence.json'),
                   exact_failure_site_requires_evidence_review=True)
        with (P / 'failures.jsonl').open('a') as ledger:
            ledger.write(json.dumps({'id': args.label, 'category': 'post_metadata_cache_capacity_diagnostic',
                'status': 'diagnosed', 'heap_bytes': heap_kib * 1024, 'workload': args.workload,
                'seed': args.seed, 'collector_sha256': row['collector_sha256'],
                'run': str(D / 'run.json'), 'evidence': row['evidence_path']}) + '\n')
    else:
        ends = [event for event in output if event.get('event') == 'end']
        assert len(ends) == 1 and ends[0]['operations'] == args.iterations
        row.update(status='completed_without_oom', endpoint=ends[0],
                   oom_evidence_available=False)
except BaseException as error:
    row.update(status='failed', error=repr(error))
    failure('native_sample', error)
    raise
finally:
    try:
        if android_data is not None:
            shutil.rmtree(android_data)
            row['android_data_cleaned'] = True
    except BaseException as cleanup_error:
        row.update(status='failed', android_data_cleaned=False, cleanup_error=repr(cleanup_error))
        failure('android_data_cleanup', cleanup_error)
        raise
    finally:
        save(D / 'run.json', row)
print(args.label, row['status'], flush=True)
