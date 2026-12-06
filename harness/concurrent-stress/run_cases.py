from pathlib import Path
import sys,os,subprocess,json,hashlib,time
sys.path.insert(0,'/tools');import host_art_boot as boot
O=Path('/record');H=Path('/src/out/mmtk-headless-v2/host/linux-x86')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
variant,mode,label=sys.argv[1:4];assert len(sys.argv)==4,'Phase 1 forbids benchmark invocation';workload=None
pressure=os.environ.get('ART_LXR_TEST_RC_PRESSURE','0');assert pressure in ('0','1')
fast=os.environ.get('ART_ARC_CASE_FAST_LOG','0');assert fast in ('0','1')
assert fast=='0' or mode=='optimized'
D=O/label;D.mkdir();(D/'code').mkdir()
b=json.loads((O/'build-receipt.json').read_text());inputs=list(b['artifacts'].values())+[b['collector']]
for a in inputs:assert sha(a['path'])==a['sha256']
config=boot.boot_configuration(H,64);save(D/'boot.json',config)
j=json.loads((O/'java-build.json').read_text());assert sha(O/'dex/classes.dex')==j['dex_sha256']
image_folder=os.environ.get('ART_ARC_BOOT_IMAGES','boot-images')
images=json.loads((O/image_folder/'images.json').read_text());assert images['complete']
for n,h in images['generated_images'].items():assert sha(H/'apex/art_boot_images/javalib'/n)==h
jni=H/'lib64'/('libart_headless_smoked.so' if variant=='debug' else 'libart_headless_smoke.so')
a=['bash',str(H/'bin/art'),'--64','--no-compile']+(['--debug'] if variant=='debug' else [])+config['runtime_flags']+['-Xint','-Xusejit:true','-Xjitthreshold:65535','-Xgc:MS','-XX:BackgroundGC=MS','-Xms64m','-Xmx64m']+(['-XX:MMTkHostTrial'] if mode!='stock' else [])+['-cp','/record/dex/classes.dex','CompiledOwnershipFixture',str(jni),mode,str(D/'code')]+([workload] if workload else [])
e={k:v for k,v in os.environ.items() if not k.startswith(('MMTK_','ART_ARC_','ART_LXR_')) and k not in ['JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS','ANDROID_DATA','ART_TEST_DATA','LD_PRELOAD','LD_AUDIT','LD_LIBRARY_PATH']}
e.update(ANDROID_HOST_OUT=str(H),ANDROID_BUILD_TOP='/src',ANDROID_LOG_TAGS='*:w',LC_ALL='C',ART_ARC_COMPILED_OWNERSHIP=mode,ART_ARC_COMPILED_DEX_CHECKSUM=str(j['dex_checksum']),ART_ARC_PROCESS_GUARD='fork-token',ART_ARC_COMPILED_FAST_LOG=fast,ART_LXR_COLLECTION_LOG='1',ART_LXR_TEST_RC_PRESSURE=pressure)
r={'schema':1,'status':'running','variant':variant,'boot_image_record':image_folder,'mode':mode,'workload':workload,'inline_field_log':fast=='1','argv':a,'started_ns':time.time_ns(),'env':{k:e[k] for k in ['ART_ARC_COMPILED_OWNERSHIP','ART_ARC_COMPILED_DEX_CHECKSUM','ART_ARC_PROCESS_GUARD','ART_ARC_COMPILED_FAST_LOG','ART_LXR_COLLECTION_LOG','ART_LXR_TEST_RC_PRESSURE']},'dex_sha256':j['dex_sha256'],'build_receipt_sha256':sha(O/'build-receipt.json')};save(D/'run.json',r)
try:
 with (D/'stdout.jsonl').open('w') as out,(D/'stderr.log').open('w') as err:p=subprocess.run(a,cwd=D,env=e,stdout=out,stderr=err,timeout=300)
 r['exit_code']=p.returncode
 assert p.returncode==0,'ART exited '+str(p.returncode)
 boot.reject_imageless_fallback((D/'stderr.log').read_text())
 kind_rows=[json.loads(l.split('LXR_COLLECTION ',1)[1]) for l in (D/'stderr.log').read_text().splitlines() if l.startswith('LXR_COLLECTION ')]
 if mode!='stock':
  assert kind_rows,'missing actual collection kinds'
  r['collection_counts']=kind_rows[-1]
 if pressure=='1':
  assert mode!='stock' and kind_rows[-1]['RefCount']>0
  assert kind_rows[-1]['Initial']==kind_rows[-1]['Final']==kind_rows[-1]['Full']==0
 events=[json.loads(l) for l in (D/'stdout.jsonl').read_text().splitlines() if l.strip()]
 compiled=[v for v in events if v['event']=='compiled'];assert len(compiled)==10
 for q in compiled:assert (D/'code'/(q['name']+'.bin')).stat().st_size==q['bytes']>0
 overlap=[v for v in events if v['event']=='gc_root_overlap']
 if not workload and mode!='stock' and j.get('root_stress',False):
  assert len(overlap)==1 and overlap[0]['both_null_completed_pauses']>=2
  contention=[v for v in events if v['event']=='compiled_store_contention'];assert len(contention)==1
  assert contention[0]['worker0_calls']==8 and contention[0]['worker1_calls']==8 and contention[0]['gc_delta']>=8
  image_probe=[v for v in events if v['event']=='image_array_fallback'];assert len(image_probe)==1 and image_probe[0]['owner']>0
 r['gc_root_overlap']=overlap
 assert [v for v in events if v['event']=='correctness']==[{'event':'correctness','passed':True,'mode':mode}]
 times=[v for v in events if v['event']=='timing'];assert len(times)==(10 if workload else 0)
 if times:
  assert [v['sample'] for v in times]==list(range(10))
  assert all(v['elapsed_ns']>0 and v['collections_before']==v['collections_after'] for v in times)
 for q in inputs:assert sha(q['path'])==q['sha256']
 assert boot.boot_configuration(H,64)==config
 r.update(status='passed_restricted_compiled_fixture',timing=times,code={p.name:sha(p) for p in (D/'code').glob('*.bin')})
except BaseException as error:r.update(status='failed',error=str(error));raise
finally:r['ended_ns']=time.time_ns();save(D/'run.json',r)
