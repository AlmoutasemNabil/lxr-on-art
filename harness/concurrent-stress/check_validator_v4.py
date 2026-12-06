"""Offline revalidation of retained evidence; no ART run is implied."""
from pathlib import Path
import datetime,hashlib,json,shutil
from validate_stress_case_v4 import validate
O=Path(__file__).resolve().parent;D=O/'validator-v4-evidence-check';D.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
rows=json.loads((O/'control-matrix-v7-native/summary.json').read_text())['results']
results=[]
for row in rows:
 run=O/row['run'];r=json.loads((run/'run.json').read_text())
 e=validate(run,r['case'],r['mode'],r['seed'],r['mutation'],r['exit_code'])
 results.append({'run':row['run'],'status':e['status'],'stdout_sha256':sha(run/'stdout.jsonl'),'stderr_sha256':sha(run/'stderr.log'),'evidence':e})
save(D/'revalidation.json',{'status':'passed','offline_only':True,'validator_sha256':sha(O/'validate_stress_case_v4.py'),'cases':results})
base=O/'control-matrix-v7-native/debug-satb-conservative-none'
text=(base/'stderr.log').read_text();lines=text.splitlines()
mutations={
 'missing_exact_compiled_old_value': lambda t:'\n'.join(l for l in t.splitlines() if 'compiled_store_old_value_observed' not in l)+'\n',
 'explicit_trigger':lambda t:t.replace('"reason":"allocation_policy_poll"','"reason":"explicit_user_request"',1),
 'user_selection':lambda t:t.replace('"user":false','"user":true',1),
 'emergency_selection':lambda t:t.replace('"emergency":false','"emergency":true',1),
 'missing_sanity_counts':lambda t:'\n'.join(l for l in t.splitlines() if 'sanity_traversal_scanned' not in l)+'\n',
 'missing_completion':lambda t:t.replace(next(l+'\n' for l in t.splitlines() if l.startswith('LXR_COLLECTION ')),'',1),
}
observed=next(l for l in lines if 'compiled_store_old_value_observed' in l);q=json.loads(observed.removeprefix('LXR_AUDIT '))
for name,key in [('wrong_old_target','target'),('wrong_source_slot','slot')]:
 changed=dict(q);changed[key]+=4
 mutations[name]=lambda t,c=changed:t.replace(observed,'LXR_AUDIT '+json.dumps(c),1)
negative=[]
for name,mutate in mutations.items():
 p=D/name;p.mkdir();shutil.copy2(base/'stdout.jsonl',p/'stdout.jsonl');shutil.copytree(base/'code',p/'code')
 altered=mutate(text);assert altered!=text;(p/'stderr.log').write_text(altered)
 try:validate(p,'satb','conservative',113200,'none',0)
 except AssertionError as error:
  negative.append({'case':name,'status':'rejected_expected_invalid_evidence','error':str(error)})
 else:raise AssertionError('invalid evidence accepted: '+name)
save(D/'negative-selfcheck.json',{'status':'passed','offline_only':True,'cases':negative})
with (O/'failures.jsonl').open('a') as f:
 for row in negative:f.write(json.dumps({'id':'EXPECTED-VALIDATOR-V4-'+row['case'],'status':'detected_expected_fault','category':'offline_validator_mutation','time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'summary':row['error'],'evidence':str(D.relative_to(O))+'/'+row['case']})+'\n')
print('offline revalidated',len(results),'native records; rejected',len(negative),'corrupted evidence cases')
