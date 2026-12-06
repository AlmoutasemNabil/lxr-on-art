import datetime,hashlib,json,os,subprocess,sys,time
from pathlib import Path
HOST=Path('<WORKSPACE>/results/lxr-exploratory-20261120');P=Path('/measurement') if '--inner' in sys.argv else HOST;D=P/'cache-oom-diagnostic'
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
if '--inner' not in sys.argv:
 base=json.loads((P/'lxr-cache-20m-pilot-v3-launch.json').read_text())['argv'];image=next(i for i,s in enumerate(base) if s.startswith('sha256:'));cmd=base[:image+1]+['timeout','--kill-after=10s','240s','python3','-u','/measurement/cache-oom-diagnostic/run.py','--inner'];cmd[cmd.index('--name')+1]='lxr-cache-oom-audit-correctness'
 row={'scope':'allocation_diagnosis_only','argv':cmd,'status':'running','started_ns':time.time_ns()};save(D/'launch.json',row)
 try:
  with (D/'launch.log').open('x') as f:r=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=300)
  row.update(exit_code=r.returncode,status='completed' if r.returncode==0 else 'failed');assert r.returncode==0,'diagnostic launcher failed'
 except BaseException as e:
  row.update(status='failed',error=repr(e))
  with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'category':'cache_oom_diagnostic_launch','error':repr(e)})+'\n')
  raise
 finally:row['ended_ns']=time.time_ns();save(D/'launch.json',row)
 sys.exit(0)
original=json.loads((P/'runs/lxr-cache-20m-pilot-v3/run.json').read_text());cmd=original['argv'].copy();receipt=P/'collector-diagnostic-release/receipt.json';collector=json.loads(receipt.read_text());assert collector['audit_enabled'] and not collector['sanity_enabled'];assert hashlib.sha256(Path(collector['path']).read_bytes()).hexdigest()==collector['sha256'];cmd[cmd.index('--invoke-with')+1]=collector['wrapper']
H=Path('/src/out/mmtk-headless-v2/host/linux-x86');env={k:v for k,v in os.environ.items() if not k.startswith(('MMTK_','ART_ARC_','ART_LXR_','LXR_MEASUREMENT')) and k not in ('LD_LIBRARY_PATH','LD_PRELOAD','LD_AUDIT','JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS','ANDROID_DATA')};env.update(ANDROID_HOST_OUT=str(H),ANDROID_BUILD_TOP='/src',ANDROID_LOG_TAGS='*:i',LC_ALL='C',ART_ARC_PROCESS_GUARD='fork-token',ART_LXR_CONCURRENT_AUDIT='0',ART_LXR_COLLECTION_LOG='0',ART_LXR_AUDIT_MUTATION='none',LXR_MEASUREMENT_METRICS='1')
row={'scope':'allocation_diagnosis_only','status':'running','argv':cmd,'collector_sha256':collector['sha256'],'audit_enabled':True,'sanity_enabled':False,'gate_armed':False,'mutation':'none','source_run':'runs/lxr-cache-20m-pilot-v3/run.json','environment':env};save(D/'run.json',row)
try:
 with (D/'stdout.jsonl').open('x') as out,(D/'stderr.log').open('x') as err:r=subprocess.run(cmd,cwd=D,env=env,stdout=out,stderr=err,timeout=180)
 stderr=(D/'stderr.log').read_text();policies=[]
 for line in stderr.splitlines():
  if line.startswith('LXR_AUDIT '):
   try:x=json.loads(line[len('LXR_AUDIT '):])
   except json.JSONDecodeError:continue
   if x.get('event')=='policy_decision':policies.append(x)
 save(D/'policy-rows.json',policies);row.update(exit_code=r.returncode,policy_rows=len(policies),oom='java.lang.OutOfMemoryError' in stderr,status='oom_reproduced' if 'java.lang.OutOfMemoryError' in stderr else 'completed')
 if r.returncode:
  with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'category':'cache_oom_allocation_diagnosis','status':row['status'],'run':'cache-oom-diagnostic','exit_code':r.returncode,'summary':'Preserved correctness-only audit-on cache20MiB diagnostic outcome; no performance result.'})+'\n')
except BaseException as e:
 row.update(status='failed',error=repr(e))
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'category':'cache_oom_diagnostic_inner','error':repr(e)})+'\n')
 raise
finally:save(D/'run.json',row)
print(json.dumps({'status':row['status'],'policy_rows':row.get('policy_rows'),'exit_code':row.get('exit_code')}),flush=True)
