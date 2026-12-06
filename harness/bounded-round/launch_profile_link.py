"""Host launch for parameterized diagnostic/sanity/measurement linking after build."""
import argparse,hashlib,json,subprocess
from pathlib import Path
P=Path(__file__).resolve().parent;O=P.parent/'lxr-concurrent-stress-s7yyir93'
a=argparse.ArgumentParser();a.add_argument('--native-receipt',type=Path,required=True);a.add_argument('--rust-receipt',type=Path,required=True);a.add_argument('--output-dir',type=Path,required=True);a.add_argument('--purpose',choices=['diagnostic','measurement','sanity'],required=True);args=a.parse_args()
n=json.loads(args.native_receipt.read_text());assert n['status']=='built';assert not args.output_dir.exists()
b=json.loads(Path(n['native_build_receipt']).read_text());assert b['status']=='built' and hashlib.sha256(Path(n['native_build_receipt']).read_bytes()).hexdigest()==n['native_build_receipt_sha256']
assert not subprocess.check_output(['docker','ps','-q'],text=True,timeout=30).strip(),'Do not link while native/Rust builds or runtime containers are active'
def inside(path):return '/round/'+str(Path(path).resolve().relative_to(P))
launch_label=str(args.output_dir.resolve().relative_to(P)).replace('/','-')
c=json.loads((O/'config.json').read_text());cmd=['docker','run','--rm','--init','--pull=never','--network=none','--ulimit','core=0','--name','lxr-link-'+launch_label,'--workdir','/src']
for src,dst,ro in [(c['source'],'/src',True),(n['art_host'],'/src/art',True),(n['output_host'],c['container_output'],True),(str(O),'/baseline',True),(str(P),'/round',False)]:cmd+=['--mount','type=bind,src='+src+',dst='+dst+(',readonly' if ro else '')]
cmd += [c['image'],'python3','/round/link_collector_profile.py','--native-receipt',inside(args.native_receipt),'--rust-receipt',inside(args.rust_receipt),'--output-dir',inside(args.output_dir),'--purpose',args.purpose]
record=P/(launch_label+'-link-launch.json');assert not record.exists();record.write_text(json.dumps({'argv':cmd,'status':'launching'},indent=2)+'\n')
row={'argv':cmd,'status':'running'}
try:
 with (P/(launch_label+'-link.log')).open('x') as log:
  result=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=600)
 row['exit_code']=result.returncode;assert result.returncode==0
 row['status']='passed'
except BaseException as error:
 row.update(status='failed',error=repr(error))
 subprocess.run(['docker','rm','-f','lxr-link-'+launch_label],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30)
 raise
finally:record.write_text(json.dumps(row,indent=2)+'\n')
