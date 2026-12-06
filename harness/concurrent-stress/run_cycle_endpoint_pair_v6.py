"""Diagnostic repeat of the endpoint-race seed, outside the 48,000 seed denominator."""
from run_stress_case import O, preflight, run_case, save

prefix = 'cycle-endpoint-v6-pair-native'
D = O / prefix
assert not D.exists()
context = preflight('fixtures-candidate-v5','collector-profiles-stress-v7')
D.mkdir()
save(D/'protocol.json', {'scope':'diagnostic_repeat_only_not_campaign_denominator',
    'hypothesis_protocol':'cycle-endpoint-investigation-v1.json','seed':6583112403117397093,
    'candidate':context,'expected':2,'note':'A repeated seed need not reproduce the original scheduler interleaving. Saved failing raw evidence and offline corruption checks validate the timing predicate.'})
results=[]
for variant in ('debug','release'):
    r=run_case(variant,'cycle','interpreted',6583112403117397093,'none',prefix+'/'+variant,context)
    results.append({'variant':variant,'status':r['status'],'exit_code':r.get('exit_code'),'error':r.get('error')})
    if r['status'] != 'passed': break
status='passed' if len(results)==2 and all(r['status']=='passed' for r in results) else 'failed'
save(D/'summary.json', {'status':status,'expected':2,'completed':len(results),'results':results})
raise SystemExit(0 if status=='passed' else 1)
