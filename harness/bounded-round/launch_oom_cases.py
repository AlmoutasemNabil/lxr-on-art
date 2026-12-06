"""Three separate pre-metadata OOM diagnoses; not campaign performance samples."""
import argparse,datetime,json,signal,subprocess,sys,uuid
from pathlib import Path
from pooled_container import create_command,inspect_owned
P=Path(__file__).resolve().parent;B=P.parent/'lxr-exploratory-20261120'
a=argparse.ArgumentParser();a.add_argument('--context',type=Path,required=True);a.add_argument('--label-prefix',required=True);args=a.parse_args()
assert args.label_prefix.replace('-','').replace('_','').isalnum()
c=json.loads(args.context.read_text());assert c['diagnostic_scope']=='pre-metadata OOM capture; never performance';n=json.loads(Path(c['native_receipt_host']).read_text());assert n['status']=='built'
assert args.context.resolve().parent==P
manifest=json.loads((B/'campaign-v4/manifest.json').read_text());token=uuid.uuid4().hex;name='lxr-oom-'+token;record=P/(args.label_prefix+'-campaign.json');assert not record.exists()
for workload in ['churn','list','cache']:
 label=args.label_prefix+'-'+workload
 assert not (P/'runs'/label).exists() and not (P/(label+'-launch.json')).exists(), 'Preserve existing diagnosis'
state={'status':'running','scope':c['diagnostic_scope'],'container':name,'token':token,'runs':[],'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
def save():record.write_text(json.dumps(state,indent=2)+'\n')
def stop(signum,frame):raise KeyboardInterrupt('signal '+str(signum))
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGHUP,stop);save();attempted=False
try:
 assert not subprocess.check_output(['docker','ps','-q'],text=True,timeout=30).strip(),'No runtime while builds are active'
 command=create_command(c,'LXR',P,name,token);state['creation_command']=command;attempted=True;save()
 result=subprocess.run(command,text=True,capture_output=True,timeout=180);state['creation_result']={'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr};save();assert result.returncode==0
 assert inspect_owned(name,token,'LXR')['State']['Running']
 for workload in ['churn','list','cache']:
  original=next(s for s in manifest['samples'] if s['collector']=='LXR' and s['workload']==workload and s['heap_ratio']==2 and s['replicate']==0);assert original['heap_bytes']==8634368
  label=args.label_prefix+'-'+workload
  command=[sys.executable,str(P/'sample_runner_oom.py'),'--context',str(args.context),'--container',name,'--pool-token',token,'--collector','LXR','--workload',workload,'--label',label,'--heap-mib',str(8634368/1048576),'--seed',str(original['seed']),'--live','32768','--payload','64','--iterations','1000000','--warmup','100000']
  state['active']={'label':label,'argv':command};save();result=subprocess.run(command)
  path=P/'runs'/label/'run.json';run=json.loads(path.read_text()) if path.exists() else {}
  state['runs'].append({'label':label,'exit_code':result.returncode,'status':run.get('status','missing'),'evidence_path':run.get('evidence_path')});state['active']=None;save()
  assert result.returncode==0 and run.get('status') in ('captured_oom','completed_without_oom') and run.get('android_data_cleaned') is True,'Unexpected diagnostic failure; no retry'
 state['status']='complete'
except BaseException as error:state.update(status='stopped',error=repr(error));raise
finally:
 try:
  if attempted:
   lookup=subprocess.run(['docker','inspect',name],text=True,capture_output=True,timeout=30)
   if lookup.returncode==0:
    inspect_owned(name,token,'LXR');removed=subprocess.run(['docker','rm','-f',name],text=True,capture_output=True,timeout=60);state['cleanup']={'exit_code':removed.returncode,'stdout':removed.stdout,'stderr':removed.stderr};assert removed.returncode==0
   else:state['cleanup']={'inspect_exit_code':lookup.returncode,'stderr':lookup.stderr}
 finally:save()
