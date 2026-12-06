"""Run the existing 48 controls once against the reference-retention correction."""
import json, sys
from pathlib import Path
sys.path.insert(0, '/record')
from run_stress_case import run_case, sha, save
sys.path.insert(0, '/tools')
import host_art_boot as boot
O=Path('/record'); D=O/'closeout'; H=Path('/src/out/mmtk-headless-v2/host/linux-x86')
native_path=D/'native-fix-v2-receipt.json'
native=json.loads(native_path.read_text())
for item in [*native['artifacts'].values(),native['collector']]: assert sha(item['path'])==item['sha256']
java=json.loads((O/'fixtures-candidate-v5/receipt.json').read_text())
assert sha(O/'dex/classes.dex')==java['dex_sha256']
collectors={}
for profile in ('debug','release'):
    item=json.loads((D/'collector-profiles-reuse-v1'/profile/'receipt.json').read_text())
    assert item['profile']==profile and item['sanity_enabled']
    assert sha(item['path'])==item['sha256'] and sha(item['wrapper'])==item['wrapper_sha256']
    assert item['base_native_receipt_sha256']==sha(native_path)
    collectors[profile]=item
assert collectors['debug']['source_manifest_sha256']==collectors['release']['source_manifest_sha256']
ctx={'native':native,'java':java,'java_label':'fixtures-candidate-v5','profile_label':'closeout/collector-profiles-reuse-v1',
     'collectors':collectors,
     'boot':boot.boot_configuration(H,64),'native_receipt_sha256':sha(native_path),
     'java_receipt_sha256':sha(O/'fixtures-candidate-v5/receipt.json'),
     'driver_sha256':sha(O/'run_stress_case.py'),'validator_sha256':sha(O/'validate_stress_case.py')}
prefix=sys.argv[1]
out=D/prefix;out.mkdir()
rows=[]
for variant in ('debug','release'):
    for case in ('cycle','references','satb','weak-java','weak-jni'):
        modes=('interpreted',) if case in ('cycle','references') else ('conservative','optimized','inline') if case=='satb' else ('interpreted','conservative','optimized','inline')
        mutations=('none',) if case in ('cycle','references') else ('none',{'satb':'compiled-satb','weak-java':'java-weak','weak-jni':'jni-weak'}[case])
        for mode in modes:
            for mutation in mutations:
                label='closeout/'+prefix+'/'+variant+'-'+case+'-'+mode+'-'+mutation
                row=run_case(variant,case,mode,835029184671,mutation,label,ctx)
                rows.append(row)
                save(out/'summary.json',{'status':'running','completed':len(rows),'runs':rows})
                assert row['status'] in ('passed','expected_premature_reclamation'), label
                print(len(rows),variant,case,mode,mutation,row['status'],flush=True)
assert len(rows)==48
save(out/'summary.json',{'status':'passed','completed':48,'clean':sum(r['status']=='passed' for r in rows),
     'expected_faults':sum(r['status']=='expected_premature_reclamation' for r in rows),'runs':rows})
