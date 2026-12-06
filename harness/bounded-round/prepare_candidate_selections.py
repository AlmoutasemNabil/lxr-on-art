"""Prepare explicit diagnostic selection and optional pre-metadata OOM context after linking."""
import argparse,hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parent;B=P.parent/'lxr-exploratory-20261120'
a=argparse.ArgumentParser();a.add_argument('--native-receipt',type=Path,required=True);a.add_argument('--profiles',type=Path,required=True);a.add_argument('--stage',choices=['diagnostic_candidate','final_combined'],required=True);a.add_argument('--selection-output',type=Path,required=True);a.add_argument('--oom-context-output',type=Path);args=a.parse_args()
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
n=json.loads(args.native_receipt.read_text());assert n['status']=='built'
profiles=[]
for profile in ['debug','release']:
 r=json.loads((args.profiles/profile/'receipt.json').read_text());assert r['profile']==profile and r['purpose']=='diagnostic' and r['sanity_enabled'] and r['audit_enabled'];assert r['base_native_receipt_sha256']==sha(args.native_receipt)
 profiles.append(r)
assert profiles[0]['metadata_change_applied']==profiles[1]['metadata_change_applied']
if args.stage=='final_combined':assert profiles[0]['metadata_change_applied'] is True
selection={'stage':args.stage,'art_host':n['art_host'],'output_host':n['output_host'],'native_receipt_host':str(args.native_receipt.resolve()),'collector_profiles_host':str(args.profiles.resolve())}
with args.selection_output.open('x') as f:f.write(json.dumps(selection,indent=2)+'\n')
if args.oom_context_output:
 assert args.stage=='diagnostic_candidate' and profiles[0]['metadata_change_applied'] is False
 helper=json.loads((P/'native-metrics/lxr/receipt.json').read_text());assert helper['native_receipt_sha256']==sha(args.native_receipt)
 c=json.loads((B/'runtime-context-v4.json').read_text());c['diagnostic_scope']='pre-metadata OOM capture; never performance';c['native_receipt_host']=str(args.native_receipt.resolve());c['collectors']['LXR'].update(art_host=n['art_host'],output_host=n['output_host'],collector_receipt=str((args.profiles/'release/receipt.json').resolve().relative_to(P)),metrics_library='native-metrics/lxr/libsignal_metrics.so')
 with args.oom_context_output.open('x') as f:f.write(json.dumps(c,indent=2)+'\n')
