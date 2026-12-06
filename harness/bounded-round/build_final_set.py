import hashlib,json,subprocess,sys,time
from pathlib import Path
P=Path(__file__).resolve().parent;S=P/'candidate-snapshots/final-metadata-v1'
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path,row):path.write_text(json.dumps(row,indent=2)+'\n')
assert json.loads((P/'metadata-validation-tests-summary.json').read_text())['status']=='passed'
manifest={str(f.relative_to(S)):sha(f) for f in sorted(S.rglob('*')) if f.is_file()};mf=P/'final-metadata-v1-source-manifest.json';assert not mf.exists();save(mf,manifest);save(P/'final-metadata-v1-freeze.json',{'status':'frozen','source_snapshot':str(S),'source_manifest':str(mf),'source_manifest_sha256':sha(mf),'metadata_proposal_sha256':sha(P/'metadata-proposal.patch'),'validation_summary_sha256':sha(P/'metadata-validation-tests-summary.json'),'frozen_ns':time.time_ns()})
receipts=[]
for variant in ('diagnostic-release','diagnostic-debug','measurement-release'):
 subprocess.run([sys.executable,str(P/'build_final_archive.py'),'--source-snapshot',str(S),'--label','final-metadata-v1','--variant',variant,'--execute'],check=True)
 r=P/('final-metadata-v1-'+variant+'-receipt.json');row=json.loads(r.read_text());assert row['source_manifest_sha256']==sha(mf),'built source differs from tested freeze';receipts.append(str(r));print(variant,'ready',flush=True)
save(P/'final-archives-ready.json',{'status':'passed','source_freeze':'final-metadata-v1-freeze.json','focused_tests':10,'receipts':receipts,'metadata_change_applied':True,'native_cpp_rebuilt':False,'native_linked':False})
