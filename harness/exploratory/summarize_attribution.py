"""Summarize separate diagnostic runs, preserving nested scopes and counter bounds."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

P = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('labels', nargs='+')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
results = []
for label in args.labels:
    directory = P / 'runs' / label
    run = json.loads((directory / 'run.json').read_text())
    lines = (directory / 'stderr.log').read_text().splitlines()
    records = []
    for line in lines:
        if line.startswith(('LXR_MEAS_DETAIL ', 'LXR_MEAS_PAUSE ')):
            item = dict(re.findall(r'(\w+)=([^\s]+)', line))
            for key, value in list(item.items()):
                if re.fullmatch(r'-?\d+', value):
                    item[key] = int(value)
            item['record_type'] = line.split()[0]
            records.append(item)
    result = {'label': label, 'status': run['status'], 'diagnostic_only': True,
              'raw_logs': str(directory / 'stderr.log')}
    if run['status'] != 'passed':
        result.update(error=run.get('error'), timed_attribution_available=False,
                      pre_timing_oom=not any('SIGNAL_WINDOW stage=1' in s for s in lines)
                          and any('OutOfMemoryError' in s for s in lines))
        results.append(result)
        continue
    begin, end = run['native_window']['begin'], run['native_window']['end']
    included = [r for r in records if 'start_wall_ns' in r
                and begin[0] <= r['start_wall_ns'] <= r['end_wall_ns'] <= end[0]]
    phase_cpu = Counter()
    phase_count = Counter()
    scopes = defaultdict(lambda: {'calls': 0, 'cpu_ns': 0, 'wall_ns': 0, 'count_sum': 0, 'by_kind': {}})
    for r in included:
        if r['record_type'] == 'LXR_MEAS_PAUSE':
            phase_cpu[r['kind']] += r['cpu_ns']
            phase_count[r['kind']] += 1
        else:
            scope = scopes[r['scope']]
            scope['calls'] += 1
            scope['cpu_ns'] += r['cpu_ns']
            scope['wall_ns'] += r['wall_ns']
            scope['count_sum'] += r['count']
            scope['count_unit'] = r['count_unit']
            group = scope['by_kind'].setdefault(r['kind'], {'cpu_ns': 0, 'calls': 0})
            group['cpu_ns'] += r['cpu_ns']
            group['calls'] += 1
    counter_results = {}
    for scope, keys in [('barrier_abi_cumulative', ['write_pre_calls', 'array_copy_pre_calls', 'weak_load_calls']),
                        ('core_enqueue_node_cumulative', ['image_root_skips', 'logged_or_lost_claim_returns', 'slow_entered'])]:
        snapshots = sorted([r for r in records if r.get('scope') == scope], key=lambda r: r['snapshot_wall_ns'])
        before = [r for r in snapshots if r['snapshot_wall_ns'] <= begin[0]]
        inside = [r for r in snapshots if begin[0] <= r['snapshot_wall_ns'] <= end[0]]
        after = [r for r in snapshots if r['snapshot_wall_ns'] >= end[0]]
        counter_results[scope] = {'scope': 'partial entry coverage, counts only; no barrier CPU inference',
            'process_lifetime_final': {k: snapshots[-1][k] for k in keys} if snapshots else None,
            'approximate_timed_count_bounds_from_snapshots': {k: {
                'lower': max(0, inside[-1][k] - inside[0][k]) if len(inside) >= 2 else 0,
                'upper': after[0][k] - before[-1][k] if before and after else None
            } for k in keys}, 'snapshot_count': len(snapshots)}
    gc_cpu_ns = round(run['metrics']['gc_cpu_seconds'] * 1e9)
    result.update(timed_attribution_available=True, gc_worker_cpu_ns=gc_cpu_ns,
                  process_cpu_ns=end[1] - begin[1], pause_cpu_ns_by_kind=dict(phase_cpu),
                  pause_counts_by_kind=dict(phase_count), detail_scopes=dict(scopes),
                  worker_cpu_outside_contained_pauses_ns=gc_cpu_ns - sum(phase_cpu.values()),
                  barrier_counters=counter_results)
    results.append(result)
output = {'scope': 'separate instrumented diagnostic runs, not the10-process measurement cells',
          'notes': ['RC pause CPU includes native-owner rescan and root callbacks; do not sum nested costs.',
                    'finalmark_all_object_enumeration is nested inside finalmark_discover_marked_references, itself inside Final pause.',
                    'No Final scope records means Final was not observed in that timed window, not that Final is free.',
                    'Cumulative counters are sampled after resume; exact timed counts unavailable. Approximate bounds use interior/exterior snapshots, with sequential clock/counter reads rather than an atomic boundary snapshot.',
                    'Core enqueue_node counts omit native/inline exits before reaching core; ABI counts are not slow-path counts.',
                    'Barrier CPU cost is unmeasured. Detail counters alter diagnostic mutator cost.'],
          'runs': results}
args.output.write_text(json.dumps(output, indent=2) + '\n')
print(args.output)
