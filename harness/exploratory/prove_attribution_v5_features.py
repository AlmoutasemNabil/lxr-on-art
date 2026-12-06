import hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parent
rows=[]
started_ns=json.loads((P/'attribution-v5-build.json').read_text())['started_ns']
for p in (P/'rust-target-attribution-v5/release/.fingerprint').glob('*/lib-*.json'):
 if p.name not in ('lib-mmtk.json','lib-mmtk_art_headless_host.json'):continue
 if p.stat().st_mtime_ns < started_ns:continue
 data=json.loads(p.read_text());features=json.loads(data['features'])
 if p.name=='lib-mmtk_art_headless_host.json':
  suffix=p.parent.name.removeprefix('mmtk-art-headless-host-')
  root=P/'rust-target-attribution-v5/release/libmmtk_art_headless_host.a'
  artifact=root.parent/'deps'/('libmmtk_art_headless_host-'+suffix+'.a')
  assert root.stat().st_ino==artifact.stat().st_ino, 'fingerprint must match exact linked archive inode'
 assert not any(x in features for x in ('headless_audit','headless_sanity','lxr_audit','sanity')),(p,features)
 assert ('headless_measurement_detail' if p.name=='lib-mmtk_art_headless_host.json' else 'measurement_detail') in features,(p,features)
 rows.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'features':features})
assert len(rows)==2,rows
(P/'attribution-v5-feature-proof.json').write_text(json.dumps({'status':'passed','cargo_fingerprints':rows},indent=2)+'\n')
