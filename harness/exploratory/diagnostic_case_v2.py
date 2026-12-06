"""One fresh-process seeded concurrent test, or reusable entry point for a batch."""
import argparse,datetime,hashlib,json,os,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,'/tools')
import host_art_boot as boot
from diagnostic_validate_stress_case import validate

O=Path('/measurement');H=Path('/src/out/mmtk-headless-v2/host/linux-x86')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path,data):Path(path).write_text(json.dumps(data,indent=2)+'\n')

def preflight(java_label,profile_label=None):
    native=json.loads((O/'build-receipt.json').read_text())
    assert native['concurrent_enabled'] and native['lxr_audit'] and native['sanity_enabled']
    for a in [*native['artifacts'].values(),native['collector']]:assert sha(a['path'])==a['sha256'],a['path']
    java=O/java_label;j=json.loads((java/'receipt.json').read_text())
    assert sha(java/'source-manifest.json')==j['manifest_sha256']
    for name,want in json.loads((java/'source-manifest.json').read_text()).items():assert sha(java/'sources'/name)==want,name
    assert sha(O/'dex/classes.dex')==j['dex_sha256']
    image=json.loads((O/'boot-images-v4/images.json').read_text());assert image['complete']
    for name,want in image['generated_images'].items():assert sha(H/'apex/art_boot_images/javalib'/name)==want,name
    collectors={v:dict(native['collector'],profile='release',wrapper=None) for v in ('debug','release')}
    if profile_label:
        selected=json.loads((O/profile_label/'debug/receipt.json').read_text())
        assert selected['profile']=='debug' and selected['sanity_enabled']
        assert selected['base_native_receipt_sha256']==sha(O/'build-receipt.json')
        assert selected['source_manifest_sha256']==native['rust_source_manifest_sha256']
        assert sha(selected['path'])==selected['sha256']
        assert sha(selected['wrapper'])==selected['wrapper_sha256']
        collectors['debug']=selected
    return {'native':native,'java':j,'java_label':java_label,'profile_label':profile_label,
        'collectors':collectors,'boot':boot.boot_configuration(H,64),
        'native_receipt_sha256':sha(O/'build-receipt.json'),'java_receipt_sha256':sha(java/'receipt.json'),
        'driver_sha256':sha(__file__),'validator_sha256':sha(O/'validate_stress_case.py')}

def run_case(variant,case,mode,seed,mutation,label,context):
    D=O/label;D.mkdir(parents=True);(D/'code').mkdir()
    collector=context['collectors'][variant]
    result={'status':'running','variant':variant,'case':case,'mode':mode,'seed':seed,
        'collector_profile':collector['profile'],'collector_path':collector['path'],
        'collector_sha256':collector['sha256'],
        'mutation':mutation,'scope':'correctness_only','sanity_required':False,
        'started_ns':time.time_ns(),'native_receipt_sha256':context['native_receipt_sha256'],
        'java_receipt_sha256':context['java_receipt_sha256'],
        'driver_sha256':context['driver_sha256'],'validator_sha256':context['validator_sha256']}
    save(D/'run.json',result)
    try:
        jni=H/'lib64'/('libart_headless_smoked.so' if variant=='debug' else 'libart_headless_smoke.so')
        controlled=case not in ('cycle','references')
        klass={'cycle':'RcConcurrentFixture','references':'ReferenceConcurrentFixture'}.get(case,'ConcurrentMutationFixture')
        argv=['bash',str(H/'bin/art'),'--64','--no-compile']+(['--debug'] if variant=='debug' else [])
        if collector['wrapper']:argv+=['--invoke-with',collector['wrapper']]
        argv+=context['boot']['runtime_flags']+['-Xint']
        argv+=(['-Xusejit:true','-Xjitthreshold:65535'] if controlled else ['-Xusejit:false'])
        argv+=['-Xgc:MS','-XX:BackgroundGC=MS','-Xms64m','-Xmx64m','-XX:MMTkHostTrial','-cp',str(Path('/record/dex/classes.dex')),klass,str(jni),case]
        argv+=([mode,str(seed),str(D/'code')] if controlled else [str(seed)])
        env={k:v for k,v in os.environ.items() if not k.startswith(('MMTK_','ART_ARC_','ART_LXR_'))
             and k not in ('JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS','ANDROID_DATA','ART_TEST_DATA','LD_PRELOAD','LD_AUDIT','LD_LIBRARY_PATH')}
        env.update(ANDROID_HOST_OUT=str(H),ANDROID_BUILD_TOP='/src',ANDROID_LOG_TAGS='*:w',
            LC_ALL='C',ART_ARC_PROCESS_GUARD='fork-token',ART_LXR_COLLECTION_LOG='1',
            ART_LXR_CONCURRENT_AUDIT='1',ART_LXR_AUDIT_MUTATION=mutation)
        if controlled:
            env.update(ART_ARC_COMPILED_OWNERSHIP='optimized' if mode=='inline' else ('conservative' if mode=='interpreted' else mode),
                ART_ARC_COMPILED_DEX_CHECKSUM=str(context['java']['dex_checksum']),
                ART_ARC_COMPILED_FAST_LOG='1' if mode=='inline' else '0')
        result.update(argv=argv,environment={k:v for k,v in env.items() if k.startswith(('ART_','MMTK_'))})
        save(D/'run.json',result)
        with (D/'stdout.jsonl').open('x') as out,(D/'stderr.log').open('x') as err:
            process=subprocess.run(argv,cwd=D,env=env,stdout=out,stderr=err,timeout=180)
        result['exit_code']=process.returncode
        stderr=(D/'stderr.log').read_text();lines=stderr.splitlines()
        completed=[json.loads(line.removeprefix('LXR_COLLECTION ')) for line in lines if line.startswith('LXR_COLLECTION ')]
        selected=[json.loads(line.removeprefix('LXR_AUDIT ')) for line in lines if line.startswith('LXR_AUDIT ')]
        result['completed_collections']=completed[-1] if completed else None
        result['selected_collections']={kind:sum(row.get('event')=='pause_selected' and row.get('kind')==kind for row in selected) for kind in ('RefCount','InitialMark','FinalMark','Full')}
        boot.reject_imageless_fallback(stderr)
        resolved=[json.loads(line.removeprefix('LXR_COLLECTOR_LIBRARY ')) for line in lines if line.startswith('LXR_COLLECTOR_LIBRARY ')]
        assert resolved==[{'path':collector['path']}],('wrong collector DSO',resolved,collector['path'])
        evidence=validate(D,case,mode,seed,mutation,process.returncode,require_sanity=False)
        save(D/'evidence.json',evidence)
        result.update(status=evidence['status'],code={p.name:sha(p) for p in (D/'code').glob('*.bin')})
        if evidence['status']=='expected_premature_reclamation':
            row={'id':'EXPECTED-FAULT-'+label,'status':'detected_expected_fault',
                'category':'intentional_marking_omission','time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'run':label,'seed':seed,'case':case,'mode':mode,'variant':variant,'mutation':mutation,
                'exit_code':process.returncode,'summary':'The intentionally omitted marking operation caused observed premature retirement of the exact strongly published target.',
                'selected_collections':result['selected_collections'],'completed_collections':result['completed_collections']}
            with (O/'failures.jsonl').open('a') as ledger:ledger.write(json.dumps(row)+'\n')
    except BaseException as error:
        result.update(status='failed',error=repr(error))
        observed=[]
        if (D/'stderr.log').exists():
            observed=[line for line in (D/'stderr.log').read_text(errors='replace').splitlines() if any(marker in line for marker in ('Exception in thread','panicked at','Fatal signal','stress_gate_timeout','stress_gate_pause_started'))][:8]
        result['observed_failure']=observed
        row={'id':'NATIVE-'+label,'status':'open','category':'seeded_concurrent_correctness',
            'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'run':label,'seed':seed,'case':case,'mode':mode,'variant':variant,
            'mutation':mutation,'summary':repr(error),'observed_failure':observed,
            'exit_code':result.get('exit_code'),'selected_collections':result.get('selected_collections'),
            'completed_collections':result.get('completed_collections')}
        with (O/'failures.jsonl').open('a') as ledger:ledger.write(json.dumps(row)+'\n')
    finally:result['ended_ns']=time.time_ns();save(D/'run.json',result)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('variant',choices=('debug','release'))
    p.add_argument('case',choices=('cycle','references','satb','weak-java','weak-jni'))
    p.add_argument('mode',choices=('interpreted','conservative','optimized','inline'))
    p.add_argument('seed',type=int);p.add_argument('label');p.add_argument('--mutation',default='none',choices=('none','compiled-satb','java-weak','jni-weak'))
    p.add_argument('--java',default='fixtures-candidate-v5');p.add_argument('--profiles');a=p.parse_args()
    ctx=preflight(a.java,a.profiles);row=run_case(a.variant,a.case,a.mode,a.seed,a.mutation,a.label,ctx)
    # Bulk campaigns instead rehash around the entire read-only mount lifetime.
    assert preflight(a.java,a.profiles)==ctx
    print(json.dumps({k:row[k] for k in ('status','case','mode','variant','seed','mutation')}),flush=True)
    raise SystemExit(0 if row['status'] in ('passed','expected_premature_reclamation') else 1)
