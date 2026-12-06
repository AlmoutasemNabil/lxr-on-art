import hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parent
rows=[]
for p in (P/'rust-target-measurement/release/.fingerprint').glob('*/lib-*.json'):
 if p.name not in ('lib-mmtk.json','lib-mmtk_art_headless_host.json'):continue
 data=json.loads(p.read_text());features=json.loads(data['features'])
 assert not any(x in features for x in ('headless_audit','headless_sanity','lxr_audit','sanity')),(p,features)
 rows.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'features':features})
assert len(rows)==2,rows
(P/'measurement-feature-proof.json').write_text(json.dumps({'status':'passed','cargo_fingerprints':rows},indent=2)+'\n')
