"""Run pinned interpreter regressions on the selected stock and LXR heaps.

Invoke inside the prepared Android build container only after current build
receipts are approved. This script does not build or activate a collector.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, '/tools')
import host_art_boot as boot

O = Path('/record')
H = Path('/src/out/mmtk-headless-v2/host/linux-x86')
I = O / 'regression-inputs'
R = O / (sys.argv[1] if len(sys.argv)>1 else 'regression')
MAIN = I / 'interpreter-main.dex'
PAYLOAD = I / 'payload.dex'
CONCURRENT = I / 'concurrency.dex'
MODES = ('stock', 'headless')
VARIANTS = ('release', 'debug')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def file_record(path):
    path = Path(path).resolve(strict=True)
    return {'path': str(path), 'sha256': sha(path)}


def load_json(path):
    return json.loads(Path(path).read_text())


def verify_input_manifest():
    manifest = load_json(I / 'manifest.json')
    if manifest.get('schema') != 1:
        raise ValueError('unsupported copied-input manifest')
    for item in manifest['inputs']:
        copied = I / item['name']
        if sha(copied) != item['sha256'] or item['copied_sha256'] != item['sha256']:
            raise ValueError('copied fixture input changed: ' + item['name'])
    return manifest


def verify_builds():
    receipt_path = O / 'build-receipt.json'
    receipt = load_json(receipt_path)
    if not isinstance(receipt.get('tree'), str) or not receipt['tree']:
        raise ValueError('current native build tree is missing')
    artifacts = receipt.get('artifacts')
    if not isinstance(artifacts, dict) or not artifacts:
        raise ValueError('current native artifact map is missing')
    for path, item in artifacts.items():
        if item.get('path') != path or sha(path) != item.get('sha256'):
            raise ValueError('current native artifact hash mismatch: ' + path)
    collector = receipt.get('collector')
    if not collector or sha(collector['path']) != collector['sha256']:
        raise ValueError('current collector artifact hash mismatch')
    launchers = {name: file_record(H / 'bin' / name) for name in ('art', 'dalvikvm64')}
    builds = {}
    for variant in VARIANTS:
        suffix = 'd' if variant == 'debug' else ''
        runtime_path = str(H / 'lib64' / f'libart{suffix}.so')
        jni_path = str(H / 'lib64' / f'libart_headless_smoke{suffix}.so')
        runtime, jni = artifacts.get(runtime_path), artifacts.get(jni_path)
        if runtime is None or jni is None:
            raise ValueError('build receipt omits selected ' + variant + ' runtime/JNI')
        builds[variant] = {'receipt': receipt, 'receipt_file': file_record(receipt_path),
                           'runtime': runtime, 'jni': jni, 'collector': collector,
                           'tree': receipt['tree'], 'launchers': launchers}
    return builds


def command(variant, mode, main, classpath, args, build):
    jni = Path(build['jni']['path'])
    jni_name = jni.stem.removeprefix('lib')
    return ['bash', str(H / 'bin/art'), '--64', '--no-compile',
            *(('--debug',) if variant == 'debug' else ()), *BOOT['runtime_flags'],
            '-Xint', '-Xusejit:false', '-Xgc:MS', '-XX:BackgroundGC=MS', '-Xms64m', '-Xmx64m',
            *(('-XX:MMTkHostTrial',) if mode == 'headless' else ()),
            f'-Djava.library.path={jni.parent}', f'-Dart.headless.smoke.library={jni_name}',
            '-cp', classpath, main, *args]


def validate_semantics(text, mode, run_id):
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if len(rows) != 3:
        raise ValueError('semantics fixture must emit activation, semantics, counters')
    activation, semantic, counters = rows
    if activation.get('event') != 'activation' or activation.get('collector') != mode or activation.get('run_id') != run_id:
        raise ValueError('semantics activation mismatch')
    if semantic != {'schema': 1, 'suite': 'arc-java-semantics', 'passed': 8, 'vm': 'Dalvik'}:
        raise ValueError('eight Java semantics cases did not pass')
    if counters.get('event') != 'collector_counters' or counters.get('collector') != mode or counters.get('run_id') != run_id:
        raise ValueError('semantics collector counters mismatch')
    if counters.get('scope') != 'whole_workload_call' or counters.get('pause_comparison') != 'incomplete_stock_metric_unavailable':
        raise ValueError('unexpected semantics counter scope')
    before, after, reclaimed = [counters[k] for k in ('snapshot_before', 'snapshot_after', 'snapshot_after_reclaim')]
    if not (before[4] <= after[4] < reclaimed[4] <= counters['reclaim_collection_return']):
        raise ValueError('semantics actual collection counters did not advance')
    return {'status': 'passed', 'cases': semantic['passed'], 'collector': mode,
            'collections_before': before[4], 'collections_after': reclaimed[4]}


def validate_concurrency(text, mode):
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) != 1:
        raise ValueError('expected exactly one concurrency suite record')
    row = json.loads(lines[0])
    expected = {'schema': 1, 'suite': 'headless-concurrent-smoke', 'status': 'passed',
                'collector': mode, 'waves': 3, 'threads_joined': 9, 'mutation_rounds': 6,
                'scope': 'correctness_only_no_timing_measurement'}
    for key, value in expected.items():
        if type(row.get(key)) is not type(value) or row[key] != value:
            raise ValueError('concurrency receipt mismatch: ' + key)
    numeric = ('collections_before', 'collections_after', 'native_gc_requests', 'scalar_writes',
               'volatile_writes', 'owned_cas_success', 'shared_cas_success', 'shared_cas_failure',
               'expected_cas_failure', 'arraycopies', 'retired_markers')
    if set(row) != set(expected) | set(numeric) or any(type(row[k]) is not int or row[k] < 0 for k in numeric):
        raise ValueError('invalid concurrency count set')
    writes = row['scalar_writes']
    if not 18 <= writes <= 3 * 3 * 2 * 4096:
        raise ValueError('concurrency writes outside fixture bounds')
    if any(row[k] != writes for k in ('volatile_writes', 'owned_cas_success', 'expected_cas_failure', 'arraycopies')):
        raise ValueError('incomplete concurrency mutation coverage')
    if row['shared_cas_success'] < 1 or row['shared_cas_success'] + row['shared_cas_failure'] != writes:
        raise ValueError('shared CAS outcomes incomplete')
    if not 13 <= row['native_gc_requests'] <= 106 or row['collections_after'] - row['collections_before'] < row['native_gc_requests']:
        raise ValueError('actual collections did not cover explicit requests')
    if not 15 <= row['retired_markers'] <= 36:
        raise ValueError('graph reclamation coverage incomplete')
    return row


def run_one(variant, mode, suite, build, command_argv, env, validator):
    name = f'{variant}-{mode}-{suite}'
    out = R / name
    out.mkdir()
    record = {'schema': 1, 'status': 'running', 'variant': variant, 'mode': mode,
              'suite': suite, 'argv': command_argv, 'started_ns': time.time_ns(),
              'boot_configuration': BOOT, 'dex': DEXES,
              'build_receipt': build['receipt_file'],
              'environment': {k: env.get(k) for k in ('ANDROID_HOST_OUT', 'ANDROID_BUILD_TOP',
                  'ANDROID_LOG_TAGS', 'LC_ALL', 'ART_ARC_PROCESS_GUARD', 'ART_LXR_COLLECTION_LOG', 'ART_LXR_TEST_INTERLEAVE_RC')},
              'interpreter': {'flags': ['-Xint', '-Xusejit:false', '-Xgc:MS', '-XX:BackgroundGC=MS'],
                              'compiled_env_cleared': True}}
    write_json(out / 'command.json', record)
    started = time.time_ns()
    try:
        with (out / 'stdout.jsonl').open('w') as stdout, (out / 'stderr.log').open('w') as stderr:
            proc = subprocess.run(command_argv, cwd=out, env=env, stdout=stdout,
                                  stderr=stderr, timeout=300)
        record['exit_code'] = proc.returncode
        if proc.returncode != 0:
            raise RuntimeError('ART exited ' + str(proc.returncode))
        stderr_text = (out / 'stderr.log').read_text(errors='replace')
        boot.reject_imageless_fallback(stderr_text)
        kinds=[json.loads(line.split('LXR_COLLECTION ',1)[1]) for line in stderr_text.splitlines() if line.startswith('LXR_COLLECTION ')]
        if mode=='headless':
            if not kinds: raise ValueError('missing actual collection kinds')
            record['collection_counts']=kinds[-1]
            if env.get('ART_LXR_TEST_INTERLEAVE_RC')=='1' and kinds[-1]['RefCount']==0: raise ValueError('interleaved regression saw no RC pause')
        summary = validator((out / 'stdout.jsonl').read_text(), mode)
        record.update(status='passed', validation=summary)
    except BaseException as error:
        record.update(status='failed', error=str(error))
        raise
    finally:
        record['ended_ns'] = time.time_ns()
        record['elapsed_ns'] = record['ended_ns'] - started
        record['raw_logs'] = {name: file_record(out / name) for name in ('stdout.jsonl', 'stderr.log')}
        write_json(out / 'process.json', record)
    return record


def main():
    global BOOT, DEXES
    if R.exists():
        raise FileExistsError('regression output already exists')
    manifest = verify_input_manifest()
    builds = verify_builds()
    DEXES = {}
    for name in ('interpreter-main.dex', 'payload.dex', 'concurrency.dex'):
        item = next(x for x in manifest['inputs'] if x['name'] == name)
        DEXES[name] = {'path': str(I / name), 'sha256': item['sha256']}
    BOOT = boot.boot_configuration(H, 64)
    R.mkdir()
    interleave=os.environ.get('ART_LXR_TEST_INTERLEAVE_RC','0')
    assert interleave in ('0','1')
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('ART_ARC_COMPILED_', 'MMTK_', 'ART_LXR_')) and k not in
           ('JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS', 'ANDROID_DATA',
            'ART_TEST_DATA', 'LD_PRELOAD', 'LD_AUDIT', 'LD_LIBRARY_PATH')}
    for key in list(env):
        if key.startswith('ART_ARC_'):
            env.pop(key)
    env.update(ANDROID_HOST_OUT=str(H), ANDROID_BUILD_TOP='/src', ANDROID_LOG_TAGS='*:w',
               LC_ALL='C', ART_ARC_PROCESS_GUARD='fork-token', ART_LXR_COLLECTION_LOG='1', ART_LXR_TEST_INTERLEAVE_RC=interleave)
    write_json(R / 'prepared.json', {'schema': 1, 'status': 'prepared_not_run',
        'scope': '12 interpreter correctness processes; release/debug x stock/MS/LXR x reference/semantics/concurrency',
        'boot_configuration': BOOT, 'dex_inputs': DEXES, 'copied_input_manifest': file_record(I / 'manifest.json'),
        'native_tree': builds['release']['tree'], 'launchers': builds['release']['launchers'],
        'environment': {k: env[k] for k in ('ANDROID_HOST_OUT', 'ANDROID_BUILD_TOP', 'ANDROID_LOG_TAGS', 'LC_ALL', 'ART_ARC_PROCESS_GUARD', 'ART_LXR_COLLECTION_LOG', 'ART_LXR_TEST_INTERLEAVE_RC')},
        'compiled_environment': 'ART_ARC_COMPILED_* removed; MMTK_* and ART_ARC_* cleared except process guard',
        'build_receipts': {v: builds[v]['receipt_file'] for v in VARIANTS},
        'art_processes_launched': 0})
    verify_spec = importlib.util.spec_from_file_location('reference_verify', I / 'reference_verify.py')
    verifier = importlib.util.module_from_spec(verify_spec)
    verify_spec.loader.exec_module(verifier)
    runs = []
    commands = []
    for variant in VARIANTS:
        build = builds[variant]
        for mode in MODES:
            ref = command(variant, mode, 'HeadlessReferenceSmoke',
                str(MAIN), [mode, str(PAYLOAD)], build)
            sem = command(variant, mode, 'HeadlessBench', str(MAIN),
                [mode, 'semantics', '0', '1', '1', 'regression_' + variant + '_' + mode], build)
            conc = command(variant, mode, 'HeadlessConcurrentSmoke',
                str(MAIN) + ':' + str(CONCURRENT), [mode], build)
            commands.extend([ref, sem, conc])
            write_json(R / 'commands.json', {'schema': 1, 'commands': commands})
            run = run_one(variant, mode, 'reference', build, ref, env,
                lambda text, m: verifier.validate(text, m))
            runs.append(run)
            run = run_one(variant, mode, 'semantics', build, sem, env,
                lambda text, m, rid='regression_' + variant + '_' + mode: validate_semantics(text, m, rid))
            runs.append(run)
            run = run_one(variant, mode, 'concurrency', build, conc, env,
                lambda text, m: validate_concurrency(text, m))
            runs.append(run)
    for variant in VARIANTS:
        build = builds[variant]
        for item in (build['runtime'], build['jni'], build['collector']):
            if sha(item['path']) != item['sha256']:
                raise ValueError('build input changed during run: ' + item['path'])
    for item in builds['release']['receipt']['artifacts'].values():
        if sha(item['path']) != item['sha256']:
            raise ValueError('listed native artifact changed during run: ' + item['path'])
    for item in builds['release']['launchers'].values():
        if sha(item['path']) != item['sha256']:
            raise ValueError('launcher changed during regression run: ' + item['path'])
    for name, item in DEXES.items():
        if sha(item['path']) != item['sha256']:
            raise ValueError('copied fixture DEX changed during run: ' + name)
    verify_input_manifest()
    if boot.boot_configuration(H, 64) != BOOT:
        raise ValueError('boot configuration changed during regression run')
    write_json(R / 'summary.json', {'schema': 1, 'status': 'passed_all_regressions',
        'scope': 'release/debug x stock/MS/LXR; interpreter only; no performance claim',
        'process_count': len(runs), 'dex_inputs': DEXES,
        'native_tree': builds['release']['tree'], 'launchers': builds['release']['launchers'],
        'build_receipts': {v: builds[v]['receipt_file'] for v in VARIANTS},
        'boot_configuration': BOOT,
        'results': [{'variant': r['variant'], 'mode': r['mode'], 'suite': r['suite'],
                     'status': r['status'], 'validation': r['validation'],
                     'process': file_record(R / f"{r['variant']}-{r['mode']}-{r['suite']}" / 'process.json')}
                    for r in runs]} )


if __name__ == '__main__':
    main()
