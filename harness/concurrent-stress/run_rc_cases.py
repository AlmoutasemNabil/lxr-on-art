"""Correctness only: actual collection-kind counts, never a performance result."""
from pathlib import Path
import sys, os, subprocess, json, hashlib, datetime
sys.path.insert(0, '/tools')
import host_art_boot as boot
O=Path('/record'); H=Path('/src/out/mmtk-headless-v2/host/linux-x86')
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,v): p.write_text(json.dumps(v,indent=2)+'\n')
variant,case,label=sys.argv[1:4]
D=O/label; D.mkdir()
b=json.loads((O/'build-receipt.json').read_text())
inputs=list(b['artifacts'].values())+[b['collector']]
for a in inputs: assert sha(a['path'])==a['sha256'],a['path']
j=json.loads((O/'rc-java-v3.json').read_text()); dex=O/'rc-dex-v3/classes.dex'
assert sha(dex)==j['dex_sha256']
images=json.loads((O/'boot-images-v4/images.json').read_text()); assert images['complete']
for n,h in images['generated_images'].items(): assert sha(H/'apex/art_boot_images/javalib'/n)==h
config=boot.boot_configuration(H,64)
jni=H/'lib64'/('libart_headless_smoked.so' if variant=='debug' else 'libart_headless_smoke.so')
a=['bash',str(H/'bin/art'),'--64','--no-compile']+(['--debug'] if variant=='debug' else [])+config['runtime_flags']+['-Xint','-Xusejit:false','-Xgc:MS','-XX:BackgroundGC=MS','-Xms64m','-Xmx64m','-XX:MMTkHostTrial','-cp',str(dex),'RcBringupFixture',str(jni),case]
e={k:v for k,v in os.environ.items() if not k.startswith(('MMTK_','ART_ARC_','ART_LXR_')) and k not in ['JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS','ANDROID_DATA','ART_TEST_DATA','LD_PRELOAD','LD_AUDIT','LD_LIBRARY_PATH']}
e.update(ANDROID_HOST_OUT=str(H),ANDROID_BUILD_TOP='/src',ANDROID_LOG_TAGS='*:w',LC_ALL='C',ART_ARC_PROCESS_GUARD='fork-token',ART_LXR_COLLECTION_LOG='1')
r={'scope':'correctness_only','variant':variant,'case':case,'status':'running','argv':a,'environment':{k:e[k] for k in ['ART_ARC_PROCESS_GUARD','ART_LXR_COLLECTION_LOG']},'build_receipt_sha256':sha(O/'build-receipt.json'),'dex_sha256':j['dex_sha256'],'boot':config}
save(D/'run.json',r)
try:
 with (D/'stdout.jsonl').open('x') as out,(D/'stderr.log').open('x') as err:
  p=subprocess.run(a,cwd=D,env=e,stdout=out,stderr=err,timeout=300)
 r['exit_code']=p.returncode
 assert p.returncode==0,'ART exited '+str(p.returncode)
 boot.reject_imageless_fallback((D/'stderr.log').read_text())
 rows=[json.loads(l) for l in (D/'stdout.jsonl').read_text().splitlines() if l.strip()]
 assert [v for v in rows if v['event']=='fixture_result']==[{'event':'fixture_result','fixture':'lxr_rc_bringup','test':case,'status':'passed'}]
 counts=[v for v in rows if v['event']=='counts']; assert len(counts)>=2
 for v in counts: assert v['initial_mark']==v['final_mark']==0
 assert counts[0]['full']==0
 assert counts[-1]['refcount']>=2
 assert counts[-1]['full']==(0 if case in ['acyclic','allocation_pressure','small_allocation_pressure'] else 2)
 for a in inputs: assert sha(a['path'])==a['sha256']
 assert sha(dex)==j['dex_sha256']
 assert config==boot.boot_configuration(H,64)
 r.update(status='passed',collection_counts=counts)
except BaseException as error:
 r.update(status='failed',error=str(error))
 with (O/'failures.jsonl').open('a') as f:f.write(json.dumps({'id':'RC-'+label,'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'category':'native_correctness','run':label,'summary':str(error),'status':'open'})+'\n')
 raise
finally: save(D/'run.json',r)
