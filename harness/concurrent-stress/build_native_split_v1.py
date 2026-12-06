"""Build the reviewed strong/counting split, with concurrency still disabled."""
import json, shutil, subprocess
from pathlib import Path
import runner as r
O=r.O; A=Path(r.C['art']); B=Path(r.C['output'])
review=json.loads((O/'native-source-review-split-v1.json').read_text())
for name,digest in review['files'].items(): assert r.sha(A/name)==digest,name
rust=json.loads((O/'rust-build-receipt-split-v1.json').read_text())
manifest=O/'rust-source-split-v1.json';assert r.sha(manifest)==rust['source_manifest_sha256']
for name,digest in json.loads(manifest.read_text()).items():assert r.sha(O/name)==digest,name
archive=O/'rust-target/release/libmmtk_art_headless_host.a';assert r.sha(archive)==rust['archive_sha256']
shutil.copy2(archive,A/'tools/mmtk-headless-prebuilt/lib/libmmtk_art_headless_host.a')
subprocess.run(['git','-C',str(A),'add','-A'],check=True)
base=json.loads((O/'source-before.json').read_text())['source_tree']
subprocess.run(['git','-C',str(A),'diff','--cached','--check',base],check=True)
tree=subprocess.check_output(['git','-C',str(A),'write-tree'],text=True).strip()
r.save(O/'source-build-split-v1.json',{'tree':tree,'base':base,'review_sha256':r.sha(O/'native-source-review-split-v1.json')})
H=r.C['container_output']+'/host/linux-x86/'
targets=[H+p for p in ['lib64/libart.so','lib64/libartd.so','lib64/libart_headless_smoke.so','lib64/libart_headless_smoked.so','bin/dex2oat64','bin/dex2oatd64','lib64/libmmtk_art_headless_host.so']]
argv=['env','JAVA_HOME=/src/prebuilts/jdk/jdk21/linux-x86','PATH=/src/prebuilts/jdk/jdk21/linux-x86/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin','/src/prebuilts/build-tools/linux-x86/bin/ninja','-f',r.C['container_output']+'/combined-module_x86_64-build-art-host.ninja','-d','keeprsp','-j6','-k8',*targets]
r.run('native-build-split-v1',argv,writable=True,seconds=3600)
subprocess.run(['git','-C',str(A),'add','-A'],check=True)
assert subprocess.check_output(['git','-C',str(A),'write-tree'],text=True).strip()==tree
for name,digest in review['files'].items():assert r.sha(A/name)==digest,name
result={'tree':tree,'label':'split-v1','lxr_audit':True,'concurrent_enabled':False,
 'artifacts':{p:{'path':p,'sha256':r.sha(B/p.removeprefix(r.C['container_output']+'/'))} for p in targets[:-1]},
 'collector':{'path':targets[-1],'sha256':r.sha(B/'host/linux-x86/lib64/libmmtk_art_headless_host.so')}}
r.save(O/'build-receipt-split-v1.json',result);r.save(O/'build-receipt.json',result)
print('NATIVE SPLIT READY',tree,flush=True)
