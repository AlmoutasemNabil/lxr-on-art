import json,subprocess,sys
from pathlib import Path
P=Path(__file__).resolve().parent;plan=json.loads((P/'profile-samples.json').read_text());logs=[]
for row in plan['samples']:
 argv=[sys.executable,str(P/'profile_runner.py'),'--context',str(P/'profile-context.json'),'--label',row['profile_label'],'--collector','LXR','--workload',row['workload'],'--heap-mib',str(row['heap_mib']),'--live',str(plan['live']),'--payload',str(plan['payload']),'--iterations',str(plan['operations']),'--warmup',str(plan['warmup']),'--seed',str(row['seed']),'--detail']
 subprocess.run(argv,check=True,timeout=1500)
 log=P/'runs'/row['profile_label']/'stderr.log';logs.append(str(log))
 subprocess.run([sys.executable,str(P/'analyze_profile.py'),*logs,'--output',str(P/'profile-ranking-progress.json')],check=True,stdout=subprocess.DEVNULL)
 print(row['profile_label'],'profile balanced',flush=True)
subprocess.run([sys.executable,str(P/'analyze_profile.py'),*logs,'--output',str(P/'profile-ranking.json')],check=True)
