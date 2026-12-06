"""Compile the JNI helper against fresh candidate ART after its build receipt exists."""
import argparse,json,subprocess
from pathlib import Path
P=Path(__file__).resolve().parent;O=P.parent/'lxr-concurrent-stress-s7yyir93'
a=argparse.ArgumentParser();a.add_argument('--native-receipt',type=Path,required=True);args=a.parse_args();n=json.loads(args.native_receipt.read_text());assert n['status']=='built' and n['abi_versions']==[10,11]
assert not (P/'native-metrics/lxr').exists(),'Never replace a built helper; preserve the attempted profile'
assert not subprocess.check_output(['docker','ps','-q'],text=True,timeout=30).strip(),'No simultaneous build/runtime'
c=json.loads((O/'config.json').read_text());cmd=['docker','run','--rm','--init','--pull=never','--network=none','--ulimit','core=0','--name','lxr-candidate-metrics-helper','--workdir','/src']
for src,dst,ro in [(c['source'],'/src',True),(n['art_host'],'/src/art',True),(n['output_host'],c['container_output'],True),(str(P),'/round',False),(str(P/'native-metrics'),'/metrics',False)]:cmd+=['--mount','type=bind,src='+src+',dst='+dst+(',readonly' if ro else '')]
cmd += [c['image'],'python3','/metrics/build_candidate_helper.py','/round/'+str(args.native_receipt.resolve().relative_to(P))]
with (P/'native-metrics/candidate-build.log').open('x') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=900)
