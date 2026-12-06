import json,subprocess,time,hashlib,datetime,fcntl
from pathlib import Path
O=Path(__file__).resolve().parent;C=json.loads((O/'config.json').read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,d):Path(p).write_text(json.dumps(d,indent=2)+'\n')
def failure(name,summary):
 row={'id':'RUN-'+name,'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
      'category':'execution','run':name,'summary':summary,'status':'open'}
 with (O/'failures.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
def run(name,argv,writable=False,seconds=3600,images=None,rust=False):
 assert not (O/(name+'.json')).exists(),name
 cmd=['docker','run','--rm','--init','--pull=never','--network=none','--ulimit','core=0','--name',O.name+'-'+name,'--workdir','/src']
 for source,target,ro in [(C['source'],'/src',True),(C['art'],'/src/art',True),(C['output'],C['container_output'],not writable),(str(O),'/record',False),(C['root']+'/tools','/tools',True)]:
  cmd+=['--mount','type=bind,src='+source+',dst='+target+(',readonly' if ro else '')]
 if rust:
  cmd+=['--mount','type=bind,src='+C['root']+'/experimental,dst=/work/experimental,readonly','--mount','type=bind,src='+C['root']+'/experimental/lxr-art/cargo-home,dst=/work/experimental/lxr-art/cargo-home']
 if images:cmd+=['--mount','type=bind,src='+str(O/images/'generated/javalib')+',dst='+C['container_output']+'/host/linux-x86/apex/art_boot_images/javalib,readonly']
 cmd += [C['image'],'timeout','--kill-after=10s',str(seconds)+'s',*argv]
 d={'argv':cmd,'started_ns':time.time_ns()};save(O/(name+'.json'),d);print('START',name,flush=True)
 try:
  # Docker Desktop twice stalled concurrent create/bind-mount requests before
  # creating either container. Keep launches serialized; campaigns parallelize
  # ART processes inside one container. Waiting is not a test execution.
  with (O/'.docker-run.lock').open('a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX)
   d['container_launch_ns']=time.time_ns();d['serialized_container']=True;save(O/(name+'.json'),d)
   with (O/(name+'.log')).open('x') as log:p=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=seconds+60)
  d['exit_code']=p.returncode
 except BaseException as error:
  d['error']=repr(error);failure(name,repr(error));raise
 finally:d['ended_ns']=time.time_ns();save(O/(name+'.json'),d)
 print('END',name,p.returncode,flush=True)
 if p.returncode:
  failure(name,'Process exited '+str(p.returncode)+'; see retained log')
  print('\n'.join(line for line in (O/(name+'.log')).read_text().splitlines() if len(line)<800)[-4000:],flush=True);raise RuntimeError(name+' failed')
