"""Build/link the isolated RC hole-metadata correction; preserve accepted binaries."""
import argparse, datetime, hashlib, json, subprocess, time
from pathlib import Path
D=Path(__file__).resolve().parent; O=D.parent
p=argparse.ArgumentParser();p.add_argument('profile',choices=('debug','release'));a=p.parse_args()
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
C=json.loads((O/'config.json').read_text()); N=json.loads((D/'native-fix-v2-receipt.json').read_text())
label='reuse-'+a.profile+'-v2'; record=D/(label+'-build.json'); assert not record.exists()
core=D/'core-reuse-fix-v2'; assert (core/'src/util/alloc/immix_allocator.rs').exists()
sources={str(p.relative_to(O)):sha(p) for root in [core,O/'rust-cm-staging'] for p in root.rglob('*') if p.is_file()}
manifest=D/(label+'-sources.json');save(manifest,sources)
cmd=json.loads((O/('rust-sanity-'+a.profile+'-v7.json')).read_text())['argv']
for i,s in enumerate(cmd):
 s=s.replace('src='+C['art']+',','src='+N['art_host']+',').replace('src='+C['output']+',','src='+N['output_host']+',')
 if s.startswith('CARGO_TARGET_DIR='):s='CARGO_TARGET_DIR=/record/closeout/rust-target-reuse-'+a.profile+'-v2'
 if s==O.name+'-rust-sanity-'+a.profile+'-v7':s=O.name+'-'+label
 cmd[i]=s
image_index=cmd.index(C['image']);cmd[image_index:image_index]=['--mount','type=bind,src='+str(core)+',dst=/record/core-cm-staging,readonly']
row={'status':'running','profile':a.profile,'argv':cmd,'source_manifest_sha256':sha(manifest),'started_ns':time.time_ns()};save(record,row)
try:
 with (D/(label+'-build.log')).open('x') as log:
  code=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=1860).returncode
 row['build_exit_code']=code;assert code==0,'Rust build failed'
 for name,want in sources.items():assert sha(O/name)==want,'source changed during build: '+name
 archive=D/('rust-target-reuse-'+a.profile+'-v2')/a.profile/'libmmtk_art_headless_host.a'
 rust={'profile':a.profile,'archive_path':str(archive),'archive_sha256':sha(archive),'source_manifest_sha256':sha(manifest),
       'features':['headless_host_trial','headless_concurrent','headless_audit','headless_sanity'],'sanity_enabled':True,
       'source_manifest':str(manifest),'parent_native_receipt_sha256':sha(D/'native-fix-v2-receipt.json')}
 baseline=json.loads((O/('rust-build-receipt-stress-v7'+('-debug' if a.profile=='debug' else '')+'.json')).read_text())
 assert rust['archive_sha256'] != baseline['archive_sha256'],'candidate archive equals unchanged baseline'
 receipt=D/(label+'-rust-receipt.json');save(receipt,rust)
 linkcmd=cmd[:cmd.index(C['image'])+1]+['python3','/record/closeout/link_reuse_collector.py','--receipt','closeout/'+receipt.name,
              '--profile',a.profile,'--label','closeout/collector-profiles-reuse-v2']
 linkcmd[linkcmd.index('--name')+1]=O.name+'-'+label+'-link'
 row['link_argv']=linkcmd;save(record,row)
 with (D/(label+'-link.log')).open('x') as log:
  code=subprocess.run(linkcmd,stdout=log,stderr=subprocess.STDOUT,timeout=300).returncode
 row['link_exit_code']=code;assert code==0,'collector link failed'
 row['status']='passed'
except BaseException as error:
 row.update(status='failed',error=repr(error))
 with (O/'failures.jsonl').open('a') as f:f.write(json.dumps({'id':'CLOSEOUT-'+label.upper(),'category':'rust_build','status':'open','summary':repr(error),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
 raise
finally:
 row['ended_ns']=time.time_ns();save(record,row)
print(label,'built and linked',flush=True)
