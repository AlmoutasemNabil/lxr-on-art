"""Audited seven-process migration and bounded resume; preparation never launches Docker."""
import argparse,copy,datetime,hashlib,json,subprocess,sys,time,uuid
from pathlib import Path
sys.dont_write_bytecode=True
from pooled_container import create_command,inspect_owned
from capacity_failure import classify_java_oom
P=Path(__file__).resolve().parent;B=P.parent/'lxr-exploratory-20261120'
OLD=P/'minimum-heap-sweep-state.json';STATE=P/'minimum-heap-sweep-v2-state.json';MIGRATION=P/'minimum-heap-sweep-v2-migration.json';BASIS=1054
UTC=datetime.timezone.utc

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def now():return datetime.datetime.now(UTC)
def save(path,value):
 tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2)+'\n');tmp.replace(path)
def read(path):return json.loads(Path(path).read_text())
def evidence(label):
 paths=[P/'runs'/label/f for f in ('run.json','stderr.log','stdout.jsonl')]
 paths += [P/(label+suffix) for suffix in ('-launch.json','-launch.log') if (P/(label+suffix)).exists()]
 assert all(p.is_file() for p in paths),'missing immutable raw evidence'
 return {str(p.relative_to(P)):sha(p) for p in paths}
def verify_hashes(mapping):
 for relative,digest in mapping.items():assert sha(P/relative)==digest,'Frozen evidence/input changed: '+relative

def expected_run(run,workload,pages,seed,original):
 c=run['configuration'];assert c['collector']=='LXR' and c['workload']==workload
 assert c['seed']==seed and c['heap_mib']*256==pages
 for key,expected in [('live',original['live_nodes']),('payload',original['payload_bytes']),('iterations',original['timed_operations']),('warmup',original['warmup_operations'])]:assert c[key]==expected,'workload parameter changed: '+key
 assert c['pilot'] is True,'completion-only mode must match original search'
 assert run.get('android_data_cleaned') is True and not run.get('cleanup_error'),'per-process cleanup incomplete'

def verify_pass(run,workload,replicate,original):
 ref=next(s for s in original['samples'] if s['collector']=='MS' and s['heap_ratio']==4 and s['workload']==workload and s['replicate']==replicate)
 baseline=read(B/'runs'/ref['label']/'run.json');assert baseline['status']=='passed'
 assert run['metrics']['checksum']==baseline['metrics']['checksum'],'Endpoint checksum regression'

def prepare():
 assert not STATE.exists() and not MIGRATION.exists(),'Preserve existing v2 preparation; no automatic overwrite'
 old=read(OLD);assert old['status']=='stopped';verify_hashes(old['source_sha256'])
 assert old['basis_bytes']==BASIS*4096 and old['quantum_bytes']==4096
 assert old['limits']=={'hours':6,'distinct_caps_per_workload':24,'maximum_heap_ratio':16}
 original=read(B/'campaign-v4/manifest.json');seeds={int(k):v for k,v in old['seeds'].items()}
 assert seeds=={s['replicate']:s['seed'] for s in original['samples'] if s['replicate']<3}
 assert original['live_basis_bytes']==old['basis_bytes']
 preserved={OLD.name:sha(OLD),'run_minimum_heap_sweep.py':sha(P/'run_minimum_heap_sweep.py')};probes=copy.deepcopy(old['probes']);migrations=[]
 for probe in probes:
  assert probe['pages']==2*BASIS and probe['workload'] in ('churn','list','cache')
  seen=set()
  for result in probe['runs']:
   seed=result['seed'];replicate=next(k for k,v in seeds.items() if v==seed);assert replicate not in seen;seen.add(replicate)
   label=result['label'];run=read(P/'runs'/label/'run.json');expected_run(run,probe['workload'],probe['pages'],seed,original)
   raw=(P/'runs'/label/'stderr.log').read_text(errors='replace');passed=result['process_exit']==0 and run.get('status')=='passed';oom=classify_java_oom(run,raw,launcher_exit_code=result['process_exit']);assert passed or oom,'Unexpected imported outcome: '+label
   if passed:verify_pass(run,probe['workload'],replicate,original)
   hashes=evidence(label);preserved.update(hashes)
   migrations.append({'label':label,'replicate':replicate,'old_classification':{'passed':result['passed'],'oom':result['oom']},'new_classification':{'passed':passed,'oom':oom},'evidence_sha256':hashes,'facts':{'launcher_exit':result['process_exit'],'art_exit':run.get('exit_code'),'status':run.get('status'),'android_data_cleaned':run.get('android_data_cleaned')},'classifier':'capacity_failure.classify_java_oom'})
   result.update(replicate=replicate,passed=passed,oom=oom,migrated=True,evidence_sha256=hashes)
  probe['passes']=sum(r['passed'] for r in probe['runs']);probe['status']='complete' if len(seen)==3 else 'incomplete'
 assert len(migrations)==7 and sum(x['new_classification']['passed'] for x in migrations)==6
 changed=[x['label'] for x in migrations if x['old_classification']!=x['new_classification']];assert changed==['minheap-cache-p2108-r0']
 sources={name:sha(P/name) for name in ('run_minimum_heap_sweep_v2.py','capacity_failure.py','sample_runner_pooled_v4.py','sample_runner.py','pooled_container.py','runtime-context-candidate.json')}
 origin=datetime.datetime.fromisoformat(old['started_utc']);assert origin.tzinfo is not None;deadline=origin+datetime.timedelta(hours=6)
 migration={'status':'audited_migration_no_runtime','prepared_utc':now().isoformat(),'original_state_sha256':sha(OLD),'original_controller_sha256':sha(P/'run_minimum_heap_sweep.py'),'helper_sha256':sources['capacity_failure.py'],'controller_sha256':sources['run_minimum_heap_sweep_v2.py'],'processes_reused':7,'passed_reused':6,'capacity_oom_reused':1,'reclassified_labels':changed,'rows':migrations,'preserved_evidence_sha256':preserved,'original_started_utc':old['started_utc'],'deadline_utc':deadline.isoformat(),'runs_started':0}
 save(MIGRATION,migration)
 state={'version':2,'status':'prepared','started_utc':old['started_utc'],'prepared_utc':now().isoformat(),'deadline_utc':deadline.isoformat(),'resumed_from':str(OLD),'migration_receipt':MIGRATION.name,'migration_sha256':sha(MIGRATION),'basis_bytes':old['basis_bytes'],'quantum_bytes':old['quantum_bytes'],'seeds':old['seeds'],'limits':old['limits'],'source_sha256':sources,'preserved_evidence_sha256':preserved,'probes':probes,'results':copy.deepcopy(old['results']),'scope':old['scope'],'elapsed_seconds':(now()-origin).total_seconds(),'new_runtime_processes':0}
 save(STATE,state);print(json.dumps({'status':'prepared','migrated_processes':7,'reclassified':changed,'remaining_initial_seeds':['cache2108-r1','cache2108-r2'],'deadline_utc':state['deadline_utc']},indent=2))

def execute():
 state=read(STATE);assert state['status']=='prepared','No automatic replay/restart of executed v2 state'
 assert sha(MIGRATION)==state['migration_sha256'];verify_hashes(state['source_sha256']);verify_hashes(state['preserved_evidence_sha256'])
 origin=datetime.datetime.fromisoformat(state['started_utc']);deadline=datetime.datetime.fromisoformat(state['deadline_utc']);assert deadline==origin+datetime.timedelta(hours=6)
 anchor=time.monotonic();initial_remaining=(deadline-now()).total_seconds()
 def remaining():return min((deadline-now()).total_seconds(),initial_remaining-(time.monotonic()-anchor))
 def persist():state['elapsed_seconds']=(now()-origin).total_seconds();save(STATE,state)
 context_path=P/'runtime-context-candidate.json';context=read(context_path);original=read(B/'campaign-v4/manifest.json');seeds={int(k):v for k,v in state['seeds'].items()}
 token=uuid.uuid4().hex;name='lxr-minheap-v2-'+token;state.update(status='running',container=name,pool_token=token,resumed_utc=now().isoformat());persist()
 def verify():
  assert remaining()>0,'Original six-hour wall budget exhausted'
  verify_hashes(state['source_sha256']);verify_hashes(state['preserved_evidence_sha256'])
  active=subprocess.check_output(['docker','ps','--format','{{.Names}}'],text=True,timeout=min(30,remaining())).splitlines();assert active==[name],('Unexpected parallel runtime/build',active)
  assert inspect_owned(name,token,'LXR')['State']['Running']
 def probe(workload,pages):
  found=[p for p in state['probes'] if p['workload']==workload and p['pages']==pages];assert len(found)<=1
  if found:result=found[0]
  else:
   assert sum(p['workload']==workload for p in state['probes'])<24,'24-cap search bound reached'
   result={'workload':workload,'pages':pages,'heap_bytes':pages*4096,'heap_ratio':pages/BASIS,'status':'running','runs':[],'passes':0};state['probes'].append(result);persist()
  done={r['replicate']:r for r in result['runs']};assert len(done)==len(result['runs'])
  for replicate,seed in sorted(seeds.items()):
   if replicate in done:assert done[replicate]['seed']==seed;continue
   verify();label=f'minheap-v2-{workload}-p{pages}-r{replicate}';assert not (P/'runs'/label).exists() and not (P/(label+'-launch.json')).exists(),'Never replace an attempted raw process'
   command=[sys.executable,'-B',str(P/'sample_runner_pooled_v4.py'),'--context',str(context_path),'--container',name,'--pool-token',token,'--label',label,'--collector','LXR','--workload',workload,'--heap-mib',str(pages/256),'--seed',str(seed),'--live',str(original['live_nodes']),'--payload',str(original['payload_bytes']),'--iterations',str(original['timed_operations']),'--warmup',str(original['warmup_operations']),'--pilot']
   assert remaining()>0,'Original six-hour wall budget exhausted';process=subprocess.run(command,timeout=remaining())
   run_path=P/'runs'/label/'run.json';run=read(run_path) if run_path.exists() else {};log=run_path.parent/'stderr.log';raw=log.read_text(errors='replace') if log.exists() else ''
   passed=process.returncode==0 and run.get('status')=='passed';oom=classify_java_oom(run,raw,launcher_exit_code=process.returncode)
   item={'label':label,'replicate':replicate,'seed':seed,'passed':passed,'oom':oom,'process_exit':process.returncode,'raw_run':str(run_path),'migrated':False};result['runs'].append(item);state['new_runtime_processes']+=1
   if passed or oom:
    expected_run(run,workload,pages,seed,original);item['evidence_sha256']=evidence(label);state['preserved_evidence_sha256'].update(item['evidence_sha256'])
   if passed:verify_pass(run,workload,replicate,original)
   elif oom:
    with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'minimum_heap_capacity','status':'observed','label':label,'seed':seed,'heap_bytes':pages*4096,'heap_ratio':pages/BASIS,'run':str(run_path),'collector_sha256':run.get('collector_sha256'),'classifier_sha256':state['source_sha256']['capacity_failure.py']})+'\n')
   result['passes']=sum(r['passed'] for r in result['runs']);persist();assert passed or oom,'Unexpected failure; not classified as capacity'
  assert len(result['runs'])==3;result['status']='complete';persist();print(json.dumps(result),flush=True);return result['passes']==3
 try:
  assert remaining()>0,'Original six-hour wall budget exhausted'
  assert not subprocess.check_output(['docker','ps','-q'],text=True,timeout=min(30,remaining())).strip()
  command=create_command(context,'LXR',P,name,token);state['container_argv']=command;persist();created=subprocess.run(command,text=True,capture_output=True,timeout=min(180,remaining()));state['creation']={'exit_code':created.returncode,'stdout':created.stdout,'stderr':created.stderr};assert created.returncode==0,'Sweep pool creation failed'
  # Reuse complete churn/list probes; complete only cache r1/r2 at original2x.
  two_x={w:probe(w,2*BASIS) for w in ('churn','list','cache')}
  for workload in ('churn','list','cache'):
   low,high=BASIS,2*BASIS
   if not two_x[workload]:
    low,high=2*BASIS,4*BASIS
    while not probe(workload,high) and high<16*BASIS:low,high=high,high*2
    if not probe(workload,high):state['results'][workload]={'status':'no_passing_tested_cap_at_or_below_16x','upper_tested_bytes':high*4096};persist();continue
   elif probe(workload,low):
    high=low
    while high>BASIS//2:
     low=max(BASIS//2,high-BASIS//4)
     if not probe(workload,low):break
     high=low
    if high==BASIS//2:state['results'][workload]={'status':'lower_search_bound_passed','minimum_tested_bytes':high*4096,'minimum_tested_ratio':high/BASIS,'no_failed_lower_bound':True};persist();continue
   while high-low>1:
    middle=(high+low)//2
    if probe(workload,middle):high=middle
    else:low=middle
   passing=[p['pages'] for p in state['probes'] if p['workload']==workload and p['status']=='complete' and p['passes']==3];failing=[p['pages'] for p in state['probes'] if p['workload']==workload and p['status']=='complete' and p['passes']<3]
   assert not any(p<f for p in passing for f in failing),'Observed nonmonotonic completion; stop to report raw outcomes'
   state['results'][workload]={'status':'adjacent_empirical_bracket','minimum_tested_bytes':high*4096,'minimum_tested_ratio':high/BASIS,'adjacent_noncompleting_bytes':low*4096,'adjacent_noncompleting_ratio':low/BASIS,'resolution_bytes':4096,'confirmation':'3 fresh processes per tested cap (including explicitly migrated processes)'};persist()
  state['status']='complete'
 except BaseException as error:
  state.update(status='stopped',error=repr(error))
  with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'minimum_heap_search_v2','status':'open','error':repr(error),'original_started_utc':state['started_utc'],'deadline_utc':state['deadline_utc']})+'\n')
  raise
 finally:
  lookup=subprocess.run(['docker','inspect',name],text=True,capture_output=True,timeout=30)
  if lookup.returncode==0:
   inspect_owned(name,token,'LXR');removed=subprocess.run(['docker','rm','-f',name],text=True,capture_output=True,timeout=60);state['cleanup']={'exit_code':removed.returncode,'stdout':removed.stdout,'stderr':removed.stderr}
   if removed.returncode:state['status']='stopped'
  else:state['cleanup']={'status':'container_not_present','stderr':lookup.stderr}
  verify_hashes(read(MIGRATION)['preserved_evidence_sha256']);persist()
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--execute',action='store_true');args=parser.parse_args()
 if args.execute:execute()
 else:prepare()
