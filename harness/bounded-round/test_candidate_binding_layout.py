from pathlib import Path
import json,subprocess,time,datetime,re
P=Path(__file__).resolve().parent;cmd=json.loads((P/'candidate-binding-layout-command.json').read_text())['argv'];record=P/'candidate-binding-layout.json';assert not record.exists();row={'status':'running','argv':cmd,'started_ns':time.time_ns()}
def save():record.write_text(json.dumps(row,indent=2)+'\n')
save()
try:
 with (P/'candidate-binding-layout.log').open('x') as f:r=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=1860)
 row['exit_code']=r.returncode;text=(P/'candidate-binding-layout.log').read_text();assert r.returncode==0 and re.search(r'test result: ok\. 1 passed; 0 failed;',text),'layout execution failed or selected wrong count';row['status']='passed'
except BaseException as e:
 row.update(status='failed',error=repr(e))
 with (P/'failures.jsonl').open('a') as f:f.write(json.dumps({'category':'candidate_binding_layout','error':repr(e),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
 raise
finally:row['ended_ns']=time.time_ns();save()
print('candidate binding layout passed',flush=True)
