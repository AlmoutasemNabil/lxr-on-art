"""Write final evidence-linked report only after both corrected campaigns finish."""
from pathlib import Path
import json,statistics,datetime
P=Path(__file__).resolve().parent
load=lambda p:json.loads((P/p).read_text())
manifest=load('campaign-v4/manifest.json'); state=load('campaign-v4/state.json')
assert state['status']=='complete' and len(state['completed'])==120
assert load('attribution-campaign-v4.json')['status']=='complete'
summary=load('campaign-v4/summary/summary.json'); attribution=load('attribution-summary-v4.json')
assert summary['counts']['missing']==summary['counts']['invalid']==summary['counts']['incomplete']==0
fmt=lambda x,n=2:'—' if x is None else f'{x:.{n}f}'
lines=['# Exploratory, handicapped container signal check','',
'Corrected v4 campaign only. All workloads interpreted; nonmoving LXR, one GC worker, lazy decrements disabled. Docker Desktop x86_64 Linux VM; affinity limited to CPUs 0–1, host frequency and scheduling uncontrolled. No device or compiler-integrated LXR performance claim.','',
f"Completed 120 fresh ART processes. Counts: {json.dumps(summary['counts'])}. Ten processes per collector/workload/cap. All failed attempts retained; no replacements. CMC is unavailable, so the requested 180-process three-collector comparison is incomplete.",'',
'Pass means completed process, endpoint/live-graph checks and timed GC; it does not mean the 48-control suite passed. Wall time and GC CPU share are medians over completed samples. Pause percentiles pool individual pauses within each cell (nearest rank); RSS is median process high-water through the end-of-timing snapshot, including startup and warmup. OOM cells have no valid timing/RSS aggregate.','',
'| Workload | Heap estimate ratio / cap MiB | Collector | Pass /10 | Wall s | GC CPU % | Pause p50 / p99 / max ms | RSS MiB |',
'|---|---:|---|---:|---:|---:|---:|---:|']
for c in sorted(summary['cells'],key=lambda c:(c['workload'],c['heap_ratio'],c['collector'])):
 m=c['metrics']; p=c['pauses'];median=lambda k:m[k]['median']
 pauses=' / '.join(fmt(p[k]/1e6 if p[k] is not None else None) for k in ['p50_ns','p99_ns','max_ns'])
 lines.append(f"| {c['workload']} | {c['heap_ratio']}× / {c['heap_mib']:.5f} | {c['collector']} | {c['passed']}/10"+(' (OOM)' if c['failure_categories'].get('oom')==10 else '')+f" | {fmt(median('wall_seconds'))} | {fmt(median('gc_cpu_share')*100 if median('gc_cpu_share') is not None else None,1)} | {pauses} | {fmt(median('peak_rss_kib')/1024 if median('peak_rss_kib') is not None else None,1)} |")
lines+=['',f"The common live basis is {manifest['live_basis_bytes']:,} bytes: maximum 8-byte-aligned retained graph plus maximum empty post-Full charged bootstrap allowance, rounded to 4 KiB. This is an estimate, not an experimentally proven minimum executable heap. Equal requested caps do not equalize available object capacity: LXR charges estimated side metadata (including forwarding metadata unused in this profile), while stock MS bounds managed allocation footprint and accounts bitmap/card maps separately.",'',
'## Paired observations','']
by={(c['workload'],c['heap_ratio'],c['collector']):c for c in summary['cells']}
for w in ('churn','list','cache'):
 for ratio in (2,4):
  l=by[w,ratio,'LXR'];m=by[w,ratio,'MS']
  if l['passed']==m['passed']==10:
   lm=l['metrics'];mm=m['metrics'];pairs=[p for p in summary['checksum_comparisons'] if p['workload']==w and p['heap_ratio']==ratio]
   assert all(p['status']=='matched' for p in pairs)
   lines.append(f"- {w} {ratio}×: ten paired endpoint checksums match; LXR/MS median-wall ratio {lm['wall_seconds']['median']/mm['wall_seconds']['median']:.3f}; median-RSS ratio {lm['peak_rss_kib']['median']/mm['peak_rss_kib']['median']:.3f}. No matched-completion claim is made for failed cells.")
lines+=['','## Separate cost attribution','',
'Attribution uses a separate DSO with detail timers/counters enabled and one fresh process per cell. These diagnostics are excluded from the ten-process measurement aggregates. Times below are GC-worker CPU; scopes nest and must not be added.','',
'| Diagnostic | Worker CPU s | RC pause CPU s | Ordinary root callback s | Native-owner rescan s (% worker) | Final discovery s | Nested heap enumeration s |',
'|---|---:|---:|---:|---:|---:|---:|']
for r in attribution['runs']:
 if not r.get('timed_attribution_available'):
  lines.append(f"| {r['label']} | unavailable: process failed | — | — | — | — | — |")
  continue
 scopes=r['detail_scopes'];secs=lambda name:scopes[name]['cpu_ns']/1e9 if name in scopes else None
 worker=r['gc_worker_cpu_ns']/1e9;native=secs('native_owner_rescan')
 lines.append(f"| {r['label']} | {worker:.3f} | {r['pause_cpu_ns_by_kind'].get('1',0)/1e9:.3f} | {fmt(secs('scan_all_roots'),4)} | {fmt(native,3)} ({fmt(native/worker*100 if native is not None else None,1)}%) | {fmt(secs('finalmark_discover_marked_references'),4)} | {fmt(secs('finalmark_all_object_enumeration'),4)} |")
lines+=['','Barrier results are partial ABI/core entry counts, not barrier CPU costs or complete native/inline fast-path coverage. Snapshot bounds are approximate because counters and clocks are read sequentially. Full counts and bounds are in `attribution-summary-v4.json`; Final scopes absent from a window are unavailable, not zero-cost.','',
'## Unmet requirements and interpretation limits','',
'- CMC selected correctly, rejected the unavailable userfaultfd path, logged an STW-compaction fallback, then exited 139. The Docker VM kernel has CONFIG_USERFAULTFD disabled. This is not a CMC performance result; the crash itself is not fully diagnosed.',
'- The exact 48 controls have not passed on the audit-off measurement artifact: their observation gates and fault injection require the disabled audit hooks. Separate audit-on/sanity-off debug/release controls passed 26 clean + 22 expected-fault outcomes. Workload graph/checksum checks do not replace that control-suite requirement.',
'- LXR process OOMs before timing yield no workload timing and no precise failing allocation site where ART cannot produce a stack. They do not establish a leak or a general LXR memory lower bound.',
'- RC pause work includes owner rescan and root callbacks; Final discovery includes enumeration. Do not sum nested scopes. GC CPU share uses LXR worker CPU versus ART’s MS collector CPU counter with auxiliary MS workers disabled.',
'- All workloads are synthetic and interpreted. Evacuation, parallel LXR workers, production CMC, matched bare-metal conditions, full measurement-artifact correctness controls and a wider compiled subset remain prerequisites for any broader performance claim.','',
'## Reconciliation','',
'22,240 checkpoint rows  = 22,069 collector negative controls + 70 offline-checker controls + 101 other rows. The later 127-row increment is 88 controls + 39 other. The separate older 70-row ledger contains non-controls: combined 22,437  = 22,227 controls + 210 other (= 101 + 39 + 70). These are journal rows, not unique bugs. Seven missing categories: execution 2; test_harness 2; native_collector_correctness 1; test_validity 1; test_instrumentation 1. Zero remain uncategorized. New exploratory failures are kept separately in this results folder’s failures.jsonl.','',
'## Preserved evidence','',
'- `campaign-v4/manifest.json`, `campaign-v4/state.json`, `campaign-v4/summary/{summary.json,summary.md}` and manifest-selected `runs/` contain the corrected samples, exact commands, seeds, metrics and raw logs.',
'- `attribution-summary-v4.json`, `attribution-campaign-v4.json` and attribution-labelled `runs/` contain separate diagnostics.',
'- `benchmark-v3-to-v4.patch` and `benchmark-v4/CHANGE-NOTE.md` document the output-allocation fix. The superseded 57-completed-process campaign remains in `campaign/` and its original run directories; none of its timings is pooled.',
'- `LEDGER-RECONCILIATION.md`, `ledger-reclassification.json`, `ledger-reconnected-counts.json` preserve historical row arithmetic and classifications.',
'- `ms-baseline/cmc-probe.stderr`, `ms-baseline/build-receipt.json`, collector measurement/attribution receipts, and diagnostic-controls-v2 artifacts retain the baseline/build/control limitations.','']
(P/'EXPLORATORY-RESULTS.md').write_text('\n'.join(lines))
(P/'campaign-v4/report-rendered.json').write_text(json.dumps({'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'rendered','counts':summary['counts'],'note':'Root must append honest interpretation after reviewing raw aggregate.'},indent=2)+'\n')
print(P/'EXPLORATORY-RESULTS.md')
