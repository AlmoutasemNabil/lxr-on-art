"""Build archive only against immutable per-profile snapshots; new ABI forbids old-native linking."""
import argparse,datetime,hashlib,json,subprocess,time
from pathlib import Path
P=Path(__file__).resolve().parent;a=argparse.ArgumentParser();a.add_argument('profile',choices=('debug','release'));profile=a.parse_args().profile;label='candidate-pre-metadata-'+profile+'-v1';S=P/'candidate-snapshots'/('pre-metadata-'+profile+'-v1')
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
manifest={str(p.relative_to(S)):sha(p) for p in S.rglob('*') if p.is_file()};m=P/(label+'-sources.json');save(m,manifest)
base=json.loads((P/'profile-attempt2-build.json').read_text())['argv'];image=next(s for s in base if s.startswith('sha256:'));cmd=base.copy();ix=cmd.index(image);cmd[ix:ix]=['--mount','type=bind,src='+str(S)+',dst=/candidate,readonly']
for i,s in enumerate(cmd):
 if s.startswith('CARGO_TARGET_DIR='):cmd[i]='CARGO_TARGET_DIR=/round/rust-target-'+label
 if s.startswith('GIT_WORK_TREE='):cmd[i]='GIT_WORK_TREE=/candidate/core'
 if s=='/round/source-profile/binding/Cargo.toml':cmd[i]='/candidate/binding/Cargo.toml'
 if s=='headless_host_trial,headless_concurrent,headless_measurement_detail':cmd[i]='headless_host_trial,headless_concurrent,headless_audit,headless_sanity,headless_oom_diagnostics'
cmd[cmd.index('--name')+1]='lxr-'+label+'-20261123'
if profile=='debug':cmd.remove('--release')
record=P/(label+'-build.json');assert not record.exists();row={'status':'running','argv':cmd,'source_snapshot':str(S),'source_manifest_sha256':sha(m),'profile':profile,'metadata_change_applied':False,'native_linked':False,'started_ns':time.time_ns()};save(record,row)
try:
 with (P/(label+'-build.log')).open('x') as log:r=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=1860)
 row['exit_code']=r.returncode;assert r.returncode==0,'Rust archive build failed'
 for rel,h in manifest.items():assert sha(S/rel)==h,'immutable snapshot mutated '+rel
 archive=P/('rust-target-'+label)/profile/'libmmtk_art_headless_host.a'
 features=['headless_host_trial','headless_concurrent','headless_audit','headless_sanity','headless_oom_diagnostics']
 fresh=[]
 for f in (archive.parent/'.fingerprint').glob('*/lib-*.json'):
  if f.name not in ('lib-mmtk.json','lib-mmtk_art_headless_host.json') or f.stat().st_mtime_ns<row['started_ns']:continue
  fs=json.loads(json.loads(f.read_text())['features']);assert not any(x in fs for x in ('measurement_detail','headless_measurement_detail'))
  if f.name=='lib-mmtk.json':assert 'lxr_audit' in fs and 'sanity' in fs
  else:
   assert all(x in fs for x in features);suffix=f.parent.name.removeprefix('mmtk-art-headless-host-');assert archive.stat().st_ino==(archive.parent/'deps'/('libmmtk_art_headless_host-'+suffix+'.a')).stat().st_ino
  fresh.append({'path':str(f),'sha256':sha(f),'features':fs})
 assert len(fresh)==2,'missing exact current-build feature proof'
 receipt={'status':'built_archive_only','profile':profile,'archive_path':str(archive),'archive_container_path':'/round/'+str(archive.relative_to(P)),'archive_sha256':sha(archive),'source_snapshot':str(S),'source_manifest':str(m),'source_manifest_sha256':sha(m),'features':features,'audit_enabled':True,'sanity_enabled':True,'oom_diagnostics_compiled':True,'detail_compiled':False,'metadata_change_applied':False,'abi_upcalls_size':200,'abi_native_owner_kind_offset':192,'native_linked':False,'cargo_fingerprints':fresh};save(P/(label+'-receipt.json'),receipt);row['status']='passed';row['archive_sha256']=receipt['archive_sha256'];print(json.dumps({'profile':profile,'archive_path':str(archive),'archive_sha256':receipt['archive_sha256']}),flush=True)
except BaseException as e:
 row.update(status='failed',error=repr(e))
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'candidate_archive_build','label':label,'error':repr(e),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
 raise
finally:row['ended_ns']=time.time_ns();save(record,row)
