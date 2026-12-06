"""Rank actual exclusive RC contributors; reject missing or unbalanced profiles."""
import argparse,json,statistics
from collections import defaultdict
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('logs',nargs='+');p.add_argument('--output',required=True);a=p.parse_args()
all_rows=defaultdict(lambda:{'cpu_ns':0,'wall_ns':0,'calls':0,'units':0});reports=[];total_pauses=0;total_cpu=0
for name in a.logs:
 path=Path(name);lines=path.read_text().splitlines();pauses={};profiles=defaultdict(list);window={}
 for line in lines:
  if 'LXR_MEAS_PAUSE ' in line:
   fields=dict(x.split('=',1) for x in line.split('LXR_MEAS_PAUSE ',1)[1].split());pauses[int(fields['id'])]={k:int(v) for k,v in fields.items() if v.lstrip('-').isdigit()}
  if 'LXR_PROFILE ' in line:
   row=json.loads(line.split('LXR_PROFILE ',1)[1]);profiles[row['pause']].append(row)
  if 'SIGNAL_WINDOW ' in line:
   f=dict(x.split('=',1) for x in line.split('SIGNAL_WINDOW ',1)[1].split());window[int(f['stage'])]=int(f['wall_ns'])
 assert set(window)=={1,2},('missing native window',path)
 selected=[];groups=defaultdict(int)
 for id,pause in pauses.items():
  rows=profiles[id];assert rows,('missing profile',path,id)
  assert sum(r['exclusive_cpu_ns'] for r in rows)==pause['cpu_ns'],('CPU attribution mismatch',path,id)
  assert sum(r['exclusive_wall_ns'] for r in rows)==pause['wall_ns'],('wall attribution mismatch',path,id)
  if pause['kind']!=1 or pause['start_wall_ns']<window[1] or pause['end_wall_ns']>window[2]:continue
  selected.append(pause);total_cpu+=pause['cpu_ns']
  for r in rows:
   out=all_rows[r['scope']];out['cpu_ns']+=r['exclusive_cpu_ns'];out['wall_ns']+=r['exclusive_wall_ns'];out['calls']+=r['calls'];out['units']+=r['units'];groups[r['scope']]+=r['exclusive_cpu_ns']
 assert selected,('no fully contained timed RC pauses',path)
 total_pauses+=len(selected);reports.append({'log':str(path),'timed_rc_pauses':len(selected),'rc_cpu_p50_ns':statistics.median(x['cpu_ns'] for x in selected),'top5_exclusive_cpu_ns':sorted(groups.items(),key=lambda x:x[1],reverse=True)[:5],'all_pauses_balanced':True})
rank=[]
for name,row in sorted(all_rows.items(),key=lambda kv:kv[1]['cpu_ns'],reverse=True):
 rank.append(dict(scope=name,**row,mean_cpu_ns_per_rc=row['cpu_ns']/total_pauses,cpu_fraction=row['cpu_ns']/total_cpu))
Path(a.output).write_text(json.dumps({'status':'passed','scope':'diagnostic_profile_only','timed_rc_pauses':total_pauses,'total_rc_cpu_ns':total_cpu,'top5':rank[:5],'all_contributors':rank,'runs':reports,'caveats':['Current worker CPU only, not mutator or all-thread CPU.','Exclusive scopes sum exactly to saved pause CPU and wall timestamps.','Profiler bookkeeping is included; this is attribution, not an accepted performance result.','Scope units have scope-specific meanings; packet units default to zero.']},indent=2)+'\n')
print(json.dumps({'rc_pauses':total_pauses,'top5':rank[:5]},indent=2))
