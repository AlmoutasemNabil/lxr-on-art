"""Fresh ART process for seeded legacy concurrent probes, with explicit provenance."""
import argparse,json,os,subprocess,sys,datetime
from pathlib import Path
sys.path.insert(0,'/tools');sys.path.insert(0,'/record/cm-reference-staging')
import host_art_boot as boot
from validate_cm_cycle import validate as cycle_validate
from validate_reference_v2 import validate as reference_validate
import runner as r

p=argparse.ArgumentParser();p.add_argument('variant');p.add_argument('case');p.add_argument('label');p.add_argument('seed',type=int)
args=p.parse_args();O=Path('/record');H=Path('/src/out/mmtk-headless-v2/host/linux-x86')
D=O/args.label;D.mkdir()
result={'status':'running','variant':args.variant,'case':args.case,'seed':args.seed,
    'scope':'correctness_only_baseline_no_sanity_not_counted_in_campaign'}
r.save(D/'run.json',result)
try:
    receipt=json.loads((O/'baseline-native-receipt.json').read_text())
    for a in [*receipt['artifacts'].values(),receipt['collector']]:assert r.sha(a['path'])==a['sha256']
    java=O/'fixtures-baseline-v1';j=json.loads((java/'receipt.json').read_text())
    dex=java/'dex/classes.dex';assert r.sha(dex)==j['dex_sha256']
    images=json.loads((O/'boot-images-v4/images.json').read_text())
    for name,digest in images['generated_images'].items():assert r.sha(H/'apex/art_boot_images/javalib'/name)==digest
    config=boot.boot_configuration(H,64)
    klass={'cycle':'RcConcurrentFixture','references':'ReferenceConcurrentFixture'}[args.case]
    jni=H/'lib64'/('libart_headless_smoked.so' if args.variant=='debug' else 'libart_headless_smoke.so')
    argv=['bash',str(H/'bin/art'),'--64','--no-compile']+(['--debug'] if args.variant=='debug' else [])
    argv+=config['runtime_flags']+['-Xint','-Xusejit:false','-Xgc:MS','-XX:BackgroundGC=MS','-Xms64m','-Xmx64m','-XX:MMTkHostTrial','-cp',str(dex),klass,str(jni),args.case,str(args.seed)]
    env={k:v for k,v in os.environ.items() if not k.startswith(('MMTK_','ART_ARC_','ART_LXR_')) and k not in ('JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS','ANDROID_DATA','ART_TEST_DATA','LD_PRELOAD','LD_AUDIT','LD_LIBRARY_PATH')}
    env.update(ANDROID_HOST_OUT=str(H),ANDROID_BUILD_TOP='/src',ANDROID_LOG_TAGS='*:w',LC_ALL='C',ART_ARC_PROCESS_GUARD='fork-token',ART_LXR_COLLECTION_LOG='1',ART_LXR_CONCURRENT_AUDIT='1')
    result.update(argv=argv,build_receipt_sha256=r.sha(O/'baseline-native-receipt.json'),java_receipt_sha256=r.sha(java/'receipt.json'))
    r.save(D/'run.json',result)
    with (D/'stdout.jsonl').open('x') as out,(D/'stderr.log').open('x') as err:
        process=subprocess.run(argv,cwd=D,env=env,stdout=out,stderr=err,timeout=180)
    result['exit_code']=process.returncode;assert process.returncode==0,'ART exited '+str(process.returncode)
    boot.reject_imageless_fallback((D/'stderr.log').read_text())
    evidence=cycle_validate(D) if args.case=='cycle' else reference_validate(D/'stdout.jsonl',D/'stderr.log')
    events=[json.loads(line) for line in (D/'stdout.jsonl').read_text().splitlines() if line.startswith('{')]
    seeds=[e for e in events if e['event']=='timing_seed'];assert seeds==[{'event':'timing_seed','seed':args.seed}]
    if args.case=='references':
        rows=[e for e in events if e['event']=='references_final_only_endpoint'];assert len(rows)==1
        q=rows[0];assert (q['initial'],q['final'],q['full'],q['finalized'],q['child_seen'])==(1,1,0,1,0x51a7)
        assert not q['weak_present'] and q['soft_present'] and q['ordinary_phantom_enqueued']
        evidence['explicit_final_only_endpoint']=q
    r.save(D/'evidence.json',evidence);result['status']='passed'
except BaseException as error:
    result.update(status='failed',error=repr(error));r.failure(args.label,repr(error));raise
finally:r.save(D/'run.json',result)
