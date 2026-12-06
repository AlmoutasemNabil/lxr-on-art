#!/usr/bin/env python3
"""Summarize only manifest-selected runs; never substitute zero for missing metrics."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import statistics

METRICS = ('wall_seconds', 'process_cpu_seconds', 'gc_cpu_share', 'peak_rss_kib')
REQUIRED = ('label', 'collector', 'workload', 'heap_ratio', 'heap_mib', 'replicate', 'seed')


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def percentile(values, fraction):
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)] if values else None


def summarize(manifest, runs_dir):
    samples = manifest['samples']
    if not isinstance(samples, list) or not samples:
        raise ValueError('Manifest samples must be a nonempty list')
    labels = set()
    for sample in samples:
        for key in REQUIRED:
            if key not in sample:
                raise ValueError(f'Missing manifest field: {key}')
        label = sample['label']
        if not isinstance(label, str) or not label or Path(label).name != label or label in ('.', '..') or label in labels:
            raise ValueError(f'Unsafe or duplicate sample label: {label!r}')
        labels.add(label)
    collectors = sorted({s['collector'] for s in samples})
    cells = defaultdict(list)
    pairs = defaultdict(list)
    records = []
    for sample in samples:
        directory = runs_dir / sample['label']
        path = directory / 'run.json'
        entry = {'sample': sample, 'run_path': str(path), 'state': 'missing', 'issues': []}
        try:
            run = json.loads(path.read_text())
            if not isinstance(run, dict):
                raise ValueError('run.json is not an object')
        except FileNotFoundError:
            run = {}
        except (ValueError, OSError) as error:
            run = {}
            entry.update(state='invalid', issues=[f'Cannot read run record: {error}'])
        else:
            entry['run_status'] = run.get('status')
            entry['state'] = 'passed' if run.get('status') == 'passed' else ('failed' if run.get('status') == 'failed' else 'incomplete')
            configuration = run.get('configuration') or {}
            for field in ('label', 'collector', 'workload', 'heap_mib', 'seed'):
                if configuration.get(field) != sample[field]:
                    entry['issues'].append(f'Configuration mismatch: {field}')
            if entry['issues'] and entry['state'] == 'passed':
                entry['state'] = 'invalid'
        if entry['state'] == 'failed':
            text = str(run.get('error', ''))
            try:
                text += '\n' + (directory / 'stderr.log').read_text(errors='replace')
            except OSError:
                pass
            fatal = re.search(r'Fatal|Check failed|panic|sanitizer|SIG(?:SEGV|ABRT|BUS|ILL)|Abort message|error=mmap', text, re.I)
            capacity = (run.get('exit_code') == 1 and fatal is None
                        and 'Exception in thread "main" java.lang.OutOfMemoryError' in text)
            entry['failure_category'] = 'oom' if capacity else 'other_failure'
            entry['error'] = run.get('error')
        entry['metrics'] = run.get('metrics') if isinstance(run.get('metrics'), dict) else {}
        entry['endpoint'] = run.get('endpoint') if isinstance(run.get('endpoint'), dict) else {}
        entry['directory'] = directory
        records.append(entry)
        cells[(sample['workload'], sample['heap_ratio'], sample['heap_mib'], sample['collector'])].append(entry)
        pairs[(sample['workload'], sample['heap_ratio'], sample['replicate'])].append(entry)

    cell_rows = []
    for key, entries in sorted(cells.items(), key=lambda item: tuple(map(str, item[0]))):
        valid = [e for e in entries if e['state'] == 'passed']
        row = dict(zip(('workload', 'heap_ratio', 'heap_mib', 'collector'), key))
        row.update(expected=len(entries), **{state: sum(e['state'] == state for e in entries) for state in ('passed', 'failed', 'missing', 'invalid', 'incomplete')})
        row['failure_categories'] = dict(Counter(e['failure_category'] for e in entries if 'failure_category' in e))
        row['metrics'] = {}
        for metric in METRICS:
            values = [e['metrics'][metric] for e in valid if number(e['metrics'].get(metric))]
            row['metrics'][metric] = {'n': len(values), 'missing_passed': len(valid) - len(values), 'median': statistics.median(values) if values else None}
            if metric == 'wall_seconds':
                row['metrics'][metric].update(min=min(values) if values else None, max=max(values) if values else None)
        pauses = []
        contributing = 0
        missing_pauses = 0
        kinds = Counter()
        kind_runs = 0
        for entry in valid:
            metrics = entry['metrics']
            values = metrics.get('pauses_ns')
            if isinstance(values, list) and all(number(v) for v in values):
                pauses.extend(values)
                contributing += 1
                if metrics.get('pause_count') is not None and metrics['pause_count'] != len(values):
                    entry['issues'].append('pause_count differs from pauses_ns length')
            else:
                missing_pauses += 1
            phases = metrics.get('lxr_pause_phases')
            if entry['sample']['collector'] == 'LXR' and isinstance(phases, list):
                for phase in phases:
                    if isinstance(phase, dict) and phase.get('kind') is not None:
                        kinds[f"LXR kind={phase['kind']}"] += 1
                kind_runs += 1
            elif entry['sample']['collector'] != 'LXR':
                try:
                    lines = (entry['directory'] / 'stderr.log').read_text(errors='replace').splitlines()
                except OSError:
                    continue
                markers = [i for i, line in enumerate(lines) if line.startswith('SIGNAL_WINDOW ')]
                if len(markers) == 2 and 'stage=1' in lines[markers[0]] and 'stage=2' in lines[markers[1]]:
                    for line in lines[markers[0] + 1:markers[1]]:
                        if ' GC freed ' in line:
                            prefix = line.split(' GC freed ', 1)[0]
                            match = re.search(r'\b(Alloc|Background|Explicit|NativeAlloc|CollectorTransition|HomogeneousSpaceCompact|HeapTrim|DisableMovingGc|Instrumentation|Debugger)\b.*$', prefix)
                            kinds[match.group(0) if match else 'unclassified stock GC'] += 1
                    kind_runs += 1
        row['pauses'] = {'scope': 'individual pauses pooled across passed runs in this cell; runs with more pauses have more weight', 'quantile_method': 'nearest_rank', 'contributing_runs': contributing, 'missing_passed_runs': missing_pauses, 'count': len(pauses), 'p50_ns': percentile(pauses, .5), 'p99_ns': percentile(pauses, .99), 'max_ns': max(pauses) if pauses else None}
        row['gc_kind_counts'] = dict(sorted(kinds.items())) if kind_runs else None
        row['gc_kind_scope'] = 'LXR pause-phase records by numeric kind; stock GC log lines between native window markers (not necessarily one pause per GC)'
        row['gc_kind_contributing_runs'] = kind_runs
        row['rss_scopes'] = sorted({str(e['metrics'].get('rss_scope', 'unspecified')) for e in valid})
        row['issues'] = [{'label': e['sample']['label'], 'issues': e['issues']} for e in entries if e['issues']]
        cell_rows.append(row)

    comparisons = []
    for key, entries in sorted(pairs.items(), key=lambda item: tuple(map(str, item[0]))):
        by_collector = defaultdict(list)
        for entry in entries:
            by_collector[entry['sample']['collector']].append(entry)
        checksums = {}
        reasons = []
        seeds = {e['sample']['seed'] for e in entries}
        if len(seeds) != 1:
            reasons.append('Manifest seeds differ')
        for collector in collectors:
            group = by_collector.get(collector, [])
            if len(group) != 1:
                reasons.append(f'{collector}: expected one manifest sample, found {len(group)}')
                continue
            entry = group[0]
            checksum = entry['endpoint'].get('consumed_checksum')
            if entry['state'] != 'passed' or checksum is None:
                reasons.append(f"{collector}: {entry['state']} or missing endpoint checksum")
            else:
                checksums[collector] = checksum
                if entry['metrics'].get('checksum') is not None and entry['metrics']['checksum'] != checksum:
                    reasons.append(f'{collector}: metric and endpoint checksums disagree')
        status = 'incomplete' if reasons else ('matched' if len(collectors) >= 2 and len(set(checksums.values())) == 1 else ('mismatched' if len(collectors) >= 2 else 'unpaired'))
        comparisons.append(dict(zip(('workload', 'heap_ratio', 'replicate'), key), status=status, seeds=sorted(seeds), checksums=checksums, reasons=reasons))
    counts = {state: sum(e['state'] == state for e in records) for state in ('passed', 'failed', 'missing', 'invalid', 'incomplete')}
    warnings = ['Exploratory container measurements only; these summaries do not establish a collector performance claim.', 'RSS is the median process high-water reading through the end-of-timing snapshot, including startup/warmup; not timed-window-only peak or full-process shutdown RSS.', 'GC CPU share is the median of per-run GC CPU / process CPU ratios; pause percentiles pool individual pauses, not run percentiles.']
    if any(e['state'] != 'passed' for e in records) or any(c['status'] != 'matched' for c in comparisons) or any(c['issues'] or any(v['missing_passed'] for v in c['metrics'].values()) or c['pauses']['missing_passed_runs'] for c in cell_rows):
        warnings.append('Some cells lack complete paired evidence. Do not infer relative timing or RSS for those cells; restrict comparisons to complete checksum-matched cells and this exploratory configuration.')
    return {'schema': 1, 'expected_samples': len(samples), 'counts': counts, 'warnings': warnings, 'cells': cell_rows, 'checksum_comparisons': comparisons, 'failures_and_missing': [{'label': e['sample']['label'], 'state': e['state'], 'category': e.get('failure_category'), 'error': e.get('error'), 'issues': e['issues']} for e in records if e['state'] != 'passed']}


def markdown(summary):
    def fmt(value):
        return '—' if value is None else f'{value:.6g}'
    lines = ['# Manifest-selected run summary', '', *[f'> {warning}' for warning in summary['warnings']], '', 'Counts: ' + json.dumps(summary['counts'], sort_keys=True), '', '| Workload | Heap ratio | MiB | Collector | Passed / expected | Failed / missing / invalid / incomplete | Wall median [min, max] s | Process CPU median s | GC CPU share median | RSS median KiB | Pooled pause p50 / p99 / max ms (n) |', '|---|---|---|---|---|---|---|---|---|---|---|']
    for cell in summary['cells']:
        m = cell['metrics']; w = m['wall_seconds']; p = cell['pauses']
        pause = ' / '.join(fmt(p[key] / 1e6 if p[key] is not None else None) for key in ('p50_ns', 'p99_ns', 'max_ns'))
        lines.append(f"| {cell['workload']} | {cell['heap_ratio']} | {cell['heap_mib']} | {cell['collector']} | {cell['passed']} / {cell['expected']} | {cell['failed']} / {cell['missing']} / {cell['invalid']} / {cell['incomplete']} | {fmt(w['median'])} [{fmt(w['min'])}, {fmt(w['max'])}] | {fmt(m['process_cpu_seconds']['median'])} | {fmt(m['gc_cpu_share']['median'])} | {fmt(m['peak_rss_kib']['median'])} | {pause} ({p['count']}) |")
    lines += ['', 'Pause scope: individual pauses pooled across passed runs within each cell; runs with more pauses have more weight. Quantiles use nearest rank. Missing values are shown as —. Per-metric sample counts and missing counts are in summary.json.', '', 'GC kind counts (LXR pause phases; stock collection log lines within markers):', '']
    for cell in summary['cells']:
        lines.append(f"- {cell['workload']} / {cell['heap_ratio']} / {cell['collector']}: {json.dumps(cell['gc_kind_counts'], sort_keys=True)}; contributing runs {cell['gc_kind_contributing_runs']}/{cell['passed']}.")
    lines += ['', 'Endpoint checksum pairs (workload, heap ratio, replicate):', '']
    for pair in summary['checksum_comparisons']:
        lines.append(f"- {pair['workload']} / {pair['heap_ratio']} / {pair['replicate']}: **{pair['status']}**; checksums {json.dumps(pair['checksums'], sort_keys=True)}" + ('; ' + '; '.join(pair['reasons']) if pair['reasons'] else '') + '.')
    for entry in summary['failures_and_missing']:
        lines.append(f"- {entry['label']}: {entry['state']} ({entry['category'] or 'not classified'}); {entry['error'] or '; '.join(entry['issues']) or 'no completed record'}.")
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--runs-dir', type=Path, default=Path(__file__).resolve().parent / 'runs')
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    summary = summarize(json.loads(args.manifest.read_text()), args.runs_dir)
    summary['manifest_path'] = str(args.manifest.resolve())
    summary['runs_dir'] = str(args.runs_dir.resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n')
    (args.output_dir / 'summary.md').write_text(markdown(summary))
    print(json.dumps({'output_dir': str(args.output_dir), 'counts': summary['counts']}))


if __name__ == '__main__':
    main()
