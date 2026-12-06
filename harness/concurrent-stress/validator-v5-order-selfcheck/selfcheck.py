"""Offline, copy-only evidence checks for the parked-note publication race."""
import datetime
import hashlib
import json
import shutil
import sys
from pathlib import Path

O = Path(__file__).resolve().parent.parent
D = Path(__file__).resolve().parent
sys.path.insert(0, str(O))
from validate_stress_case import validate as validate_v4
from validate_stress_case_v5 import validate as validate_v5


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, data):
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def classify(validator, directory, row):
    try:
        evidence = validator(directory, row['case'], row['mode'], row['seed'],
                             row['mutation'], row['exit_code'])
        return {'accepted': True, 'status': evidence['status']}
    except Exception as error:
        return {'accepted': False, 'error': repr(error)}


def one_line(lines, needle):
    hits = [i for i, line in enumerate(lines) if needle in line]
    assert len(hits) == 1, (needle, hits)
    return hits[0]


def change_snapshot(lines, stage, key, value):
    result = lines.copy()
    prefix = 'LXR_GATE_SNAPSHOT '
    hits = [(i, json.loads(line[len(prefix):])) for i, line in enumerate(result)
            if line.startswith(prefix)]
    chosen = [(i, row) for i, row in hits if row['stage'] == stage]
    assert len(chosen) == 1
    i, row = chosen[0]
    row[key] = value(row[key]) if callable(value) else value
    result[i] = prefix + json.dumps(row, separators=(',', ':'))
    return result


def move_after(lines, needle, anchor):
    result = lines.copy()
    line = result.pop(one_line(result, needle))
    result.insert(one_line(result, anchor) + 1, line)
    return result


def remove(lines, needle):
    result = lines.copy()
    result.pop(one_line(result, needle))
    return result


def copy_evidence(label, source, lines):
    target = D / 'synthetic' / label
    target.mkdir(parents=True)
    shutil.copyfile(source / 'stdout.jsonl', target / 'stdout.jsonl')
    (target / 'stderr.log').write_text('\n'.join(lines) + '\n')
    if (source / 'code').is_dir():
        shutil.copytree(source / 'code', target / 'code')
    else:
        (target / 'code').mkdir()
    return target


def ledger(entry):
    with (O / 'failures.jsonl').open('a') as output:
        output.write(json.dumps(entry, sort_keys=True) + '\n')


def main():
    failed = O / 'seed-stress-v7-native/0528-weak-jni-conservative-release-none-s7331744187912558326'
    controls = sorted((O / 'control-matrix-v7-native').iterdir())
    controls = [p for p in controls if p.is_dir() and (p / 'run.json').exists()]
    assert len(controls) == 48
    write(D / 'protocol.json', {
        'scope': 'offline_evidence_only',
        'hypothesis': 'Acquire gate=7 proves post-unlock parked state even when the parked note follows stage0.',
        'falsifiers': ['failed raw still rejected by v5', 'any of 48 controls rejected by v5',
                       'a missing or corrupt synchronization/target/retirement fact accepted by v5'],
        'active_v4_sha256': sha(O / 'validate_stress_case.py'),
        'candidate_v5_sha256': sha(O / 'validate_stress_case_v5.py'),
        'failed_input': str(failed.relative_to(O)),
        'control_inputs': [str(p.relative_to(O)) for p in controls],
        'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    results = []
    row = json.loads((failed / 'run.json').read_text())
    old = classify(validate_v4, failed, row)
    new = classify(validate_v5, failed, row)
    results.append({'name': 'failed_raw_v4_reject_v5_accept', 'v4': old, 'v5': new,
                    'passed': not old['accepted'] and 'gate/native observation ordering' in old['error']
                    and new == {'accepted': True, 'status': 'passed'}})
    for source in controls:
        row = json.loads((source / 'run.json').read_text())
        got = classify(validate_v5, source, row)
        results.append({'name': 'control/' + source.name, 'v5': got,
                        'passed': got == {'accepted': True, 'status': row['status']}})

    clean = O / 'control-matrix-v7-native/debug-satb-inline-none'
    clean_row = json.loads((clean / 'run.json').read_text())
    clean_lines = (clean / 'stderr.log').read_text().splitlines()
    park = '"event":"stress_worker_parked"'
    owner = '"event":"stress_owner_scanned"'
    release = '"event":"stress_gate_released"'
    stage0 = 'LXR_GATE_SNAPSHOT {"stage":0'
    stage1 = 'LXR_GATE_SNAPSHOT {"stage":1'
    positive = {
        'parked_after_stage0': move_after(clean_lines, park, stage0),
        'parked_after_stage1': move_after(clean_lines, park, stage1),
        'parked_after_release_note': move_after(clean_lines, park, release),
    }
    for label, lines in positive.items():
        target = copy_evidence(label, clean, lines)
        got = classify(validate_v5, target, clean_row)
        results.append({'name': label, 'v5': got,
                        'passed': got == {'accepted': True, 'status': 'passed'}})

    invalid = {}
    for stage in (0, 1):
        invalid[f'stage{stage}_parked_bit_missing'] = change_snapshot(clean_lines, stage, 'gate', lambda x: x & ~4)
        invalid[f'stage{stage}_source_scanned_bit_set'] = change_snapshot(clean_lines, stage, 'gate', lambda x: x | 8)
        invalid[f'stage{stage}_gate_released_bit_set'] = change_snapshot(clean_lines, stage, 'gate', lambda x: x | 16)
    invalid['owner_note_missing'] = remove(clean_lines, owner)
    invalid['parked_note_missing'] = remove(clean_lines, park)
    invalid['release_note_missing'] = remove(clean_lines, release)
    invalid['owner_note_after_stage0'] = move_after(clean_lines, owner, stage0)
    invalid['wrong_active_initial_count'] = change_snapshot(clean_lines, 0, 'initial', 0)
    invalid['wrong_active_final_count'] = change_snapshot(clean_lines, 0, 'final', 1)
    invalid['target_not_white'] = change_snapshot(clean_lines, 0, 'target_status', 3)
    invalid['destination_not_published'] = change_snapshot(clean_lines, 1, 'destination', 0)
    mutant = O / 'control-matrix-v7-native/debug-satb-conservative-compiled-satb'
    mutant_row = json.loads((mutant / 'run.json').read_text())
    mutant_lines = (mutant / 'stderr.log').read_text().splitlines()
    invalid['mutant_retirement_evidence_missing'] = (
        mutant, mutant_row, remove(mutant_lines, '"event":"identity_retired","watch":0'))
    for label, item in invalid.items():
        source, row, lines = item if isinstance(item, tuple) else (clean, clean_row, item)
        target = copy_evidence(label, source, lines)
        got = classify(validate_v5, target, row)
        passed = not got['accepted']
        results.append({'name': label, 'v5': got, 'passed': passed,
                        'classification': 'intentional_invalid_evidence_detection'})
        ledger({'id': 'VALIDATOR-V5-NEG-' + label, 'status': 'detected_expected_invalid_evidence' if passed else 'open',
                'category': 'offline_validator_selfcheck', 'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'run': str(target.relative_to(O)), 'summary': 'Intentional copy-only evidence corruption was rejected' if passed
                else 'Intentional copy-only evidence corruption was unexpectedly accepted', 'validator': 'validate_stress_case_v5.py',
                'observed': got})

    unexpected = [r for r in results if not r['passed']]
    summary = {'status': 'passed' if not unexpected else 'failed', 'checks': len(results),
               'control_checks': len(controls), 'unexpected': unexpected, 'results': results,
               'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    write(D / 'summary.json', summary)
    if unexpected:
        for item in unexpected:
            ledger({'id': 'VALIDATOR-V5-SELF-' + item['name'], 'status': 'open',
                    'category': 'offline_validator_selfcheck',
                    'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    'summary': 'Selfcheck failed expectation', 'observed': item})
    print(json.dumps({'status': summary['status'], 'checks': len(results),
                      'unexpected': len(unexpected)}))
    raise SystemExit(0 if not unexpected else 1)


if __name__ == '__main__':
    main()
