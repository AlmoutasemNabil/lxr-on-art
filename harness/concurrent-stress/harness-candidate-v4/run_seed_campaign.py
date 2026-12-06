"""Run a pre-recorded campaign inside ONE container, retaining every seed result."""
import argparse,concurrent.futures,datetime,json,time
from pathlib import Path
from run_stress_case import O,preflight,run_case,save,sha

p=argparse.ArgumentParser();p.add_argument('prefix');p.add_argument('--manifest',default='planned-stress-seeds-v2.json')
p.add_argument('--java',default='fixtures-candidate-v5');p.add_argument('--jobs',type=int,default=6)
p.add_argument('--iterations',type=int,default=1000);p.add_argument('--profiles');a=p.parse_args()
assert 1<=a.jobs<=8 and 1<=a.iterations<=1000
assert a.iterations<1000 or a.profiles,'Full campaign requires both Rust build profiles'
D=O/a.prefix;D.mkdir();context=preflight(a.java,a.profiles)
manifest=O/a.manifest;plan=json.loads(manifest.read_text())
rows=[r for r in plan['rows'] if r['iteration']<a.iterations]
rows.sort(key=lambda r:(r['iteration'],r['case'],r['mode'],r['variant'],r['mutation']))
assert len(rows)==48*a.iterations and plan['groups']==48
save(D/'protocol.json',{'scope':'correctness_only','jobs':a.jobs,'expected':len(rows),
    'minimum_per_group':a.iterations,'manifest_sha256':sha(manifest),'candidate':context,
    'stop_on_first_unexpected_failure':True,'no_automatic_retries':True,
    'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})
groups={};results=[];failed=False
for r in rows:
    key=r['case']+'/'+r['mode']+'/'+r['variant']+'/'+r['mutation']
    groups.setdefault(key,{'planned':a.iterations,'completed':0,'matched_expected':0,
        'expected_status':r['expected_status'],'clean_passes':0,'detected_omissions':0,'failures':[]})
def checkpoint(status):
    value={'status':status,'expected':len(rows),'completed':len(results),
        'matched_expected':sum(x['matched_expected'] for x in groups.values()),
        'clean_passes':sum(x['clean_passes'] for x in groups.values()),
        'detected_omissions':sum(x['detected_omissions'] for x in groups.values()),'groups':groups,
        'native_receipt_sha256':context['native_receipt_sha256'],
        'java_receipt_sha256':context['java_receipt_sha256'],'manifest_sha256':sha(manifest)}
    temporary=D/'summary.pending.json';save(temporary,value);temporary.replace(D/'summary.json')
def execute(row):
    name=f"{a.prefix}/{row['iteration']:04d}-{row['case']}-{row['mode']}-{row['variant']}-{row['mutation']}-s{row['seed']}"
    result=run_case(row['variant'],row['case'],row['mode'],row['seed'],row['mutation'],name,context)
    return row,name,result
remaining=iter(rows);pending={};checkpoint('running')
with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:
    for _ in range(a.jobs):
        row=next(remaining,None)
        if row is not None:pending[pool.submit(execute,row)]=row
    while pending:
        done,_=concurrent.futures.wait(pending,return_when=concurrent.futures.FIRST_COMPLETED)
        for future in done:
            pending.pop(future);row,name,result=future.result()
            key=row['case']+'/'+row['mode']+'/'+row['variant']+'/'+row['mutation'];group=groups[key]
            group['completed']+=1
            compact={**row,'run':name,'status':result['status'],'error':result.get('error')}
            results.append(compact)
            with (D/'results.jsonl').open('a') as output:output.write(json.dumps(compact)+'\n')
            if result['status']==row['expected_status']:
                group['matched_expected']+=1
                group['clean_passes' if row['mutation']=='none' else 'detected_omissions']+=1
            else:group['failures'].append(compact);failed=True
        checkpoint('draining_after_failure' if failed else 'running')
        if failed or len(results)%48==0:
            print(json.dumps({'completed':len(results),'expected':len(rows),'failed':sum(len(g['failures']) for g in groups.values())}),flush=True)
        if not failed:
            while len(pending)<a.jobs:
                row=next(remaining,None)
                if row is None:break
                pending[pool.submit(execute,row)]=row
assert preflight(a.java,a.profiles)==context,'candidate changed across campaign'
status='failed_partial' if failed else 'passed'
if not failed:
    assert len(results)==len(rows) and all(g['completed']==g['matched_expected']==a.iterations for g in groups.values())
checkpoint(status)
print(status,len(results),'of',len(rows),flush=True)
raise SystemExit(1 if failed else 0)
