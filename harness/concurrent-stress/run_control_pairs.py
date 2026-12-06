"""Validate native controls before bulk stress; stop at first unexpected result."""
import argparse,json,datetime
from run_stress_case import O,preflight,run_case,save,sha

p=argparse.ArgumentParser();p.add_argument('prefix');p.add_argument('--profiles')
p.add_argument('--java',default='fixtures-candidate-v5');p.add_argument('--first-pair',action='store_true')
a=p.parse_args();assert a.first_pair or a.profiles,'Full matrix requires debug and release collectors'
D=O/a.prefix;D.mkdir();ctx=preflight(a.java,a.profiles)
cases=[('satb',m,'compiled-satb') for m in ('conservative','optimized','inline')]
cases += [(c,m,k) for c,k in [('weak-java','java-weak'),('weak-jni','jni-weak')]
          for m in ('interpreted','conservative','optimized','inline')]
rows=[]
for variant in ('debug','release'):
    for i,(case,mode,omission) in enumerate(cases):
        for mutation in ('none',omission):
            rows.append(dict(variant=variant,case=case,mode=mode,mutation=mutation,seed=113200+i))
    for i,case in enumerate(('cycle','references')):
        rows.append(dict(variant=variant,case=case,mode='interpreted',mutation='none',seed=113300+i))
if a.first_pair:rows=rows[:2]
save(D/'protocol.json',{'candidate':ctx,'cases':rows,'expected':len(rows),
    'driver_sha256':sha(__file__),'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'hypothesis':'Clean control retains published target; isolated marking omission retires that exact still strongly published target at FinalMark.',
    'failure_rule':'Stop if any clean fails or omission lacks proven premature retirement; no retries.',
    'scope':'correctness_only'})
results=[]
for row in rows:
    name=a.prefix+'/'+row['variant']+'-'+row['case']+'-'+row['mode']+'-'+row['mutation']
    result=run_case(label=name,context=ctx,**row)
    compact={**row,'run':name,'status':result['status'],'error':result.get('error')}
    results.append(compact);print(json.dumps(compact),flush=True)
    expected='passed' if row['mutation']=='none' else 'expected_premature_reclamation'
    ok=result['status']==expected
    save(D/'summary.json',{'status':'running' if ok else 'failed_partial','expected':len(rows),'completed':len(results),'results':results})
    if not ok:break
assert preflight(a.java,a.profiles)==ctx,'candidate changed'
if len(results)==len(rows) and all(r['status']==('passed' if r['mutation']=='none' else 'expected_premature_reclamation') for r in results):
    save(D/'summary.json',{'status':'passed','expected':len(rows),'completed':len(results),'results':results})
else:raise SystemExit(1)
