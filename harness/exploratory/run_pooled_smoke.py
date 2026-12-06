import datetime,json,subprocess,sys,uuid
from pathlib import Path
from pooled_container import create_command,inspect_owned
P=Path(__file__).resolve().parent
context=json.loads((P/'runtime-context-v3.json').read_text())
token=uuid.uuid4().hex
names={c:'lxr-signal-smoke-'+token+'-'+c.lower() for c in ('LXR','MS')}
state={'hypothesis':'Fresh processes in persistent collector containers preserve workload checksums and exact heap caps, log actual timed GC, and clean unique Android-data directories.','falsifier':'Any failed invariant, unmatched paired checksum, missing timed GC, incorrect cap or cleanup failure.','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'token':token,'containers':names,'creation':[],'runs':[],'status':'running'}
record=P/'pooled-native-smoke.json'
assert not record.exists()
def save():record.write_text(json.dumps(state,indent=2)+'\n')
save()
try:
 assert not subprocess.check_output(['docker','ps','-q'],text=True).strip()
 for collector,name in names.items():
  command=create_command(context,collector,P,name,token)
  state['creation'].append({'collector':collector,'command':command});save()
  result=subprocess.run(command,text=True,capture_output=True,timeout=180)
  state['creation'][-1].update(exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr);save()
  assert result.returncode==0
  assert inspect_owned(name,token,collector)['State']['Running']
 cases=[('LXR','lxr-pooled-bootstrap-v3',64,['--calibrate']),('MS','ms-pooled-gc-pilot-v3',16.21875,[]),('LXR','lxr-pooled-gc-pilot-v3',16.21875,[])]
 for collector,label,heap,extra in cases:
  command=[sys.executable,str(P/'sample_runner_pooled.py'),'--context',str(P/'runtime-context-v3.json'),'--container',names[collector],'--pool-token',token,'--label',label,'--collector',collector,'--workload','churn','--heap-mib',str(heap),'--iterations','200000','--warmup','100000','--seed','11021',*extra]
  result=subprocess.run(command)
  state['runs'].append({'label':label,'exit_code':result.returncode});save()
  assert result.returncode==0
  row=json.loads((P/'runs'/label/'run.json').read_text())
  assert row['android_data_cleaned'] is True
 rows=[json.loads((P/'runs'/label/'run.json').read_text()) for label in ['ms-pooled-gc-pilot-v3','lxr-pooled-gc-pilot-v3']]
 assert rows[0]['metrics']['checksum']==rows[1]['metrics']['checksum']
 state['status']='passed'
except BaseException as error:
 state.update(status='failed',error=repr(error))
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'id':'pooled-native-smoke','category':'runner_validation','status':'failed','summary':repr(error),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
 raise
finally:
 for collector,name in names.items():
  lookup=subprocess.run(['docker','inspect',name],text=True,capture_output=True,timeout=30)
  if lookup.returncode==0:
   inspect_owned(name,token,collector)
   subprocess.run(['docker','rm','-f',name],check=True,timeout=60,stdout=subprocess.DEVNULL)
 save()
print('Pooled native smoke',state['status'],flush=True)
