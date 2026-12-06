"""Launch existing reference/barrier regression controls on the corrected candidate."""
import datetime, json, subprocess, sys, time
from pathlib import Path
D=Path(__file__).resolve().parent; O=D.parent
C=json.loads((O/'config.json').read_text()); N=json.loads((D/'native-fix-v2-receipt.json').read_text())
label=sys.argv[1]
record=D/(label+'.json'); assert not record.exists()
cmd=['docker','run','--rm','--init','--pull=never','--network=none','--ulimit','core=0',
     '--name',O.name+'-'+label,'--workdir','/src']
for source,target,ro in [(C['source'],'/src',True),(N['art_host'],'/src/art',True),
    (N['output_host'],C['container_output'],True),(str(O),'/record',False),
    (C['root']+'/tools','/tools',True),(str(O/'boot-images-v4/generated/javalib'),
    C['container_output']+'/host/linux-x86/apex/art_boot_images/javalib',True)]:
    cmd+=['--mount','type=bind,src='+source+',dst='+target+(',readonly' if ro else '')]
cmd += [C['image'],'timeout','--kill-after=10s','900s','python3','-u','/record/closeout/run_reference_fix_controls_v2.py',label]
row={'status':'running','argv':cmd,'started_ns':time.time_ns()}
def save(): record.write_text(json.dumps(row,indent=2)+'\n')
save()
try:
    with (D/(label+'.log')).open('x') as log:
        code=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=960).returncode
    row['exit_code']=code
    assert code==0,'regression controls failed'
    row['status']='passed'
except BaseException as e:
    row.update(status='failed',error=repr(e))
    with (O/'failures.jsonl').open('a') as f:
        f.write(json.dumps({'id':'CLOSEOUT-CONTROLS-'+label,'category':'regression','status':'open','summary':repr(e),
              'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
    raise
finally:
    row['ended_ns']=time.time_ns();save()
print('Corrected reference/barrier controls passed',flush=True)
