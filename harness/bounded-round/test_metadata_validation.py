import hashlib,json,subprocess,time,datetime,re
from pathlib import Path
P=Path(__file__).resolve().parent;S=P/'candidate-snapshots/final-metadata-v1';p=S/'binding/Cargo.toml';p.write_text(p.read_text().replace('/round/source-candidate/core','/candidate/core'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
manifest={str(p.relative_to(S)):sha(p) for p in S.rglob('*') if p.is_file()};save(P/'metadata-validation-source-manifest.json',manifest)
base=json.loads((P/'profile-attempt2-build.json').read_text())['argv'];image=next(s for s in base if s.startswith('sha256:'));prefix=base[:base.index('cargo')]
ix=prefix.index(image);prefix[ix:ix]=['--mount','type=bind,src='+str(S)+',dst=/candidate,readonly']
prefix=[s for s in prefix if not s.startswith('CARGO_ENCODED_RUSTFLAGS=')]
for i,s in enumerate(prefix):
 if s.startswith('CARGO_TARGET_DIR='):prefix[i]='CARGO_TARGET_DIR=/round/rust-target-core-review'
 if s.startswith('GIT_WORK_TREE='):prefix[i]='GIT_WORK_TREE=/candidate/core'
features='side_metadata_32bit,mock_test,vo_bit,vm_space,non_moving_root,object_pinning,single_worker,lxr_no_lazy,lxr_no_evac,immix_non_moving,set_unlog_bits_vm_space,lxr_audit,sanity'
specs=[('metadata-accounting','stw','policy::immix::immixspace::metadata_omission_validation',3),('dirty-selection','stw','plan::lxr::full_references::native_remembered_tests',5),('dirty-rc-leases','stw','plan::lxr::mock_test_lxr_rc_checkpoint::mock_test_lxr_rc_acyclic_cycle_native_and_deferred_referent',1),('dirty-cm-order','cm','plan::lxr::mock_test_lxr_rc_checkpoint::mock_test_lxr_initial_interrupted_rc_final_native_and_weak_order',1)]
rows=[]
for label,mode,selector,count in specs:
 name='metadata-validation-'+label;record=P/(name+'.json');assert not record.exists();cmd=prefix+['cargo','test','--manifest-path','/candidate/core/Cargo.toml','-p','mmtk','--lib','--no-default-features','--features',features+(',lxr_stw' if mode=='stw' else ''),'--locked','--offline','--jobs','2',selector,'--','--test-threads=1','--nocapture'];cmd[cmd.index('--name')+1]=name+'-20261123'
 row={'status':'running','argv':cmd,'source_snapshot':str(S),'source_manifest_sha256':sha(P/'metadata-validation-source-manifest.json'),'started_ns':time.time_ns()};save(record,row)
 try:
  with (P/(name+'.log')).open('x') as log:r=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=1860)
  text=(P/(name+'.log')).read_text();row['exit_code']=r.returncode;assert r.returncode==0,'test command failed'
  assert re.findall(r'^running (\d+) tests?$',text,re.M)==[str(count)],'test selection count mismatch'
  assert re.search(r'test result: ok\. '+str(count)+r' passed; 0 failed;',text),'missing exact passed count'
  row['status']='passed';rows.append(row);print(name,'passed',flush=True)
 except BaseException as e:
  row.update(status='failed',error=repr(e))
  with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'candidate_review_test','label':name,'error':repr(e),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
  raise
 finally:row['ended_ns']=time.time_ns();save(record,row)
for rel,h in manifest.items():assert sha(S/rel)==h,'snapshot mutated '+rel
save(P/'metadata-validation-tests-summary.json',{'status':'passed','tests':10,'runs':rows})
