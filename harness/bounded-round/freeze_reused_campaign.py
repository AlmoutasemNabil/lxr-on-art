"""Freeze the same 120 processes, seeds/order/work and old heap caps; no recalibration."""
import argparse,datetime,hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parent;B=P.parent/'lxr-exploratory-20261120'
a=argparse.ArgumentParser();a.add_argument('--candidate-context',type=Path,required=True);args=a.parse_args()
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
context=json.loads(args.candidate_context.read_text());old=json.loads((B/'runtime-context-v4.json').read_text())
assert context['benchmark']=='benchmark-v4' and context['collectors']['MS']==old['collectors']['MS']
for key in ('image','source','old_record','tools','cpus'):assert context[key]==old[key]
assert context['collectors']['LXR']['collector_receipt']!=old['collectors']['LXR']['collector_receipt'],'Explicit new measurement receipt required'
receipt=P/context['collectors']['LXR']['collector_receipt'];collector=json.loads(receipt.read_text())
assert collector['profile']=='release' and collector['sanity_enabled'] is False and collector['audit_enabled'] is False
assert collector['metadata_change_applied'] is True and collector['oom_diagnostics_compiled'] is False
assert collector['purpose']=='measurement' and set(collector['rust_features'])=={'headless_host_trial','headless_concurrent'}
assert 'headless_measurement_detail' not in collector['rust_features']
manifest_path=P/'campaign/manifest.json';assert not manifest_path.exists()
context_path=P/'runtime-context-candidate.json'
if args.candidate_context.resolve()!=context_path:
 assert not context_path.exists();context_path.write_text(json.dumps(context,indent=2)+'\n')
plan=json.loads((P/'campaign/planned-order.json').read_text());baseline=json.loads((B/'campaign-v4/manifest.json').read_text())
assert len(plan['samples'])==120
for sample,previous in zip(plan['samples'],baseline['samples']):
 assert {k:v for k,v in sample.items() if k!='label'}=={k:v for k,v in previous.items() if k!='label'}
 assert not (P/(sample['label']+'-launch.json')).exists() and not (P/'runs'/sample['label']).exists()
assert plan['live_basis_bytes']==4317184
files=['sample_runner_pooled_v4.py','run_campaign_pooled_v4.py','pooled_container.py','sample_runner.py','freeze_reused_campaign.py']
plan.update(status='frozen',frozen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),execution_mode='fresh_processes_in_two_persistent_collector_containers',pooled_source_sha256={name:sha(P/name) for name in files},runner_sha256=sha(P/'sample_runner_pooled_v4.py'),context_sha256=sha(context_path),measurement_collector_receipt=collector,baseline_benchmark_receipt_sha256=sha(B/'benchmark-v4/receipt.json'),heap_scope='Exact original caps; no recalibration to ease the gate')
manifest_path.write_text(json.dumps(plan,indent=2)+'\n')
print(manifest_path)
