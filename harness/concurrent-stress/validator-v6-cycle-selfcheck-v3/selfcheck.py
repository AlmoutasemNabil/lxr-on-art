"""Copy-only offline evidence mutations for the v6 cycle validator."""
import datetime
import hashlib
import json
import shutil
import sys
from pathlib import Path

O = Path(__file__).resolve().parent.parent
D = Path(__file__).resolve().parent
sys.path.insert(0, str(O))
from validate_stress_case_v5 import validate as v5
from validate_stress_case_v6 import validate as v6


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def classify(fn, path, row):
    try:
        result = fn(path, row['case'], row['mode'], row['seed'], row['mutation'], row['exit_code'])
        return {'accepted': True, 'status': result['status'], 'evidence': result}
    except Exception as error:
        return {'accepted': False, 'error': repr(error)}


def modify_json_line(lines, prefix, predicate, alter):
    result = lines.copy()
    hits = [(i, json.loads(line[len(prefix):])) for i, line in enumerate(result)
            if line.startswith(prefix) and predicate(json.loads(line[len(prefix):]))]
    assert len(hits) == 1, (prefix, len(hits))
    index, row = hits[0]
    alter(row)
    result[index] = prefix + json.dumps(row, separators=(',', ':'))
    return result


def remove_line(lines, prefix, predicate):
    result = lines.copy()
    hits = [i for i, line in enumerate(result)
            if line.startswith(prefix) and predicate(json.loads(line[len(prefix):]))]
    assert len(hits) == 1, (prefix, len(hits))
    result.pop(hits[0])
    return result


def duplicate_line(lines, prefix, predicate):
    result = lines.copy()
    hits = [i for i, line in enumerate(result)
            if line.startswith(prefix) and predicate(json.loads(line[len(prefix):]))]
    assert len(hits) == 1
    result.insert(hits[0] + 1, result[hits[0]])
    return result


def copy_evidence(label, source, stdout, stderr):
    target = D / 'synthetic' / label
    target.mkdir(parents=True)
    (target / 'stdout.jsonl').write_text('\n'.join(stdout) + '\n')
    (target / 'stderr.log').write_text('\n'.join(stderr) + '\n')
    if (source / 'code').is_dir():
        shutil.copytree(source / 'code', target / 'code')
    return target


def ledger(identifier, status, summary, observed):
    with (O / 'failures.jsonl').open('a') as output:
        output.write(json.dumps({
            'id': identifier, 'status': status, 'category': 'offline_validator_selfcheck',
            'time_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'summary': summary, 'observed': observed,
        }, sort_keys=True) + '\n')


def main():
    failed = O / 'seed-remainder-v7-v5-native/0706-cycle-interpreted-release-none-s6583112403117397093'
    controls = sorted(path for path in (O / 'control-matrix-v7-native').iterdir()
                      if path.is_dir() and (path / 'run.json').exists())
    assert len(controls) == 48
    save(D / 'protocol.json', {
        'scope': 'offline_evidence_only',
        'hypothesis': 'Sequential Java completed-counter reads need not equal terminal native counts when a second natural cycle finishes after the endpoint.',
        'falsifiers': ['known run still rejected', 'any prior passing control changes evidence',
                       'invalid native timeline, retirement, sanity, or overlap evidence accepted'],
        'hypothesis_source': 'cycle-endpoint-investigation-v1.json',
        'known_input': str(failed.relative_to(O)),
        'controls': [str(path.relative_to(O)) for path in controls],
        'v5_sha256': sha(O / 'validate_stress_case_v5.py'),
        'v6_cycle_sha256': sha(O / 'validate_cm_cycle_v6.py'),
        'v6_stress_sha256': sha(O / 'validate_stress_case_v6.py'),
        'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    results = []
    known_row = json.loads((failed / 'run.json').read_text())
    before, after = classify(v5, failed, known_row), classify(v6, failed, known_row)
    results.append({'name': 'known_raw_v5_reject_v6_accept', 'v5': {k:v for k,v in before.items() if k!='evidence'},
                    'v6': {k:v for k,v in after.items() if k!='evidence'},
                    'passed': not before['accepted'] and after['accepted'] and after['status']=='passed' and
                              after['evidence'].get('endpoint_timeline',{}).get('native_terminal')==[4,2,2,0]})
    for source in controls:
        row = json.loads((source / 'run.json').read_text())
        old, new = classify(v5, source, row), classify(v6, source, row)
        passed = (old['accepted'] and new['accepted'] and old['status']==new['status']==row['status']
                  and old['evidence']==new['evidence'])
        results.append({'name': 'control/' + source.name, 'passed': passed,
                        'v5': {k:v for k,v in old.items() if k!='evidence'},
                        'v6': {k:v for k,v in new.items() if k!='evidence'}})

    source = O / 'control-matrix-v7-native/debug-cycle-interpreted-none'
    row = json.loads((source / 'run.json').read_text())
    stdout = (source / 'stdout.jsonl').read_text().splitlines()
    stderr = (source / 'stderr.log').read_text().splitlines()
    audit = 'LXR_AUDIT '
    collection = 'LXR_COLLECTION '
    final_select = lambda x: x.get('event')=='pause_selected' and x.get('kind')=='FinalMark'
    first_final = lambda x: x.get('Final')==1 and x.get('Initial')==1
    first_retired = lambda x: x.get('event')=='identity_retired' and x.get('watch')==0 and x.get('first_at_address') is True
    invalid = {
      'missing_completion': (stdout, remove_line(stderr,collection,first_final)),
      'duplicate_completion': (stdout, duplicate_line(stderr,collection,first_final)),
      'mismatch_completion': (stdout, modify_json_line(stderr,collection,first_final,lambda x:x.__setitem__('Final',2))),
      'final_selection_missing': (stdout, remove_line(stderr,audit,final_select)),
      'full_selection': (stdout, modify_json_line(stderr,audit,final_select,lambda x:x.__setitem__('kind','Full'))),
      'user_final_selection': (stdout, modify_json_line(stderr,audit,final_select,lambda x:x.__setitem__('user',True))),
      'nonnatural_final_trigger': (stdout, modify_json_line(stderr,audit,
          lambda x:x.get('event')=='trigger' and x.get('pause')==6,
          lambda x:x.__setitem__('reason','explicit_user_request'))),
      'premature_retirement': (stdout, modify_json_line(stderr,audit,first_retired,lambda x:x.__setitem__('pause',3))),
      'wrong_retired_address': (stdout, modify_json_line(stderr,audit,first_retired,
          lambda x:x.__setitem__('address',x['address']+8))),
      'retirement_missing': (stdout, remove_line(stderr,audit,first_retired)),
      'missing_sanity': (stdout, remove_line(stderr,audit,
          lambda x:x.get('event')=='sanity_traversal_scanned' and x.get('pause')==6)),
      'empty_sanity': (stdout, modify_json_line(stderr,audit,
          lambda x:x.get('event')=='sanity_traversal_scanned' and x.get('pause')==6,
          lambda x:x.__setitem__('visited_objects',0))),
    }
    def change_output(event, alter, base=None):
        result = (stdout if base is None else base).copy()
        hits = [(i,json.loads(line)) for i,line in enumerate(result)
                if line.startswith('{') and json.loads(line).get('event')==event]
        assert len(hits)==1
        index,value=hits[0]
        alter(value)
        result[index]=json.dumps(value,separators=(',',':'))
        return result
    known_stdout=(failed/'stdout.jsonl').read_text().splitlines()
    known_stderr=(failed/'stderr.log').read_text().splitlines()
    # Sequential JNI reads can straddle Initial2 and Final2. [4,1,2,0]
    # is absent from every atomic native completion vector, yet its ordered
    # component reads are possible before the later endpoint print.
    torn=change_output('cycle_final_diagnostic',
        lambda x:x.__setitem__('counts',[4,1,1,0]),known_stdout)
    torn=change_output('cycle_final_endpoint',
        lambda x:x.__setitem__('counts',[4,1,2,0]),torn)
    torn_copy=copy_evidence('ordered_torn_java_counts',failed,torn,known_stderr)
    torn_result=classify(v6,torn_copy,known_row)
    results.append({'name':'ordered_torn_java_counts','classification':'positive_sequential_read',
                    'passed':torn_result['accepted'] and torn_result['status']=='passed' and
                    torn_result['evidence'].get('endpoint_timeline',{}).get('java_endpoint')==[4,1,2,0],
                    'v6':{k:v for k,v in torn_result.items() if k!='evidence'}})
    invalid['impossible_java_count'] = (change_output('cycle_final_endpoint',
        lambda x:x['counts'].__setitem__(1,99)),stderr)
    invalid['reversed_java_count'] = (change_output('cycle_final_endpoint',
        lambda x:x['counts'].__setitem__(0,3)),stderr)
    # Keep scopes balanced and packet records intact, but remove every
    # positive within-scope heartbeat delta.
    begin_progress = {}
    no_overlap = []
    for line in stderr:
        if line.startswith('LXR_CONCURRENT '):
            phase, payload = line[len('LXR_CONCURRENT '):].split(' ',1)
            value = json.loads(payload)
            if phase=='begin':begin_progress[value['scope_id']]=value['mutator_progress']
            else:value['mutator_progress']=begin_progress[value['scope_id']]
            line='LXR_CONCURRENT '+phase+' '+json.dumps(value,separators=(',',':'))
        no_overlap.append(line)
    invalid['no_actual_packet_overlap'] = (stdout,no_overlap)
    overlapping=stderr.copy()
    second_trigger=[i for i,line in enumerate(overlapping) if line.startswith(audit)
        and json.loads(line[len(audit):]).get('event')=='trigger'
        and json.loads(line[len(audit):]).get('pause')==2]
    assert len(second_trigger)==1
    moved=overlapping.pop(second_trigger[0])
    first_completion=[i for i,line in enumerate(overlapping) if line.startswith(collection)
        and json.loads(line[len(collection):]).get('RefCount')==1]
    assert len(first_completion)==1
    overlapping.insert(first_completion[0],moved)
    invalid['overlapping_pause_order']=(stdout,overlapping)
    # The known raw run has a second completed Final after Java observed F1.
    # Reattribute one first retirement to Final2 and place its note inside
    # that pause. It must not justify the earlier Java endpoint.
    retirement=[(i,json.loads(line[len(audit):])) for i,line in enumerate(known_stderr)
        if line.startswith(audit) and first_retired(json.loads(line[len(audit):]))]
    assert len(retirement)==1
    index,value=retirement[0]
    known_stderr.pop(index)
    value['pause']=8
    second_final=[i for i,line in enumerate(known_stderr)
        if line.startswith(audit) and final_select(json.loads(line[len(audit):]))
        and json.loads(line[len(audit):])['pause']==8]
    assert len(second_final)==1
    known_stderr.insert(second_final[0]+1,audit+json.dumps(value,separators=(',',':')))
    invalid['retirement_after_java_final_observation']=(failed,known_row,known_stdout,known_stderr)
    for label,item in invalid.items():
        if len(item)==4:
            origin,case_row,out,err=item
        else:
            out,err=item
            origin,case_row=source,row
        copy = copy_evidence(label,origin,out,err)
        got = classify(v6,copy,case_row)
        passed = not got['accepted']
        result = {'name': label,'classification':'intentional_invalid_evidence_detection',
                  'passed':passed,'v6':{k:v for k,v in got.items() if k!='evidence'}}
        results.append(result)
        ledger('VALIDATOR-V6-NEG-'+label,
               'detected_expected_invalid_evidence' if passed else 'open',
               'Copy-only corrupted evidence rejected' if passed else 'Copy-only corrupted evidence unexpectedly accepted',
               result)
    unexpected = [result for result in results if not result['passed']]
    summary = {'status':'passed' if not unexpected else 'failed',
               'checks':len(results),'controls':len(controls),
               'intentional_invalid_evidence':len(invalid),'unexpected':unexpected,'results':results,
               'completed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    save(D / 'summary.json',summary)
    for item in unexpected:
        ledger('VALIDATOR-V6-SELF-'+item['name'],'open','Offline selfcheck failed expectation',item)
    print(json.dumps({'status':summary['status'],'checks':len(results),'unexpected':len(unexpected)}))
    raise SystemExit(0 if not unexpected else 1)


if __name__=='__main__':
    main()
