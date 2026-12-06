import json,subprocess,sys
from pathlib import Path
P=Path(__file__).resolve().parent;assert not subprocess.check_output(['docker','ps','-q'],text=True,timeout=30).strip(),'No profiling during stress/build';plan=json.loads((P/'final-profile-samples.json').read_text());logs=[]
for row in plan['samples']:
 argv=[sys.executable,str(P/'final_profile_runner.py'),'--context',str(P/'final-profile-context.json'),'--label',row['profile_label'],'--collector','LXR','--workload',row['workload'],'--heap-mib',str(row['heap_mib']),'--live',str(plan['live']),'--payload',str(plan['payload']),'--iterations',str(plan['operations']),'--warmup',str(plan['warmup']),'--seed',str(row['seed']),'--detail']
 subprocess.run(argv,check=True,timeout=1500)
 log=P/'runs'/row['profile_label']/'stderr.log';logs.append(str(log))
 subprocess.run([sys.executable,str(P/'analyze_profile.py'),*logs,'--output',str(P/'final-profile-ranking-progress.json')],check=True,stdout=subprocess.DEVNULL)
 print(row['profile_label'],'profile balanced',flush=True)
subprocess.run([sys.executable,str(P/'analyze_profile.py'),*logs,'--output',str(P/'final-profile-ranking.json')],check=True)
# Analysis only: no additional runtime samples.
for workload in ('churn','list'):
 selected=[str(P/'runs'/r['profile_label']/'stderr.log') for r in plan['samples'] if r['workload']==workload]
 subprocess.run([sys.executable,str(P/'analyze_profile.py'),*selected,'--output',str(P/('final-profile-ranking-'+workload+'.json'))],check=True,stdout=subprocess.DEVNULL)
checks=[];B=P.parent/'lxr-exploratory-20261120'
for r in plan['samples']:
 post=json.loads((P/'runs'/r['profile_label']/'run.json').read_text());baseline=json.loads((B/'runs'/r['label']/'run.json').read_text())
 assert post['status']==baseline['status']=='passed'
 assert post['metrics']['checksum']==baseline['metrics']['checksum'],'post-change checksum mismatch'
 assert post['metrics']['aligned_graph_bytes']==baseline['metrics']['aligned_graph_bytes']
 checks.append({'post':r['profile_label'],'baseline':r['label'],'checksum_match':True,'logical_graph_match':True})
(P/'final-profile-functional-comparison.json').write_text(json.dumps({'status':'passed','checks':checks},indent=2)+'\n')
