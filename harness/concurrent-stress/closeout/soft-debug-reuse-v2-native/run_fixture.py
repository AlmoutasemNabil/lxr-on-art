"""Run and directly check one ungated fixture; retain original stdout/stderr."""
import argparse, datetime, hashlib, json, os, signal, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, '/tools')
import host_art_boot as boot

O = Path('/record'); D = O / 'closeout'
H = Path('/src/out/mmtk-headless-v2/host/linux-x86')
def sha(p):
    value = hashlib.sha256()
    with Path(p).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''): value.update(block)
    return value.hexdigest()
def save(p, row): Path(p).write_text(json.dumps(row, indent=2) + '\n')

def native_stats(path, stress):
    counts = dict(RefCount=0, Initial=0, Final=0, Full=0)
    kind_key = dict(RefCount='RefCount', InitialMark='Initial', FinalMark='Final', Full='Full')
    selected = None
    sanity = []
    sane_cycles = 0
    scopes = {}
    current_scope = None
    overlaps = packets = 0
    libraries = []
    reasons = {}
    for number, line in enumerate(path.open(errors='replace'), 1):
        assert boot.FALLBACK_MESSAGE not in line, 'imageless fallback'
        if line.startswith('LXR_COLLECTOR_LIBRARY '):
            libraries.append(json.loads(line.split(' ', 1)[1])['path'])
        elif line.startswith('LXR_AUDIT '):
            x = json.loads(line.split(' ', 1)[1]); event = x.get('event', '')
            assert not event.startswith('stress_gate_') and event not in ('stress_worker_parked', 'stress_owner_scanned', 'watch_registered'), ('gated test activity', x)
            if event == 'trigger': reasons[x['reason']] = reasons.get(x['reason'], 0) + 1
            if event == 'pause_selected':
                assert selected is None, ('overlapping pause selections', selected, x)
                selected = x; sanity = []
                if stress: assert x['user'] is False, 'explicit collection in free-running stress'
            elif event.startswith('sanity_traversal_'):
                assert selected is not None and x['pause'] == selected['pause'], 'sanity outside selected pause'
                sanity.append(x)
            elif event == 'concurrent_packet':
                packets += 1
                if current_scope is not None: scopes[current_scope]['packet'] = x
        elif line.startswith('LXR_COLLECTION '):
            x = json.loads(line.split(' ', 1)[1])
            assert selected is not None, 'collection completed without selection'
            counts[kind_key[selected['kind']]] += 1
            assert x == counts, ('completion counter discontinuity', x, counts)
            if selected['kind'] in ('Full', 'FinalMark'):
                assert [s['event'] for s in sanity] == ['sanity_traversal_begin', 'sanity_traversal_scanned', 'sanity_traversal_completed'], ('missing cycle sanity', selected)
                metrics = sanity[1]
                assert metrics['visited_objects'] > 0 and metrics['root_slots'] + metrics['root_nodes'] > 0, 'empty sanity'
                sane_cycles += 1
            selected = None
        elif line.startswith('LXR_CONCURRENT '):
            phase, payload = line[len('LXR_CONCURRENT '):].split(' ', 1)
            x = json.loads(payload); key = x['scope_id']
            if phase == 'begin':
                assert key not in scopes
                scopes[key] = {'begin': x}; current_scope = key
            else:
                item = scopes.pop(key); start = item['begin']; packet = item.get('packet', {})
                if (packet.get('mutators_running') and packet.get('scanned', 0) > 0
                        and x['mutator_progress'] > start['mutator_progress']
                        and x['initial_completed'] == start['initial_completed']
                        and x['final_completed'] == start['final_completed']
                        and start['initial_completed'] == start['final_completed'] + 1):
                    overlaps += 1
                current_scope = None
    assert selected is None and not scopes, 'unfinished native pause or concurrent scope at process end'
    assert sane_cycles == counts['Final'] + counts['Full']
    if stress:
        assert counts['RefCount'] > 0 and counts['Final'] > 0 and overlaps > 0, 'no RC/concurrent marking overlap'
    return {'completed_collections': counts, 'nonempty_sanity_cycles': sane_cycles,
            'concurrent_packets': packets, 'packets_overlapping_mutator_progress': overlaps,
            'trigger_reasons': reasons, 'resolved_libraries': libraries}

p = argparse.ArgumentParser()
p.add_argument('label'); p.add_argument('--build', required=True)
p.add_argument('--case', choices=('stress', 'soft'), required=True)
p.add_argument('--profile', choices=('debug', 'release'), required=True)
p.add_argument('--seconds', type=int, required=True); p.add_argument('--seed', type=int, required=True)
p.add_argument('--native-receipt', default='/record/build-receipt.json')
p.add_argument('--collector-profiles')
a = p.parse_args(); out = D / (a.label + '-native'); out.mkdir(); (out / 'code').mkdir()
(out / 'run_fixture.py').write_bytes(Path(__file__).read_bytes())
row = {'status': 'starting', 'case': a.case, 'profile': a.profile, 'seconds_requested': a.seconds,
       'seed': a.seed, 'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
child = None
try:
    native_path = Path(a.native_receipt)
    native = json.loads(native_path.read_text())
    assert native['sanity_enabled'] and native['concurrent_enabled'] and native['lxr_audit']
    for artifact in [*native['artifacts'].values(), native['collector']]:
        assert sha(artifact['path']) == artifact['sha256'], artifact['path']
    java = json.loads((D / a.build / 'receipt.json').read_text())
    assert sha(O / 'dex/classes.dex') == java['dex_sha256']
    collector = dict(native['collector'], wrapper=None)
    if a.collector_profiles:
        profile_path = Path(a.collector_profiles) / a.profile / 'receipt.json'
        collector = json.loads(profile_path.read_text())
        assert collector['profile'] == a.profile and collector['sanity_enabled']
        assert sha(collector['path']) == collector['sha256']
        assert sha(collector['wrapper']) == collector['wrapper_sha256']
        assert collector['base_native_receipt_sha256'] == sha(native_path)
        row['collector_receipt'] = str(profile_path)
        row['collector_receipt_sha256'] = sha(profile_path)
    elif a.profile == 'debug':
        collector = json.loads((O / 'collector-profiles-stress-v7/debug/receipt.json').read_text())
        assert sha(collector['path']) == collector['sha256']
        assert sha(collector['wrapper']) == collector['wrapper_sha256']
        assert collector['base_native_receipt_sha256'] == native.get('baseline_native_receipt_sha256', sha(native_path))
        assert collector['source_manifest_sha256'] == native['rust_source_manifest_sha256']
    config = boot.boot_configuration(H, 64)
    jni = H / 'lib64' / ('libart_headless_smoked.so' if a.profile == 'debug' else 'libart_headless_smoke.so')
    argv = ['bash', str(H / 'bin/art'), '--64', '--no-compile']
    if a.profile == 'debug': argv += ['--debug']
    if collector.get('wrapper'): argv += ['--invoke-with', collector['wrapper']]
    argv += config['runtime_flags'] + ['-Xint', '-Xusejit:true' if a.case == 'stress' else '-Xusejit:false', '-Xjitthreshold:65535', '-Xgc:MS',
             '-XX:BackgroundGC=MS', '-Xms64m', '-Xmx64m', '-XX:MMTkHostTrial', '-cp', str(O / 'dex/classes.dex')]
    minimum = 7200 if a.profile == 'debug' else 28800
    argv += ['FreeRunningStress', str(jni), str(a.seconds), str(a.seed), str(out / 'code'),
             a.profile if a.seconds >= minimum else 'pilot'] if a.case == 'stress' else ['SoftBeforeOom', str(jni)]
    env = {k: v for k, v in os.environ.items() if not k.startswith(('MMTK_', 'ART_ARC_', 'ART_LXR_')) and k not in
           ('JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS', 'ANDROID_DATA', 'ART_TEST_DATA', 'LD_PRELOAD', 'LD_AUDIT', 'LD_LIBRARY_PATH')}
    env.update(ANDROID_HOST_OUT=str(H), ANDROID_BUILD_TOP='/src', ANDROID_LOG_TAGS='*:w', LC_ALL='C',
               ART_ARC_PROCESS_GUARD='fork-token', ART_LXR_COLLECTION_LOG='1', ART_LXR_CONCURRENT_AUDIT='1',
               ART_LXR_AUDIT_MUTATION='none')
    if a.case == 'stress':
        env.update(ART_ARC_COMPILED_OWNERSHIP='optimized', ART_ARC_COMPILED_FAST_LOG='1', ART_ARC_COMPILED_DEX_CHECKSUM=str(java['dex_checksum']))
    row.update(argv=argv, environment={k:v for k,v in env.items() if k.startswith(('ART_', 'MMTK_'))},
               collector_sha256=collector['sha256'], native_receipt_sha256=sha(native_path), native_receipt=str(native_path),
               dex_sha256=java['dex_sha256'], runner_sha256=sha(__file__))
    save(out / 'run.json', row)
    with (out / 'stdout.jsonl').open('x') as stdout, (out / 'stderr.log').open('x') as stderr:
        child = subprocess.Popen(argv, cwd=out, env=env, stdout=stdout, stderr=stderr, start_new_session=True)
        started = last_progress = time.monotonic(); last_size = 0
        row.update(status='running', pid=child.pid); save(out / 'run.json', row)
        while child.poll() is None:
            time.sleep(5)
            now = time.monotonic(); size = (out / 'stdout.jsonl').stat().st_size
            if size != last_size: last_progress = now; last_size = size
            assert now - last_progress < 300, 'fixture stdout progress stalled for 300 seconds'
            assert now - started < a.seconds + 300 if a.case == 'stress' else now - started < 300, 'fixture timeout'
        row.update(exit_code=child.returncode, process_elapsed_seconds=time.monotonic()-started)
    assert child.returncode == 0, ('native fixture exited', child.returncode)
    outputs = [json.loads(line) for line in (out / 'stdout.jsonl').read_text().splitlines() if line.strip()]
    assert outputs[-1].get('event') == 'fixture_result' and outputs[-1]['status'] == 'passed', 'missing fixture success'
    stats = native_stats(out / 'stderr.log', a.case == 'stress')
    assert stats['resolved_libraries'] == [collector['path']], 'wrong collector profile'
    if a.case == 'stress':
        # Java verifies duration, per-worker mutations and compiled execution.
        end = [x for x in outputs if x.get('event') == 'free_running_endpoint']
        assert len(end) == 1, 'missing duration endpoint'
        assert end[0]['elapsed_ns'] >= a.seconds * 1_000_000_000, 'short stress execution'
    else:
        end = [x for x in outputs if x.get('event') == 'soft_oom_endpoint']
        assert len(end) == 1 and end[0]['caught'] and end[0]['uncleared_at_first_oom'] == 0, 'soft-before-OOM failed'
    row.update(status='passed', native=stats, endpoint=end[0],
               files={name: sha(out / name) for name in ('stdout.jsonl', 'stderr.log')})
except BaseException as error:
    row.update(status='failed', error=repr(error))
    if child and child.poll() is None:
        os.killpg(child.pid, signal.SIGTERM)
        try: child.wait(timeout=10)
        except subprocess.TimeoutExpired: os.killpg(child.pid, signal.SIGKILL); child.wait()
    with (O / 'failures.jsonl').open('a') as ledger:
        ledger.write(json.dumps({'id': 'CLOSEOUT-NATIVE-' + a.label, 'category': 'ungated_stress' if a.case == 'stress' else 'soft_before_oom',
            'status': 'open', 'seed': a.seed, 'profile': a.profile, 'run': 'closeout/' + out.name,
            'summary': repr(error), 'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}) + '\n')
    raise
finally:
    row['ended_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat(); save(out / 'run.json', row)
print(json.dumps(row), flush=True)
