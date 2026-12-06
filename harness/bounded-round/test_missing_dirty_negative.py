import datetime,difflib,hashlib,json,re,subprocess,time
from pathlib import Path
P=Path(__file__).resolve().parent;S=P/'candidate-snapshots/review-negative-no-dirty-v1';p=S/'core/src/plan/lxr/full_references.rs';before=p.read_text();start=before.index('    pub(crate) fn native_owner_dirty(');end=before.index('    fn refresh_owners(',start);after=before[:start]+'''    pub(crate) fn native_owner_dirty(&self, lxr: &LXR<VM>, owner: ObjectReference) {
        // Deliberate sensitivity mutation; this snapshot is never a candidate.
        let _ = (lxr, owner);
    }

'''+before[end:];p.write_text(after);(P/'candidate-negative-no-dirty.patch').write_text(''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),fromfile='positive/full_references.rs',tofile='negative-no-dirty/full_references.rs')))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
manifest={str(p.relative_to(S)):sha(p) for p in S.rglob('*') if p.is_file()};save(P/'candidate-negative-no-dirty-sources.json',manifest)
cmd=json.loads((P/'candidate-review-dirty-rc-leases.json').read_text())['argv'];cmd=[s.replace('src='+str(P/'candidate-snapshots/review-pre-metadata-v1')+',','src='+str(S)+',').replace('CARGO_TARGET_DIR=/round/rust-target-core-review','CARGO_TARGET_DIR=/round/rust-target-review-negative') for s in cmd];cmd[cmd.index('--name')+1]='candidate-negative-no-dirty-20261123';record=P/'candidate-negative-no-dirty.json';assert not record.exists();row={'status':'running','scope':'deliberate_missing_notification_sensitivity','argv':cmd,'source_snapshot':str(S),'source_manifest_sha256':sha(P/'candidate-negative-no-dirty-sources.json'),'started_ns':time.time_ns()};save(record,row)
try:
 with (P/'candidate-negative-no-dirty.log').open('x') as f:r=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=1860)
 text=(P/'candidate-negative-no-dirty.log').read_text();row['exit_code']=r.returncode;assert r.returncode!=0,'negative mutation unexpectedly passed'
 assert 'assertion failed: !is_vo_bit_set(native_old)' in text,'negative failed outside mature-old-target liveness assertion'
 assert re.search(r'0 passed; 1 failed;',text),'negative test selection/results mismatch'
 row.update(status='expected_missing_notification_failure',sensitivity_verified=True,actual_assertion='assertion failed: !is_vo_bit_set(native_old)')
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'expected_missing_dirty_negative','status':'detected_expected_fault','summary':'Disabling native_owner_dirty preserved the old native child after mature-edge replacement; real RC liveness assertion failed.','time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'artifact':'candidate-negative-no-dirty.log'})+'\n')
 print('missing-notification sensitivity verified',flush=True)
except BaseException as e:
 row.update(status='failed',error=repr(e))
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'negative_sensitivity_infrastructure','error':repr(e),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
 raise
finally:row['ended_ns']=time.time_ns();save(record,row)
