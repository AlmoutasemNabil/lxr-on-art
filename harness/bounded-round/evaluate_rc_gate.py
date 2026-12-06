"""Add RC-only p50 gate evidence; never edit run.json or original metrics."""
import argparse,json,math
from collections import defaultdict
from pathlib import Path
P=Path(__file__).resolve().parent
a=argparse.ArgumentParser();a.add_argument('--manifest',type=Path,default=P/'campaign/manifest.json');a.add_argument('--runs-dir',type=Path,default=P/'runs');a.add_argument('--minimum-rc-pauses',type=int,default=1,choices=[1]);a.add_argument('--output',type=Path,required=True);args=a.parse_args();assert args.minimum_rc_pauses>0
m=json.loads(args.manifest.read_text());cells=defaultdict(list)
def p50(values):return sorted(values)[math.ceil(len(values)/2)-1] if values else None
for sample in m['samples']:
 if sample['collector']!='LXR':continue
 path=args.runs_dir/sample['label']/'run.json'
 try:r=json.loads(path.read_text())
 except FileNotFoundError:r={}
 phases=(r.get('metrics') or {}).get('lxr_pause_phases')
 rc=[x['wall_ns'] for x in phases if x.get('kind')==1 and isinstance(x.get('wall_ns'),(int,float)) and x['wall_ns']>=0] if r.get('status')=='passed' and isinstance(phases,list) else []
 median=p50(rc);ok=r.get('status')=='passed' and len(rc)>=args.minimum_rc_pauses and median is not None and median<10000000
 cells[(sample['workload'],sample['heap_ratio'])].append({'label':sample['label'],'status':r.get('status','missing'),'rc_count':len(rc),'rc_pause_p50_ns':median,'gate_pass':ok if r.get('status')=='passed' else None,'_rc':rc})
rows=[]
for (workload,ratio),runs in sorted(cells.items()):
 successful=[r for r in runs if r['status']=='passed'];values=[v for run in successful for v in run['_rc']];median=p50(values)
 rows.append({'workload':workload,'heap_ratio':ratio,'expected_runs':len(runs),'completed_runs':len(successful),'completion_pass':len(runs)==10 and len(successful)==10,'rc_pooled_count':len(values),'rc_pooled_p50_ns':median,'pass':bool(successful) and all(r['gate_pass'] for r in successful) and median is not None and median<10000000,'runs':[{k:v for k,v in r.items() if k!='_rc'} for r in runs]})
rc_pass=len(rows)==6 and all(c['pass'] for c in rows)
two_x=[c for c in rows if c['heap_ratio']==2];two_x_pass=len(two_x)==3 and all(c['completion_pass'] for c in two_x)
result={'two_x_completion_pass':two_x_pass,'measurement_gate_pass':rc_pass and two_x_pass,'scope':'RC-only gate supplement; raw metrics unchanged; no diagnostic samples included','threshold_ns_strictly_below':10000000,'minimum_rc_pauses_per_run':args.minimum_rc_pauses,'quantile_method':'nearest rank','rc_gate_pass':rc_pass,'cells':rows,'overall_go_not_determined':'Correctness controls, two-hour stress and other protocol gates require independent review; this file cannot establish overall go.'}
with args.output.open('x') as f:f.write(json.dumps(result,indent=2)+'\n')
print(json.dumps({'rc_gate_pass':result['rc_gate_pass'],'output':str(args.output)}))
