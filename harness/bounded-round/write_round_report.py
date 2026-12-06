"""Render the bounded-round report from finished evidence; never change raw results."""
import datetime
import json
import re
from pathlib import Path

P = Path(__file__).resolve().parent
B = P.parent / 'lxr-exploratory-20261120'

def read(path):
    return json.loads(path.read_text())

def number(value, scale=1, digits=2):
    return '—' if value is None else f'{value / scale:.{digits}f}'

def format_prose(text):
    words = 'and|unchanged|below|three|complete|stage|versus|from|to|about|across|remained|controls|seed|All|checks|had|aligned|charged|for|at|a|The|Reported|the|cap|completion|affinity|Smallest'
    text = re.sub(r'\b(' + words + r')(?=\d)', r'\1 ', text)
    units = 'clean|deliberate|RC|Initial|Final|Full|unexpected|uncleared|data|metadata|used|reserved|available|free|ms|KiB|MiB|cycles|s'
    text = re.sub(r'(?<=\d)(' + units + r')\b', r' \1', text)
    for before, after in {
        'Phase1 regression': 'Phase 1 regression', 'controls:48': 'controls: 48',
        'stage,136': 'stage, 136', 'clean,22': 'clean, 22', '01;45,684': '01; 45,684',
        '+16,765': '+ 16,765', '+0Full': '+ 0 Full', 'checks:0': 'checks: 0',
        'failures,0': 'failures, 0', 'used,2,101': 'used, 2,101',
        'reserved,85': 'reserved, 85', '85collection-reserve': '85 collection-reserve',
        'pages(28': 'pages (28', '8-page(32': '8-page (32',
        'uninformative(allzero)': 'uninformative (all zero)',
        'cap,4,096': 'cap, 4,096', '->': '→ ', 'VM(userfaultfd)': 'VM (userfaultfd)',
    }.items():
        text = text.replace(before, after)
    return text

def scope_name(scope):
    if scope == 'native_owner_rescan':
        return 'Native-owner rescan'
    if 'ScanVmSpaceRootObjects' in scope:
        return 'Image-root object scanning'
    if 'ProcessIncs' in scope:
        return 'Mature increments/promotion' if ', 2>' in scope else 'Nursery increments/promotion'
    if 'ProcessDecs' in scope:
        return 'RC decrements'
    if 'FinishRC' in scope:
        return 'FinishRC retirement cleanup'
    return scope

def table(cells):
    lines = [
        '| Workload | Heap | Collector | Completed | Wall s | GC CPU % | Pause p50 / p99 / max ms | RSS MiB |',
        '|---|---:|---|---:|---:|---:|---:|---:|',
    ]
    for c in sorted(cells, key=lambda x: (['churn', 'list', 'cache'].index(x['workload']), x['heap_ratio'], x['collector'])):
        m, q = c['metrics'], c['pauses']
        pause = ' / '.join(number(q[k], 1e6) for k in ('p50_ns', 'p99_ns', 'max_ns'))
        lines.append(f"| {c['workload']} | {c['heap_ratio']}× | {c['collector']} | {c['passed']}/{c['expected']} | "
                     f"{number(m['wall_seconds']['median'])} | {number(m['gc_cpu_share']['median'], .01)} | "
                     f"{pause} | {number(m['peak_rss_kib']['median'], 1024)} |")
    return '\n'.join(lines)

def main():
    campaign = read(P / 'campaign/state.json')
    summary = read(P / 'campaign/summary/summary.json')
    gate = read(P / 'campaign/rc-gate.json')
    correctness = read(P / 'correctness-summary.json')
    sweep = read(P / 'minimum-heap-sweep-v2-state.json')
    old = read(B / 'campaign-v4/summary/summary.json')
    assert summary['expected_samples'] == 120
    assert sum(summary['counts'].values()) == 120
    assert not any(summary['counts'][k] for k in ('missing', 'invalid', 'incomplete'))
    assert correctness['status'] == 'passed'
    assert not gate['measurement_gate_pass'], 'Reassess report wording if the recorded gate unexpectedly passes'
    assert sweep['status'] == 'complete', 'Report incomplete search explicitly before rendering'
    assert all(x['status'] != 'mismatch' for x in summary['checksum_comparisons'])
    for c in summary['cells']:
        assert c['failed'] == c['failure_categories'].get('oom', 0), 'Unexpected campaign failure needs individual diagnosis'

    lines = [
        'BOUNDED LXR ROUND — NO-GO',
        'Generated UTC: ' + datetime.datetime.now(datetime.timezone.utc).isoformat(),
        '',
        'The stated gate was not met. Optimization is stopped. This is a conclusion about this restricted ART integration and these workloads; it is not a conclusion that LXR or reference counting can never be competitive.',
        'The hypothesis, falsification criteria and original one-week limit were recorded in protocol.json before execution. The heap basis, workload, seeds and 120-process order were retained from the accepted exploratory signal.',
        '',
        'FINAL 120-PROCESS TABLE',
        table(summary['cells']),
        '',
        'Ten fresh processes per cell; all attempted outcomes retained. Counts: ' + json.dumps(summary['counts'], sort_keys=True) + '.',
        'Wall, GC CPU percentage and RSS are per-process medians. Pauses are pooled individual-pause nearest-rank quantiles, including all GC kinds. RSS is the process high-water mark through the timing-end snapshot, including startup/warmup; it is not average RSS or a timed-only peak. Failed cells have no imputed performance values.',
        'The exact caps are 8,634,368 and17,268,736 bytes, relative to the unchanged4,317,184-byte basis. Equal caps do not mean equal available object capacity: remaining LXR side metadata is charged to the cap, while some stock collector memory lies outside its managed-heap cap.',
        '',
        'GO/NO-GO GATES',
        '| Workload | Heap | Completed | RC count | RC-only pooled p50 ms | Per-run p50 range ms |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for c in gate['cells']:
        medians = [r['rc_pause_p50_ns'] for r in c['runs'] if r['rc_pause_p50_ns'] is not None]
        span = '—' if not medians else number(min(medians), 1e6) + '–' + number(max(medians), 1e6)
        lines.append(f"| {c['workload']} | {c['heap_ratio']}× | {c['completed_runs']}/{c['expected_runs']} | {c['rc_pooled_count']} | {number(c['rc_pooled_p50_ns'], 1e6)} | {span} |")
    lines.extend([
        'RC p50 below10ms: ' + str(gate['rc_gate_pass']) + '. All three2× cells complete10/10: ' + str(gate['two_x_completion_pass']) + '.',
        'The rule required each successful process and each pooled LXR cell to be below10ms; RC-count evidence is retained per process in campaign/rc-gate.json. This RC-only gate differs from the all-GC-kind table above.',
        '',
        'PAUSE ATTRIBUTION',
        'Mean exclusive CPU per RC, diagnostic scopes with overhead included. Four matched list/churn4× processes per stage,136 baseline versus42 post-change timed RC pauses; all endpoint checksums and graph sizes matched, every CPU/wall partition conserved.',
    ])
    for label, filename in [('Before', 'profile-ranking.json'), ('After combined changes', 'final-profile-ranking.json')]:
        prof = read(P / filename)
        lines.extend(['', label, '| Rank | Contributor | Mean ms/RC | CPU share % |', '|---:|---|---:|---:|'])
        for rank, item in enumerate(prof['top5'], 1):
            lines.append(f"| {rank} | {scope_name(item['scope'])} | {number(item['mean_cpu_ns_per_rc'], 1e6, 3)} | {number(item['cpu_fraction'], .01)} |")
    lines.extend([
        '',
        'Native-owner rescan fell from72.756 to0.00958ms/RC; owner visits fell from about65,915/RC to40 across42RC pauses. Image-root scanning remained26.033ms/RC (five packets/RC), versus26.326 before. That is the largest remaining observed fixed cost. Native suspension and unscoped scheduler work were small.',
        'Both changes were applied together; collection cadence and per-pause work changed. These profiles are attribution evidence, not isolated causal estimates or application speedups. No extra optimization was attempted after the failed gate was observed.',
        '',
        'IMPLEMENTATION AND CORRECTNESS',
        'Implemented a nonrooting dirty-owner remembered set plus native-owner capability filtering. RC processes written tracked owners; promotion captures new snapshots. The first retaining pause after Final/Full also restores unchanged Reference leases. Initial/Final/Full retain full tracked-native-owner refresh. Retired owner identities are removed before address reuse. Image roots retain their existing complete scan.',
        'Native notifications cover Reference writes, class/DexCache/ClassLoader publication, image class-root publication, temporary-class retirement, and JIT MethodType-root installation/removal. JVMTI redefine/retransform is explicitly unsupported because obsolete-method aliases lack full coverage; managed fork is unsupported.',
        'Removed only the unused forwarding-pointer per-space mapping and charge in the strictly nonmoving/no-evacuation RCImmix profile. Forwarding bits, other metadata and virtual-address layout are retained.',
        'Ten focused final-source checks passed; deliberate missing dirty notification was detected as stale-child reclamation failure. Phase1 regression controls:48/48 expected outcomes (26clean,22deliberate omissions detected), debug and release. These fault controls run diagnostic instrumentation; the audit-off measurement artifact is not claimed to have passed those diagnostic hooks.',
        f"Release ungated stress: {correctness['stress']['actual_endpoint_seconds']:.3f}s, four mutators, seed20261123001;45,684RC +16,765Initial +16,765Final +0Full. All16,765 completed tracing cycles had nonempty sanity checks:0unexpected failures,0/1000cycles. Full was covered by controls and SoftBeforeOom; the latter had0uncleared soft references at first caught OOM. Derived seeds and raw log hashes are in correctness-summary.json.",
        '',
        'CAPACITY DIAGNOSIS AND SMALLEST TESTED HEAPS',
        'Before the metadata fix, all three2× diagnostic runs failed an aligned80-byte byte-array allocation. Immix was charged936data+1084metadata pages for churn/cache and952+1100 for list. The unused forwarding pointer accounted for936/952 of those metadata pages. This was a per-space accounting/mapping cost, not a measured equal RSS saving.',
        'After the fix, the diagnostic cache run still failed at2× on a40-byte aligned Node allocation before the timed window. The2,108-page budget had2,016used,2,101reserved,85collection-reserve and7available pages. Seven pages(28KiB) cannot refill the8-page(32KiB) Immix data block, even before remaining metadata. Reported92free pages included the85reserved pages. Exact live counters were uninformative(allzero); these records do not prove fragmentation, a leak, or exact retained-live size.',
        '| Workload | Smallest3/3-completing tested bytes | Ratio | Adjacent lower bytes | Ratio | Lower cap completed |',
        '|---|---:|---:|---:|---:|---:|',
    ])
    for workload, r in sweep['results'].items():
        assert r['status'] == 'adjacent_empirical_bracket'
        lower = next(x for x in sweep['probes'] if x['workload'] == workload and x['heap_bytes'] == r['adjacent_noncompleting_bytes'])
        lines.append(f"| {workload} | {r['minimum_tested_bytes']} | {r['minimum_tested_ratio']:.6f}× | {r['adjacent_noncompleting_bytes']} | {r['adjacent_noncompleting_ratio']:.6f}× | {lower['passes']}/3 |")
    lines.extend([
        'Three fixed seeds per tested cap,4,096-byte bracket resolution. These are empirical completion brackets, not mathematical minima or proof of monotonicity for unseen seeds/caps. Search timings do not enter the final table, and completion-only upper probes may have no timed GC. All failed attempts and the original harness-interleaving rejection remain preserved.',
        '',
        'COMPARISON WITH THE ACCEPTED SIGNAL',
    ])
    oldcells = {(c['workload'], c['heap_ratio'], c['collector']): c for c in old['cells']}
    for c in summary['cells']:
        if c['collector'] != 'LXR':
            continue
        before = oldcells[c['workload'], c['heap_ratio'], c['collector']]
        line = f"{c['workload']} {c['heap_ratio']}×: completion{before['passed']}/10 ->{c['passed']}/10."
        if before['passed'] == c['passed'] == 10:
            for key, label, scale in [('wall_seconds', 'wall s', 1), ('gc_cpu_share', 'GC CPU %', .01), ('peak_rss_kib', 'RSS MiB', 1024)]:
                line += f" {label} {number(before['metrics'][key]['median'], scale)} ->{number(c['metrics'][key]['median'], scale)};"
        lines.append(line)
    lines.extend([
        'Cross-round changes combine collector modifications with host/VM variability. Only complete checksum-matched cells support within-campaign relative timing/RSS. No timing baseline is invented for old OOM cells.',
        '',
        'SCOPE AND STOP',
        'Exploratory Docker Desktop Linux VM/x86_64; interpreted allocation-heavy microbenchmarks; VM affinity0,1; host frequency unpinned. LXR is nonmoving with one GC worker. MS also uses constrained worker settings. Production CMC is unavailable in this VM(userfaultfd); there is no CMC performance row, ARM64/device result, or bare-metal conclusion. Evacuation and parallel workers remain required before an unhandicapped performance evaluation.',
        'Measurement audit/sanity/detailed scope/OOM instrumentation is compiled out; timing/counter hooks remain. Correctness used diagnostic variants of the same frozen source. References/finalizers are processed at tracing Final/Full and referents retained through RC, a documented design limitation.',
        'No further optimization is started. Continuing toward the10ms goal would require addressing the remaining image-scan work and cache capacity/allocator constraints; that work is outside this accepted round. Source patches are preserved for research and are not an upstream-ready Android PR.',
        '',
        'DETAIL FILES (relative to this results directory)',
        'campaign/summary/summary.json and summary.md; campaign/rc-gate.json; campaign/manifest.json; campaign/state.json; runs/<manifest-label>/{run.json,stdout.jsonl,stderr.log}',
        'PROFILE-FINDINGS.txt; FINAL-PROFILE-FINDINGS.txt; profile-ranking.json; final-profile-ranking.json',
        'correctness-summary.json; harness-record/closeout/final-controls-v2/; harness-record/closeout/final-ungated-release-2h-v1-native/',
        'OOM-DIAGNOSIS.txt; POST-METADATA-CACHE-OOM-DIAGNOSIS.txt; minimum-heap-sweep-v2-state.json',
        'FEATURE-MATRIX.json; FINAL-REPORT-METHODS.txt; failures.jsonl; harness-record/failures.jsonl; patches/index.json and the three component.patch files',
    ])
    for path, content in [(P / 'ROUND-REPORT.txt', format_prose('\n'.join(lines) + '\n')), (P / 'RESULTS-TABLE.txt', table(summary['cells']) + '\n')]:
        with path.open('x') as f:
            f.write(content)
    print(json.dumps({'report': str(P / 'ROUND-REPORT.txt'), 'table': str(P / 'RESULTS-TABLE.txt')}))

if __name__ == '__main__':
    main()
