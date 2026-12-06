"""Prepare by default. --execute builds one archive from an already frozen post-metadata source."""
import argparse,datetime,hashlib,json,re,subprocess,time
from pathlib import Path
P=Path(__file__).resolve().parent;p=argparse.ArgumentParser();p.add_argument('--source-snapshot',type=Path,required=True);p.add_argument('--label',required=True);p.add_argument('--variant',choices=('profiling-release',),required=True);p.add_argument('--execute',action='store_true');a=p.parse_args();assert re.fullmatch(r'[A-Za-z0-9_.-]+',a.label)
diag=a.variant.startswith('diagnostic');profiling=a.variant=='profiling-release';profile='debug' if a.variant.endswith('debug') else 'release';label=a.label+'-'+a.variant;source=a.source_snapshot.resolve();S=P/'candidate-snapshots'/label;target=P/('rust-target-'+label)
requested=['headless_host_trial','headless_concurrent']+(['headless_audit','headless_sanity','headless_oom_diagnostics'] if diag else ['headless_measurement_detail'] if profiling else [])
expected_binding={'headless_host_trial','headless_concurrent','headless_immix_non_moving','headless_metadata_32bit','headless_no_evac','headless_vo_bit','simple_scan_object'}|({'headless_audit','headless_sanity','headless_oom_diagnostics'} if diag else {'headless_measurement_detail'} if profiling else set())
expected_core={'eager_sweeping','immix_non_moving','lxr_no_evac','lxr_no_lazy','lxr_no_mature_evac','lxr_no_nursery_evac','non_moving_root','object_pinning','side_metadata_32bit','single_worker','vm_space','vo_bit'}|({'lxr_audit','sanity'} if diag else {'measurement_detail'} if profiling else set())
plan={'label':label,'profile':profile,'source_snapshot':str(source),'build_snapshot':str(S),'target':str(target),'requested_features':requested,'exact_expected_binding_features':sorted(expected_binding),'exact_expected_core_features':sorted(expected_core),'archive_only':True,'metadata_expected_applied':True}
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def save(path,row):path.write_text(json.dumps(row,indent=2)+'\n')
def validated_snapshot_abi(snapshot):
 # Reuse the executed ABI-layout test only if this snapshot has the exact same
 # repr(C) callback definition and the same explicit size/offset assertions.
 reference=P/'candidate-snapshots/pre-metadata-debug-v1'
 receipt_path=P/'candidate-pre-metadata-debug-v1-receipt.json'
 reference_receipt=json.loads(receipt_path.read_text())
 layout_path=P/'candidate-binding-layout.json';layout=json.loads(layout_path.read_text())
 assert layout['status']=='passed', 'reference ABI layout execution did not pass'
 assert 'type=bind,src='+str(reference)+',dst=/candidate,readonly' in layout['argv'], 'ABI test used unexpected source'
 manifest_path=Path(reference_receipt['source_manifest'])
 assert sha(manifest_path)==reference_receipt['source_manifest_sha256']
 manifest=json.loads(manifest_path.read_text())
 rels=['binding/binding-src/lib.rs','binding/binding-src/headless_bridge.rs']
 for rel in rels:assert sha(reference/rel)==manifest[rel], 'validated ABI reference changed'
 def definition(path):
  text=path.read_text();begin=text.index('pub struct ArtUpcalls {');end=text.index('\n}',begin)+2
  assert '#[repr(C)]' in text[max(0,begin-100):begin], 'ArtUpcalls lost repr(C)'
  block=text[begin:end]
  assert set(re.findall(r'feature\s*=\s*"([^"]+)"',block))<={'headless_host_trial'}, 'new ABI feature-dependent fields require fresh layout validation'
  return block
 actual=definition(snapshot/rels[0]);assert actual==definition(reference/rels[0]), 'ArtUpcalls definition differs from executed layout reference'
 assertions=(snapshot/rels[1]).read_text()
 assert 'assert_eq!(std::mem::size_of::<crate::ArtUpcalls>(), 200);' in assertions
 assert 'assert_eq!(std::mem::offset_of!(crate::ArtUpcalls, native_owner_kind), 192);' in assertions
 assert reference_receipt['abi_upcalls_size']==200 and reference_receipt['abi_native_owner_kind_offset']==192
 return {'abi_upcalls_size':200,'abi_native_owner_kind_offset':192,
         'abi_struct_sha256':hashlib.sha256(actual.encode()).hexdigest(),
         'abi_validation':'exact snapshot repr(C) definition and assertions match executed pinned-target layout test',
         'abi_layout_test_receipt_sha256':sha(layout_path),
         'abi_reference_rust_receipt_sha256':sha(receipt_path)}
if not a.execute:
 prepared=dict(plan,status='prepared_no_execution',features=list(requested))
 if source.is_dir():prepared.update(validated_snapshot_abi(source))
 else:prepared['abi_validation']='pending source snapshot'
 print(json.dumps(prepared,indent=2));raise SystemExit(0)
record=P/(label+'-build.json');assert not record.exists();row=dict(plan,status='preparing',started_ns=time.time_ns());save(record,row)
try:
 assert not subprocess.check_output(['docker','ps','-q'],text=True,timeout=30).strip(),'No build during stress/runtime'
 assert source.is_dir() and source!=(P/'source-candidate').resolve(),'provide a frozen snapshot, not mutable source-candidate'
 assert 'omit_unused_forwarding_pointer' in (source/'core/src/policy/immix/immixspace.rs').read_text(),'metadata proposal not present; not authorized final source'
 assert not S.exists() and not target.exists(),'new label/target required'
 subprocess.run(['cp','-cR',str(source),str(S)],check=True)
 manifest_path=S/'binding/Cargo.toml';text=manifest_path.read_text();text,n=re.subn(r'path = "[^"\n]*/core"','path = "/candidate/core"',text,count=1);assert n==1;manifest_path.write_text(text)
 cache=(P/'rust-target-final-metadata-v1-measurement-release') if profiling else P/('rust-target-candidate-pre-metadata-'+profile+'-v1');subprocess.run(['cp','-cR',str(cache),str(target)],check=True)
 manifest={str(f.relative_to(S)):sha(f) for f in sorted(S.rglob('*')) if f.is_file()};manifest_file=P/(label+'-sources.json');save(manifest_file,manifest)
 abi=validated_snapshot_abi(S)
 native_path=P/'native-candidate-pre-metadata-receipt.json';native=json.loads(native_path.read_text());assert native['status']=='built' and native['abi_versions']==[10,11] and native['abi_upcalls_size']==200
 row.update(native_receipt_sha256=sha(native_path),native_art_host=native['art_host'],native_output_host=native['output_host'])
 cmd=json.loads((P/'profile-attempt2-build.json').read_text())['argv']
 for i,mount in enumerate(cmd):
  if mount.startswith('type=bind,') and ',dst=/src/art,readonly' in mount:cmd[i]='type=bind,src='+native['art_host']+',dst=/src/art,readonly'
  if mount.startswith('type=bind,') and ',dst=/src/out/mmtk-headless-v2,readonly' in mount:cmd[i]='type=bind,src='+native['output_host']+',dst=/src/out/mmtk-headless-v2,readonly'
 image=next(s for s in cmd if s.startswith('sha256:'));ix=cmd.index(image);cmd[ix:ix]=['--mount','type=bind,src='+str(S)+',dst=/candidate,readonly']
 for i,s in enumerate(cmd):
  if s.startswith('CARGO_TARGET_DIR='):cmd[i]='CARGO_TARGET_DIR=/round/'+target.name
  if s.startswith('GIT_WORK_TREE='):cmd[i]='GIT_WORK_TREE=/candidate/core'
  if s=='/round/source-profile/binding/Cargo.toml':cmd[i]='/candidate/binding/Cargo.toml'
  if s=='headless_host_trial,headless_concurrent,headless_measurement_detail':cmd[i]=','.join(requested)
 cmd[cmd.index('--name')+1]='lxr-'+label+'-20261123'
 if profile=='debug':cmd.remove('--release')
 row.update(status='running',argv=cmd,source_manifest_sha256=sha(manifest_file));save(record,row)
 with (P/(label+'-build.log')).open('x') as log:r=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=1860)
 row['exit_code']=r.returncode;assert r.returncode==0,'archive build failed'
 for rel,h in manifest.items():assert sha(S/rel)==h,'immutable source changed: '+rel
 archive=target/profile/'libmmtk_art_headless_host.a';fingerprints=archive.parent/'.fingerprint';selected_binding=[]
 for f in fingerprints.glob('mmtk-art-headless-host-*/lib-mmtk_art_headless_host.json'):
  suffix=f.parent.name.removeprefix('mmtk-art-headless-host-');artifact=archive.parent/'deps'/('libmmtk_art_headless_host-'+suffix+'.a')
  if artifact.exists() and (artifact.stat().st_dev,artifact.stat().st_ino)==(archive.stat().st_dev,archive.stat().st_ino):selected_binding.append(f)
 assert len(selected_binding)==1,'cannot identify exact archive fingerprint'
 binding=selected_binding[0];data=json.loads(binding.read_text());assert set(json.loads(data['features']))==expected_binding,'exact binding feature mismatch'
 dep=[x for x in data['deps'] if x[1]=='mmtk'];assert len(dep)==1;core_hash=dep[0][3];selected_core=[]
 for f in fingerprints.glob('mmtk-*/lib-mmtk.json'):
  raw=f.with_suffix('')
  if raw.exists() and int.from_bytes(bytes.fromhex(raw.read_text().strip()),'little')==core_hash:selected_core.append(f)
 assert len(selected_core)==1,'cannot identify direct core dependency fingerprint'
 core=selected_core[0];assert set(json.loads(json.loads(core.read_text())['features']))==expected_core,'exact direct-core feature mismatch'
 proof=[]
 for f in (binding,core):proof.append({'path':str(f),'sha256':sha(f),'features':json.loads(json.loads(f.read_text())['features'])})
 receipt=dict(plan,status='built_archive_only',features=list(requested),**abi,archive_path=str(archive),archive_container_path='/round/'+str(archive.relative_to(P)),archive_sha256=sha(archive),source_manifest=str(manifest_file),source_manifest_sha256=sha(manifest_file),audit_enabled=diag,sanity_enabled=diag,oom_diagnostics_compiled=diag,detail_compiled=profiling,metadata_change_applied=True,native_linked=False,cargo_fingerprints=proof,core_dependency_fingerprint=core_hash,feature_verification='exact sets; archive inode -> binding fingerprint -> direct core dependency hash')
 save(P/(label+'-receipt.json'),receipt);row.update(status='passed',archive_sha256=receipt['archive_sha256']);print(json.dumps({'archive':str(archive),'sha256':receipt['archive_sha256'],'variant':a.variant}),flush=True)
except BaseException as e:
 row.update(status='failed',error=repr(e))
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'final_archive_build','label':label,'error':repr(e),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
 raise
finally:row['ended_ns']=time.time_ns();save(record,row)
