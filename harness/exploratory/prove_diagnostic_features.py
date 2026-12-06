import hashlib,json,sys
from pathlib import Path
P=Path(__file__).resolve().parent;profile=sys.argv[1];assert profile in ('debug','release')
started=json.loads((P/f'diagnostic-{profile}-build.json').read_text())['started_ns'];T=P/f'rust-target-diagnostic-{profile}'/profile
rows=[]
for p in (T/'.fingerprint').glob('*/lib-*.json'):
 if p.name not in ('lib-mmtk.json','lib-mmtk_art_headless_host.json') or p.stat().st_mtime_ns<started:continue
 data=json.loads(p.read_text());features=json.loads(data['features']);assert 'sanity' not in features and 'headless_sanity' not in features
 if p.name=='lib-mmtk_art_headless_host.json':
  assert 'headless_audit' in features
  suffix=p.parent.name.removeprefix('mmtk-art-headless-host-');assert (T/'libmmtk_art_headless_host.a').stat().st_ino==(T/'deps'/f'libmmtk_art_headless_host-{suffix}.a').stat().st_ino
 else:assert 'lxr_audit' in features
 rows.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'features':features})
assert len(rows)==2,rows
(P/f'diagnostic-{profile}-feature-proof.json').write_text(json.dumps({'status':'passed','cargo_fingerprints':rows},indent=2)+'\n')
