"""Bounded empirical completion search. Does not alter the fixed 2x/4x campaign."""
import datetime
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys
import time
import uuid

from pooled_container import create_command, inspect_owned

P = Path(__file__).resolve().parent
B = P.parent / 'lxr-exploratory-20261120'
STATE = P / 'minimum-heap-sweep-state.json'
BASIS = 1054


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    assert not STATE.exists(), 'Preserve existing attempt; no automatic restart'
    context_path = P / 'runtime-context-candidate.json'
    context = json.loads(context_path.read_text())
    original = json.loads((B / 'campaign-v4/manifest.json').read_text())
    seeds = {s['replicate']: s['seed'] for s in original['samples'] if s['replicate'] < 3}
    assert len(seeds) == 3 and original['live_basis_bytes'] == BASIS * 4096
    sources = {name: sha(P / name) for name in (
        'run_minimum_heap_sweep.py', 'sample_runner_pooled_v4.py',
        'sample_runner.py', 'pooled_container.py', 'runtime-context-candidate.json')}
    token = uuid.uuid4().hex
    name = 'lxr-minheap-' + token
    start = time.monotonic()
    state = dict(status='running', started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 basis_bytes=BASIS * 4096, quantum_bytes=4096, seeds=seeds,
                 source_sha256=sources, container=name, pool_token=token, probes=[], results={},
                 limits={'hours': 6, 'distinct_caps_per_workload': 24, 'maximum_heap_ratio': 16},
                 scope='Minimum tested 3/3-completing cap; empirical, not a mathematical minimum')

    def save():
        state['elapsed_seconds'] = time.monotonic() - start
        tmp = STATE.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, indent=2) + '\n')
        tmp.replace(STATE)

    def verify():
        assert time.monotonic() - start < 6 * 3600, 'Six-hour search bound reached'
        for path, digest in sources.items():
            assert sha(P / path) == digest, 'Frozen sweep source changed: ' + path
        active = subprocess.check_output(['docker', 'ps', '--format', '{{.Names}}'], text=True, timeout=30).splitlines()
        assert active == [name], ('Unexpected parallel runtime/build', active)
        assert inspect_owned(name, token, 'LXR')['State']['Running']

    def probe(workload, pages):
        found = [p for p in state['probes'] if p['workload'] == workload and p['pages'] == pages]
        if found:
            return found[0]['passes'] == 3
        count = sum(p['workload'] == workload for p in state['probes'])
        assert count < 24, '24-cap search bound reached'
        result = dict(workload=workload, pages=pages, heap_bytes=pages * 4096,
                      heap_ratio=pages / BASIS, status='running', runs=[], passes=0)
        state['probes'].append(result)
        save()
        for replicate, seed in sorted(seeds.items()):
            verify()
            label = f'minheap-{workload}-p{pages}-r{replicate}'
            command = [sys.executable, str(P / 'sample_runner_pooled_v4.py'),
                       '--context', str(context_path), '--container', name, '--pool-token', token,
                       '--label', label, '--collector', 'LXR', '--workload', workload,
                       '--heap-mib', str(pages / 256), '--seed', str(seed),
                       '--live', str(original['live_nodes']), '--payload', str(original['payload_bytes']),
                       '--iterations', str(original['timed_operations']), '--warmup', str(original['warmup_operations']),
                       '--pilot']  # Completion search only; a large upper bracket may need no timed GC.
            remaining = 6 * 3600 - (time.monotonic() - start)
            assert remaining > 0, 'Six-hour search bound reached'
            process = subprocess.run(command, timeout=remaining)
            run_path = P / 'runs' / label / 'run.json'
            run = json.loads(run_path.read_text()) if run_path.exists() else {}
            log_path = run_path.parent / 'stderr.log'
            raw = log_path.read_text(errors='replace') if log_path.exists() else ''
            passed = process.returncode == 0 and run.get('status') == 'passed'
            fatal = re.search(r'SIG(?:SEGV|ABRT|BUS|ILL)|Fatal signal|Abort message|Check failed:|'
                              r'panicked at|AddressSanitizer|UndefinedBehaviorSanitizer|error=mmap', raw)
            oom = (process.returncode == 1 and run.get('status') == 'failed'
                   and 'Exception in thread "main" java.lang.OutOfMemoryError' in raw
                   and run.get('exit_code') == 1 and fatal is None
                   and run.get('android_data_cleaned') is True and not run.get('cleanup_error'))
            result['runs'].append(dict(label=label, seed=seed, passed=passed, oom=oom,
                                       process_exit=process.returncode, raw_run=str(run_path)))
            if passed:
                # Independent collector's accepted result has the same work and seed.
                ref = next(s for s in original['samples'] if s['collector'] == 'MS'
                           and s['heap_ratio'] == 4 and s['workload'] == workload
                           and s['replicate'] == replicate)
                baseline = json.loads((B / 'runs' / ref['label'] / 'run.json').read_text())
                assert baseline['status'] == 'passed'
                assert run['metrics']['checksum'] == baseline['metrics']['checksum'], 'Endpoint checksum regression'
                result['passes'] += 1
            elif oom:
                with (P / 'failures.jsonl').open('a') as ledger:
                    ledger.write(json.dumps(dict(category='minimum_heap_capacity', status='observed',
                        label=label, seed=seed, heap_bytes=pages * 4096, heap_ratio=pages / BASIS,
                        run=str(run_path), collector_sha256=run.get('collector_sha256'))) + '\n')
            save()
            assert passed or oom, 'Unexpected failure; not classified as capacity'
        result['status'] = 'complete'
        save()
        print(json.dumps(result), flush=True)
        return result['passes'] == 3

    save()
    try:
        assert not subprocess.check_output(['docker', 'ps', '-q'], text=True, timeout=30).strip()
        command = create_command(context, 'LXR', P, name, token)
        state['container_argv'] = command
        save()
        result = subprocess.run(command, text=True, capture_output=True, timeout=180)
        state['creation'] = dict(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
        assert result.returncode == 0, 'Sweep container creation failed'
        # Original 2x comes first for every workload; preserve the gate definition.
        two_x = {w: probe(w, 2 * BASIS) for w in ('churn', 'list', 'cache')}
        for workload in ('churn', 'list', 'cache'):
            low, high = BASIS, 2 * BASIS
            if not two_x[workload]:
                low, high = 2 * BASIS, 4 * BASIS
                while not probe(workload, high) and high < 16 * BASIS:
                    low, high = high, high * 2
                if not probe(workload, high):
                    state['results'][workload] = dict(status='no_passing_tested_cap_at_or_below_16x', upper_tested_bytes=high * 4096)
                    save()
                    continue
            elif probe(workload, low):
                high = low
                while high > BASIS // 2:
                    low = max(BASIS // 2, high - BASIS // 4)
                    if not probe(workload, low):
                        break
                    high = low
                if high == BASIS // 2:
                    state['results'][workload] = dict(status='lower_search_bound_passed',
                        minimum_tested_bytes=high * 4096, minimum_tested_ratio=high / BASIS,
                        no_failed_lower_bound=True)
                    save()
                    continue
            while high - low > 1:
                middle = (high + low) // 2
                if probe(workload, middle):
                    high = middle
                else:
                    low = middle
            passing = [p['pages'] for p in state['probes'] if p['workload'] == workload and p['passes'] == 3]
            failing = [p['pages'] for p in state['probes'] if p['workload'] == workload and p['passes'] < 3]
            assert not any(p < f for p in passing for f in failing), 'Observed nonmonotonic completion; stop to report raw outcomes'
            state['results'][workload] = dict(status='adjacent_empirical_bracket',
                minimum_tested_bytes=high * 4096, minimum_tested_ratio=high / BASIS,
                adjacent_noncompleting_bytes=low * 4096, adjacent_noncompleting_ratio=low / BASIS,
                resolution_bytes=4096, confirmation='3 fresh processes per tested cap')
            save()
        state['status'] = 'complete'
    except BaseException as error:
        state.update(status='stopped', error=repr(error))
        with (P / 'failures.jsonl').open('a') as ledger:
            ledger.write(json.dumps(dict(category='minimum_heap_search', status='open', error=repr(error))) + '\n')
        raise
    finally:
        lookup = subprocess.run(['docker', 'inspect', name], text=True, capture_output=True, timeout=30)
        if lookup.returncode == 0:
            inspect_owned(name, token, 'LXR')
            removed = subprocess.run(['docker', 'rm', '-f', name], text=True, capture_output=True, timeout=60)
            state['cleanup'] = dict(exit_code=removed.returncode, stdout=removed.stdout, stderr=removed.stderr)
            if removed.returncode:
                state['status'] = 'stopped'
        else:
            state['cleanup'] = dict(status='container_not_present', stderr=lookup.stderr)
        save()


if __name__ == '__main__':
    main()
