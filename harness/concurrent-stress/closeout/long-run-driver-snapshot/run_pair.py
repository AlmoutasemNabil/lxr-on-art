"""Run the protocol's fixed-duration release and debug stress profiles together."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

D = Path('/record/closeout')


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def record_cancellation(item):
    # The driver has terminated; the enclosing Docker container then stops its
    # native child. Preserve the partial run as cancelled, never as a pass.
    path = Path(item['outdir']) / 'run.json'
    if path.exists():
        row = json.loads(path.read_text())
        if row.get('status') in ('starting', 'running'):
            row.update(status='cancelled', cancellation_reason=item['cancellation_reason'],
                       ended_utc=utc_now())
            write_json(path, row)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('label')
    parser.add_argument('--build', required=True)
    parser.add_argument('--native-receipt', required=True)
    parser.add_argument('--collector-profiles')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', args.label):
        parser.error('label must be a simple path component')

    protocol_path = D / 'protocol.json'
    protocol = json.loads(protocol_path.read_text())
    stress = protocol['stress']
    profiles = {
        'release': {'seconds': int(stress['release_seconds']),
                    'seed': int(stress['seeds']['release'])},
        'debug': {'seconds': int(stress['debug_seconds']),
                  'seed': int(stress['seeds']['debug'])},
    }
    if profiles['release']['seconds'] < 8 * 60 * 60:
        raise ValueError('release duration is below the required eight hours')
    if profiles['debug']['seconds'] < 2 * 60 * 60:
        raise ValueError('debug duration is below the required two hours')
    if int(stress['mutator_threads']) != 4 or protocol['stress']['gate'] != 'never armed; no gate waits, no forced collection':
        raise ValueError('protocol no longer matches this pair driver')

    pair_path = D / (args.label + '-pair.json')
    entries = {}
    for profile in ('release', 'debug'):
        label = args.label + '-' + profile
        out = D / (label + '-native')
        log = D / (label + '.driver.log')
        if out.exists() or log.exists():
            raise FileExistsError(f'refusing to overwrite {out} or {log}')
        entries[profile] = {
            **profiles[profile], 'label': label, 'outdir': str(out),
            'driver_log': str(log), 'status': 'pending', 'exit_code': None,
        }
    if pair_path.exists():
        raise FileExistsError(f'refusing to overwrite {pair_path}')

    driver_started = time.monotonic()
    pair = {
        'status': 'running', 'label': args.label, 'build': args.build,
        'native_receipt': args.native_receipt,
        'protocol': str(protocol_path), 'protocol_sha256': None,
        'started_utc': utc_now(), 'profiles': entries,
        'mutator_threads': 4, 'gc_workers': 1,
        'duration_source': 'child run.json and Java endpoint; host elapsed time is driver bookkeeping only',
    }
    import hashlib
    pair['protocol_sha256'] = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    write_json(pair_path, pair)
    print(json.dumps({'event': 'pair_started', 'label': args.label,
                      'profiles': {k: {'seconds': v['seconds'], 'seed': v['seed']} for k, v in profiles.items()}}), flush=True)

    processes = {}
    logs = {}
    failed_profile = None
    try:
        for profile in ('release', 'debug'):
            item = entries[profile]
            log_stream = Path(item['driver_log']).open('x', encoding='utf-8')
            logs[profile] = log_stream
            command = [sys.executable, str(D / 'run_fixture.py'), item['label'],
                       '--build', args.build, '--case', 'stress', '--profile', profile,
                       '--seconds', str(item['seconds']), '--seed', str(item['seed']),
                       '--native-receipt', args.native_receipt]
            if args.collector_profiles:
                command += ['--collector-profiles', args.collector_profiles]
            item.update(status='running', started_utc=utc_now(), command=command)
            processes[profile] = subprocess.Popen(
                command, cwd=D, stdout=log_stream, stderr=subprocess.STDOUT,
                env=os.environ.copy(), start_new_session=True)
            item['pid'] = processes[profile].pid
            write_json(pair_path, pair)
            print(json.dumps({'event': 'profile_started', 'profile': profile,
                              'pid': item['pid'], 'seconds': item['seconds'], 'seed': item['seed']}), flush=True)

        pending = set(processes)
        while pending:
            for profile in tuple(pending):
                code = processes[profile].poll()
                if code is None:
                    continue
                pending.remove(profile)
                item = entries[profile]
                item.update(exit_code=code, ended_utc=utc_now(),
                            status='done' if code == 0 else 'failed')
                logs[profile].flush()
                write_json(pair_path, pair)
                print(json.dumps({'event': 'profile_complete' if code == 0 else 'profile_failed',
                                  'profile': profile, 'exit_code': code,
                                  'driver_log': item['driver_log']}), flush=True)
                if code != 0:
                    failed_profile = profile
                    peer = 'debug' if profile == 'release' else 'release'
                    if peer in pending:
                        peer_item = entries[peer]
                        peer_item.update(status='cancelled', ended_utc=utc_now(),
                                         cancellation_reason=f'{profile} profile failed')
                        processes[peer].terminate()
                        try:
                            processes[peer].wait(timeout=1.0)
                        except subprocess.TimeoutExpired:
                            processes[peer].kill()
                            processes[peer].wait()
                        peer_item['exit_code'] = processes[peer].returncode
                        record_cancellation(peer_item)
                        pending.remove(peer)
                        logs[peer].flush()
                        print(json.dumps({'event': 'profile_cancelled', 'profile': peer,
                                          'because': profile + ' failed'}), flush=True)
                    break
            if pending:
                time.sleep(0.5)
    except BaseException as error:
        if failed_profile is None:
            failed_profile = 'driver'
            pair['driver_error'] = repr(error)
        for profile, process in processes.items():
            if process.poll() is None:
                entries[profile].update(status='cancelled', ended_utc=utc_now(),
                                        cancellation_reason='pair driver failed')
                process.terminate()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                entries[profile]['exit_code'] = process.returncode
                record_cancellation(entries[profile])
        raise
    finally:
        for stream in logs.values():
            stream.flush()
            stream.close()
        pair['ended_utc'] = utc_now()
        pair['elapsed_seconds_host_bookkeeping_only'] = time.monotonic() - driver_started
        pair['status'] = 'done' if failed_profile is None and all(
            item['status'] == 'done' and item['exit_code'] == 0 for item in entries.values()) else 'failed'
        write_json(pair_path, pair)

    if pair['status'] != 'done':
        return 1
    print(json.dumps({'event': 'pair_complete', 'label': args.label, 'status': 'done'}), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
