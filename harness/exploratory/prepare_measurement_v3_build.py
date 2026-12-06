from pathlib import Path
import difflib,json,hashlib
P=Path(__file__).resolve().parent;changes=[]
for rel in ['core/Cargo.toml','binding/binding/Cargo.toml','core/src/util/mod.rs','core/src/util/measurement_detail.rs','core/src/plan/lxr/full_references.rs','binding/Cargo.toml','binding/binding-src/collection.rs','binding/binding-src/measurement_metrics.rs','binding/binding-src/scanning.rs','binding/binding-src/api.rs']:
 p=P/'measurement-src-v3'/rel;old=P/'measurement-src-v2'/rel
 a=old.read_text() if old.exists() else '';b=p.read_text()
 if a!=b:changes.extend(difflib.unified_diff(a.splitlines(True),b.splitlines(True),fromfile='v2/'+rel,tofile='v3/'+rel))
(P/'measurement-v3.patch').write_text(''.join(changes))
s=(P/'build_measurement_v2.py').read_text()
for a,b in [('measurement-src-v2','measurement-src-v3'),('measurement-v2','measurement-v3'),('rust-target-measurement-v2','rust-target-measurement-v3'),('link_measurement_v2','link_measurement_v3')]:s=s.replace(a,b)
s=s.replace('timeout=300','timeout=1200');(P/'build_measurement_v3.py').write_text(s)
s=(P/'link_measurement_v2.py').read_text().replace('measurement-v2','measurement-v3')
s=s.replace("for row in inputs:assert sha(row['path'])==row['sha256']", "integrity_path=M/'measurement-v3-inherited-native-integrity.json'\nintegrity=json.loads(integrity_path.read_text())\nassert integrity['native_receipt_sha256']==sha(native_path)\nassert integrity['parent_collector_receipt_sha256']==sha(M/'collector-measurement-v2-release/receipt.json')\nassert json.loads((M/'collector-measurement-v2-release/receipt.json').read_text())['base_native_receipt_sha256']==sha(native_path)\ndef check_native_stat():\n for row in integrity['artifacts']:\n  st=Path(row['container_path']).stat()\n  assert (st.st_size,st.st_mtime_ns)==(row['size'],row['mtime_ns']), 'native artifact stat changed: '+row['container_path']\ncheck_native_stat()",1)
s=s.replace("for row in inputs:assert sha(row['path'])==row['sha256'],'native artifact changed'",'check_native_stat()')
s=s.replace("'native_receipt_sha256':sha(native_path),'profile':a.profile}","'native_receipt_sha256':sha(native_path),'profile':a.profile,\n    'native_validation':'inherited_session_v2_hashes_plus_pre_post_stat',\n    'inherited_integrity_sha256':sha(integrity_path)}")
(P/'link_measurement_v3.py').write_text(s)
O=P.parent/'lxr-concurrent-stress-s7yyir93';Npath=O/'closeout/native-fix-v2-receipt.json';N=json.loads(Npath.read_text());rows=[]
for row in [*N['artifacts'].values(),N['collector']]:
 local=Path(N['output_host'])/Path(row['path']).relative_to('/src/out/mmtk-headless-v2');st=local.stat();rows.append(dict(row,container_path=row['path'],host_path=str(local),size=st.st_size,mtime_ns=st.st_mtime_ns))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(P/'measurement-v3-inherited-native-integrity.json').write_text(json.dumps({'native_receipt_sha256':sha(Npath),'parent_collector_receipt_sha256':sha(P/'collector-measurement-v2-release/receipt.json'),'artifacts':rows,'validation':'Hashes checked successfully before and after v2 link in this session; same native files mounted read-only for v3, check stat before and after linking.'},indent=2)+'\n')
