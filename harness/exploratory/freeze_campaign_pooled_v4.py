"""Freeze equal requested heaps from measured graph/boot allowances before samples."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path

P = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--stock-receipt', type=Path, required=True)
args = parser.parse_args()
assert args.stock_receipt.is_file()
manifest_path = P / 'campaign-v4/manifest.json'
assert not manifest_path.exists(), 'Do not replace a frozen campaign'
plan = json.loads((P / 'campaign-v4/planned-order.json').read_text())
calibrations = []
for collector in ['LXR', 'MS']:
    for workload in ['churn', 'list', 'cache']:
        path = P / 'runs' / f'{collector.lower()}-{workload}-calibration-v4' / 'run.json'
        row = json.loads(path.read_text())
        assert row['status'] == 'passed' and row['configuration']['calibrate']
        assert row['setup']['logging_preallocated'] is True
        assert row['configuration']['context'] == '/measurement/runtime-context-v4.json'
        assert row['configuration']['collector'] == collector
        assert row['configuration']['workload'] == workload
        assert row['configuration']['live'] == plan['live_nodes']
        assert row['configuration']['payload'] == plan['payload_bytes']
        calibrations.append({'collector': collector, 'workload': workload,
                             'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                             **row['calibration']})
graph = max(row['aligned_graph_bytes'] for row in calibrations)
bootstrap = max(row['baseline_managed_bytes'] for row in calibrations)
basis = ((graph + bootstrap + 4095) // 4096) * 4096
for sample in plan['samples']:
    sample['heap_bytes'] = basis * sample['heap_ratio']
    sample['heap_mib'] = sample['heap_bytes'] / 1024 / 1024
    assert not (P / (sample['label'] + '-launch.json')).exists()
sources = ['sample_runner_pooled_v4.py', 'run_campaign_pooled_v4.py', 'freeze_campaign_pooled_v4.py', 'pooled_container.py', 'sample_runner.py']
plan.update(execution_mode='fresh_processes_in_two_persistent_collector_containers',
            fresh_process_scope='Ten fresh ART processes per cell, not ten fresh containers. Fresh Python interpreter and unique temporary ANDROID_DATA for every sample. Containers persist; container and filesystem caches may carry over.',
            pooled_source_sha256={name: hashlib.sha256((P / name).read_bytes()).hexdigest() for name in sources},
            launcher_sha256=hashlib.sha256((P / 'run_campaign_pooled_v4.py').read_bytes()).hexdigest(),
            layout_sha256=hashlib.sha256((P / 'pooled_container.py').read_bytes()).hexdigest(),
            status='frozen', frozen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            calibrations=calibrations, live_basis_bytes=basis,
            live_basis_components={'maximum_aligned_graph_bytes': graph,
                                   'maximum_empty_post_full_charged_bootstrap_allowance': bootstrap,
                                   'rounding_bytes': 4096},
            live_basis_scope='Common conservative live-heap estimate, not a proven minimal executable heap; excludes boot-image mappings. Charged bootstrap allowance includes collector accounting overhead.',
            heap_accounting_caveat='Equal requested caps: LXR charges estimated side metadata; stock MS bounds managed allocation footprint. Not equal total footprint or available object capacity.',
            runner_sha256=hashlib.sha256((P / 'sample_runner_pooled_v4.py').read_bytes()).hexdigest(),
            context_sha256=hashlib.sha256((P / 'runtime-context-v4.json').read_bytes()).hexdigest(),
            stock_receipt={'path': str(args.stock_receipt.resolve()),
                           'sha256': hashlib.sha256(args.stock_receipt.read_bytes()).hexdigest()},
            measurement_collector_receipt=json.loads((P / 'collector-measurement-v3-release/receipt.json').read_text()))
manifest_path.write_text(json.dumps(plan, indent=2) + '\n')
print(json.dumps({'manifest': str(manifest_path), 'basis_bytes': basis,
                  'heaps_mib': [basis * ratio / 1048576 for ratio in (2, 4)]}))
