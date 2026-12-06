"""Explicit candidate diagnostic controls or one two-hour ungated stress process.

Preparation alone has no side effects. Execution requires a new --label and selection JSON.
"""
import argparse,datetime,hashlib,json,re,subprocess
from pathlib import Path
P=Path(__file__).resolve().parent;O=P.parent/'lxr-concurrent-stress-s7yyir93'
a=argparse.ArgumentParser();a.add_argument('--selection',type=Path,required=True);a.add_argument('--label',required=True);a.add_argument('--case',choices=['controls','stress','soft'],required=True);a.add_argument('--profile',choices=['debug','release']);a.add_argument('--seed',type=int);a.add_argument('--controls-summary',type=Path);args=a.parse_args()
assert re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',args.label)
s=json.loads(args.selection.read_text());assert s['stage'] in ('diagnostic_candidate','final_combined')
C=json.loads((O/'config.json').read_text());native_host=Path(s['native_receipt_host']).resolve();n=json.loads(native_host.read_text())
assert n['art_host']==s['art_host'] and n['output_host']==s['output_host']
def inside(path):return '/round/'+str(Path(path).resolve().relative_to(P))
normalized={'native_receipt':inside(native_host),'collector_profiles':inside(s['collector_profiles_host']),'stage':s['stage']}
if args.case=='stress':
 assert s['stage']=='final_combined','Stress must exercise final combined correctness + metadata candidate'
 assert args.profile == 'release' and args.seed is not None and args.controls_summary, 'Two-hour stress requires release diagnostic profile, explicit seed and matching controls'
 control=json.loads(args.controls_summary.read_text());assert control['status']=='passed' and control['completed']==48
 # Controls must have used exactly this candidate native receipt and selected profiles.
 native_hash=hashlib.sha256(native_host.read_bytes()).hexdigest()
 for row in control['runs']:
  assert row['native_receipt_sha256']==native_hash
  profile=json.loads((Path(s['collector_profiles_host'])/row['variant']/'receipt.json').read_text())
  assert row['collector_sha256']==profile['sha256']
record=P/(args.label+'-launch.json');assert not record.exists()
normalized_path=P/(args.label+'-selection.json');assert not normalized_path.exists();normalized_path.write_text(json.dumps(normalized,indent=2)+'\n')
name='lxr-bounded-'+args.label
cmd=['docker','run','--rm','--init','--pull=never','--network=none','--ulimit','core=0','--name',name,'--workdir','/src']
fixture=O/'dex/classes.dex' if args.case=='controls' else O/'closeout/build-v1/dex/classes.dex'
mounts=[(C['source'],'/src',True),(s['art_host'],'/src/art',True),(s['output_host'],C['container_output'],True),(str(O),'/baseline',True),(str(P),'/round',False),(str(P/'harness-record'),'/record',False),(C['root']+'/tools','/tools',True),(str(O/'boot-images-v4/generated/javalib'),C['container_output']+'/host/linux-x86/apex/art_boot_images/javalib',True),(str(fixture),'/record/dex/classes.dex',True),(str(O/'closeout/build-v1'),'/record/closeout/build-v1',True)]
for src,dst,ro in mounts:cmd+=['--mount','type=bind,src='+src+',dst='+dst+(',readonly' if ro else '')]
if args.case=='controls':inner=['python3','-u','/record/closeout/run_candidate_controls.py',inside(normalized_path),args.label];timeout=12000
else:
 assert args.profile and args.seed is not None, 'Supply profile and seed explicitly'
 inner=['python3','-u','/record/closeout/run_fixture.py',args.label,'--build','build-v1','--case',args.case,'--profile',args.profile,'--seconds','7200' if args.case=='stress' else '120','--seed',str(args.seed),'--native-receipt',normalized['native_receipt'],'--collector-profiles',normalized['collector_profiles']];timeout=7800 if args.case=='stress' else 600
cmd += [C['image'],'timeout','--kill-after=10s',str(timeout)+'s',*inner]
row={'status':'starting','case':args.case,'selection':s,'argv':cmd,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'seconds_requested':7200 if args.case=='stress' else None,'scope':'diagnostic correctness only; two-hour release uses legacy Java pilot duration label, not eight-hour acceptance'}
def save():record.write_text(json.dumps(row,indent=2)+'\n')
save()
try:
 assert not subprocess.check_output(['docker','ps','-q'],text=True,timeout=30).strip()
 with (P/(args.label+'-launch.log')).open('x') as log:result=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=timeout+60)
 row['exit_code']=result.returncode;assert result.returncode==0,'Correctness run failed; preserve logs, no automatic retry'
 row['status']='passed'
except BaseException as error:
 row.update(status='failed',error=repr(error))
 subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30)
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'candidate_correctness','label':args.label,'error':repr(error),'status':'open'})+'\n')
 raise
finally:save()
