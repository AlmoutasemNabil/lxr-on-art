import datetime, hashlib, json, subprocess, time
from pathlib import Path
P=Path(__file__).resolve().parent;O=P.parent/'lxr-concurrent-stress-s7yyir93';D=O/'closeout'
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
C=json.loads((O/'config.json').read_text());N=json.loads((D/'native-fix-v2-receipt.json').read_text())
record=P/'attribution-v5-build.json';assert not record.exists()
sources={str(p.relative_to(P)):sha(p) for p in (P/'attribution-src-v5').rglob('*') if p.is_file()};save(P/'attribution-v5-sources.json',sources)
cmd=json.loads((O/'rust-sanity-release-v7.json').read_text())['argv']
for i,s in enumerate(cmd):
 s=s.replace('src='+C['art']+',','src='+N['art_host']+',').replace('src='+C['output']+',','src='+N['output_host']+',')
 if s.startswith('CARGO_TARGET_DIR='):s='CARGO_TARGET_DIR=/measurement/rust-target-attribution-v5'
 if s.startswith('GIT_WORK_TREE='):s='GIT_WORK_TREE=/measurement/attribution-src-v5/core'
 if s=='/record/rust-cm-staging/Cargo.toml':s='/measurement/attribution-src-v5/binding/Cargo.toml'
 if s=='headless_host_trial,headless_concurrent,headless_audit,headless_sanity':s='headless_host_trial,headless_concurrent,headless_measurement_detail'
 if s==O.name+'-rust-sanity-release-v7':s='lxr-attribution-v5-release-20261120'
 cmd[i]=s
ix=cmd.index(C['image']);cmd[ix:ix]=['--mount','type=bind,src='+str(P)+',dst=/measurement']
row={'status':'running','argv':cmd,'started_ns':time.time_ns()};save(record,row)
try:
 with (P/'attribution-v5-build.log').open('x') as f:r=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=1860)
 row['build_exit_code']=r.returncode;assert r.returncode==0,'Rust build failed'
 for p,h in sources.items():assert sha(P/p)==h,'source changed '+p
 archive=P/'rust-target-attribution-v5/release/libmmtk_art_headless_host.a'
 receipt={'profile':'release','archive_path':str(archive),'archive_sha256':sha(archive),'features':['headless_host_trial','headless_concurrent','headless_measurement_detail'],'sanity_enabled':False,'audit_enabled':False,'source_manifest_sha256':sha(P/'attribution-v5-sources.json'),'source_manifest':str(P/'attribution-v5-sources.json')};save(P/'attribution-v5-rust-receipt.json',receipt)
 linkcmd=cmd[:cmd.index(C['image'])+1]+['python3','/measurement/link_attribution_v5.py'];linkcmd[linkcmd.index('--name')+1]='lxr-attribution-v5-release-link-20261120';row['link_argv']=linkcmd;save(record,row)
 with (P/'attribution-v5-link.log').open('x') as f:r=subprocess.run(linkcmd,stdout=f,stderr=subprocess.STDOUT,timeout=1200)
 row['link_exit_code']=r.returncode;assert r.returncode==0,'measurement link failed'
 row['status']='passed'
except BaseException as e:
 row.update(status='failed',error=repr(e))
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'measurement_build','status':'open','summary':repr(e),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
 raise
finally:row['ended_ns']=time.time_ns();save(record,row)
print('measurement built and linked',flush=True)
