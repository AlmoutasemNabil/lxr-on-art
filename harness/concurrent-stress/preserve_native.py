import sys,json,subprocess
from pathlib import Path
import runner as r
label=sys.argv[1]
b=json.loads((r.O/'build-receipt.json').read_text());assert b['label']==label
B=Path(r.C['output']); D=B.parent/('binaries-'+label);D.mkdir()
saved=[]
for a in [*b['artifacts'].values(),b['collector']]:
 rel=Path(a['path'].removeprefix(r.C['container_output']+'/'));src=B/rel;dst=D/rel
 assert r.sha(src)==a['sha256'];dst.parent.mkdir(parents=True,exist_ok=True)
 subprocess.run(['cp','-c','-p',str(src),str(dst)],check=True)
 assert r.sha(dst)==a['sha256'];saved.append({'path':str(dst),'sha256':a['sha256']})
r.save(r.O/('preserved-'+label+'.json'),{'tree':b['tree'],'artifacts':saved})
print('PRESERVED',label,len(saved))
