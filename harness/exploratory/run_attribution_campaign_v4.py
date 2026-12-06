"""Separate diagnostic processes after the measurement campaign; no pooled timings."""
import datetime,json,subprocess,sys,uuid
from pathlib import Path
from pooled_container import create_command,inspect_owned
P=Path(__file__).resolve().parent
manifest=json.loads((P/'campaign-v4/manifest.json').read_text())
assert json.loads((P/'campaign-v4/state.json').read_text())['status']=='complete'
context=json.loads((P/'runtime-context-attribution-v5-benchmark-v4.json').read_text())
token=uuid.uuid4().hex
name='lxr-signal-attribution-'+token
seed=next(s['seed'] for s in manifest['samples'] if s['replicate']==0)
record=P/'attribution-campaign-v4.json'
assert not record.exists()
state={'status':'running','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
       'scope':'separate instrumented diagnostics, not measurement samples','seed':seed,
       'container':name,'token':token,'runs':[]}
def save():record.write_text(json.dumps(state,indent=2)+'\n')
save()
try:
 assert not subprocess.check_output(['docker','ps','-q'],text=True).strip()
 command=create_command(context,'LXR',P,name,token)
 state['creation_command']=command;save()
 created=subprocess.run(command,text=True,capture_output=True,timeout=180)
 state['creation_result']={'exit_code':created.returncode,'stdout':created.stdout,'stderr':created.stderr};save()
 assert created.returncode==0
 assert inspect_owned(name,token,'LXR')['State']['Running']
 for workload in ['churn','list','cache']:
  for ratio in [2,4]:
   label=f'attribution-v5-benchmark-v4-{workload}-{ratio}x'
   command=[sys.executable,str(P/'sample_runner_pooled_v4.py'),'--context',str(P/'runtime-context-attribution-v5-benchmark-v4.json'),
       '--container',name,'--pool-token',token,'--label',label,'--collector','LXR','--workload',workload,
       '--heap-mib',str(manifest['live_basis_bytes']*ratio/1048576),'--live',str(manifest['live_nodes']),
       '--payload',str(manifest['payload_bytes']),'--iterations',str(manifest['timed_operations']),
       '--warmup',str(manifest['warmup_operations']),'--seed',str(seed),'--detail']
   process=subprocess.run(command)
   run=json.loads((P/'runs'/label/'run.json').read_text())
   raw=(P/'runs'/label/'stderr.log').read_text(errors='replace')
   oom=(run.get('status')=='failed' and run.get('exit_code') not in (0,None)
        and run.get('android_data_cleaned') is True and 'java.lang.OutOfMemoryError' in raw)
   state['runs'].append({'label':label,'exit_code':process.returncode,'status':run['status'],'capacity_failure':oom});save()
   assert (process.returncode==0 and run['status']=='passed') or oom, 'Unexpected attribution failure'
 state['status']='complete'
except BaseException as error:
 state.update(status='stopped',error=repr(error));raise
finally:
 lookup=subprocess.run(['docker','inspect',name],text=True,capture_output=True,timeout=30)
 if lookup.returncode==0:
  inspect_owned(name,token,'LXR')
  subprocess.run(['docker','rm','-f',name],check=True,timeout=60,stdout=subprocess.DEVNULL)
 save()
subprocess.run([sys.executable,str(P/'summarize_attribution.py'),*[r['label'] for r in state['runs']],
                '--output',str(P/'attribution-summary-v4.json')],check=True)
print('Attribution campaign complete',flush=True)
