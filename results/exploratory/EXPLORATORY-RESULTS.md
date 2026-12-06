# Exploratory, handicapped container signal check

Corrected v4 campaign only. All workloads interpreted; nonmoving LXR, one GC worker, lazy decrements disabled. Docker Desktop x86_64 Linux VM; affinity limited to CPUs 0–1, host frequency and scheduling uncontrolled. No device or compiler-integrated LXR performance claim.

Completed 120 fresh ART processes. Counts: {"passed": 80, "failed": 40, "missing": 0, "invalid": 0, "incomplete": 0}. Ten processes per collector/workload/cap. All failed attempts retained; no replacements. CMC is unavailable, so the requested 180-process three-collector comparison is incomplete.

Pass means completed process, endpoint/live-graph checks and timed GC; it does not mean the 48-control suite passed. Wall time and GC CPU share are medians over completed samples. Pause percentiles pool individual pauses within each cell (nearest rank); RSS is median process high-water through the end-of-timing snapshot, including startup and warmup. OOM cells have no valid timing/RSS aggregate.

| Workload | Heap estimate ratio / cap MiB | Collector | Pass /10 | Wall s | GC CPU % | Pause p50 / p99 / max ms | RSS MiB |
|---|---:|---|---:|---:|---:|---:|---:|
| cache | 2× / 8.23438 | LXR | 0/10 (OOM) | — | — | — / — / — | — |
| cache | 2× / 8.23438 | MS | 10/10 | 9.31 | 0.8 | 2.25 / 2.96 / 3.32 | 44.6 |
| cache | 4× / 16.46875 | LXR | 0/10 (OOM) | — | — | — / — / — | — |
| cache | 4× / 16.46875 | MS | 10/10 | 9.16 | 0.3 | 2.29 / 3.27 / 3.27 | 53.2 |
| churn | 2× / 8.23438 | LXR | 0/10 (OOM) | — | — | — / — / — | — |
| churn | 2× / 8.23438 | MS | 10/10 | 14.92 | 0.9 | 1.65 / 2.19 / 3.14 | 44.4 |
| churn | 4× / 16.46875 | LXR | 10/10 | 22.14 | 29.3 | 179.66 / 212.93 / 228.50 | 76.4 |
| churn | 4× / 16.46875 | MS | 10/10 | 14.73 | 0.4 | 1.47 / 2.29 / 2.52 | 54.8 |
| list | 2× / 8.23438 | LXR | 0/10 (OOM) | — | — | — / — / — | — |
| list | 2× / 8.23438 | MS | 10/10 | 15.07 | 0.7 | 1.32 / 1.79 / 18.86 | 44.6 |
| list | 4× / 16.46875 | LXR | 10/10 | 22.39 | 28.8 | 181.76 / 211.10 / 213.47 | 74.1 |
| list | 4× / 16.46875 | MS | 10/10 | 14.94 | 0.4 | 1.33 / 1.59 / 1.62 | 53.8 |

The common live basis is 4,317,184 bytes: maximum 8-byte-aligned retained graph plus maximum empty post-Full charged bootstrap allowance, rounded to 4 KiB. This is an estimate, not an experimentally proven minimum executable heap. Equal requested caps do not equalize available object capacity: LXR charges estimated side metadata (including forwarding metadata unused in this profile), while stock MS bounds managed allocation footprint and accounts bitmap/card maps separately.

## Read of the results

This restricted integration shows no pause or RSS advantage against stock MS in the two fully paired cells. LXR median wall time is 50.3% higher for churn and 49.8% higher for linked turnover; median RSS is 39.3% and 37.6% higher respectively. Pooled pause p99 is 92.9× and 132.4× higher. These are descriptive observations for this interpreted, nonmoving, one-worker container configuration, not a result for general LXR or compiler-integrated LXR. All 20 successful paired endpoints match. All 40 measurement OOMs occur before the timing window; the exact failing allocation is unavailable in their stackless logs.

The requested comparison with production CMC remains untested. There is no positive measured signal here to justify a large evacuation/parallel-worker implementation on performance grounds alone. Evacuation could change fragmentation and capacity, and extra workers could change pause costs; their benefit cannot be inferred from these runs. The smallest useful next engineering step is to reduce native-owner rescanning and resolve the unused forwarding-metadata budget charge, then rerun. This is a recommendation, not a measured optimization result.

Separate diagnostics locate 94.7%/94.5% of GC-worker CPU in RC pauses. Native-owner rescan accounts for 41.2%/40.5% of all GC-worker CPU (nested inside pause work), leaving substantial other RC work not separately attributed. Ordinary root callbacks take about 4.2 ms over the whole timed interval. Final discovery takes 62–64 ms per observed cycle, including 0.57–0.62 ms for candidate enumeration. That broader discovery scope is significant within the Final pause, but only about 1% of total GC-worker CPU here. Barrier CPU remains unmeasured; partial core counts show approximately one million slow-path entries per successful timed workload.

## Paired observations

- churn 4×: ten paired endpoint checksums match; LXR/MS median-wall ratio 1.503; median-RSS ratio 1.393. No matched-completion claim is made for failed cells.
- list 4×: ten paired endpoint checksums match; LXR/MS median-wall ratio 1.498; median-RSS ratio 1.376. No matched-completion claim is made for failed cells.

## Separate cost attribution

Attribution uses a separate DSO with detail timers/counters enabled and one fresh process per cell. These diagnostics are excluded from the ten-process measurement aggregates. Times below are GC-worker CPU; scopes nest and must not be added.

| Diagnostic | Worker CPU s | RC pause CPU s | Ordinary root callback s | Native-owner rescan s (% worker) | Final discovery s | Nested heap enumeration s |
|---|---:|---:|---:|---:|---:|---:|
| attribution-v5-benchmark-v4-churn-2x | unavailable: process failed | — | — | — | — | — |
| attribution-v5-benchmark-v4-churn-4x | 6.579 | 6.229 | 0.0043 | 2.711 (41.2%) | 0.0644 | 0.0006 |
| attribution-v5-benchmark-v4-list-2x | unavailable: process failed | — | — | — | — | — |
| attribution-v5-benchmark-v4-list-4x | 6.535 | 6.173 | 0.0042 | 2.647 (40.5%) | 0.0624 | 0.0006 |
| attribution-v5-benchmark-v4-cache-2x | unavailable: process failed | — | — | — | — | — |
| attribution-v5-benchmark-v4-cache-4x | unavailable: process failed | — | — | — | — | — |

Barrier results are partial ABI/core entry counts, not barrier CPU costs or complete native/inline fast-path coverage. Snapshot bounds are approximate because counters and clocks are read sequentially. Full counts and bounds are in `attribution-summary-v4.json`; Final scopes absent from a window are unavailable, not zero-cost.


### Partial barrier counts in separate diagnostics

Approximate timed bounds from successive snapshots, not atomic window counters; native/inline exits before these hooks are omitted.

| Workload at 4× | ABI prewrite entries | Core logged/lost-claim returns | Core slow-path entries |
|---|---:|---:|---:|
| churn | 1,936,498–2,014,839 | 968,193–1,007,456 | 968,253–1,007,459 |
| list | 4,815,076–5,028,812 | 3,852,053–4,023,042 | 963,207–1,005,951 |

These counts cannot establish the remaining nanoseconds per store or a barrier CPU percentage.

## Unmet requirements and interpretation limits

- CMC selected correctly, rejected the unavailable userfaultfd path, logged an STW-compaction fallback, then exited 139. The Docker VM kernel has CONFIG_USERFAULTFD disabled. This is not a CMC performance result; the crash itself is not fully diagnosed.
- The exact 48 controls have not passed on the audit-off measurement artifact: their observation gates and fault injection require the disabled audit hooks. Separate audit-on/sanity-off debug/release controls passed 26 clean + 22 expected-fault outcomes. Workload graph/checksum checks do not replace that control-suite requirement.
- LXR process OOMs before timing yield no workload timing and no precise failing allocation site where ART cannot produce a stack. They do not establish a leak or a general LXR memory lower bound.
- RC pause work includes owner rescan and root callbacks; Final discovery includes enumeration. Do not sum nested scopes. GC CPU share uses LXR worker CPU versus ART’s MS collector CPU counter with auxiliary MS workers disabled.
- All workloads are synthetic and interpreted. Evacuation, parallel LXR workers, production CMC, matched bare-metal conditions, full measurement-artifact correctness controls and a wider compiled subset remain prerequisites for any broader performance claim.

## Reconciliation

22,240 checkpoint rows = 22,069 collector negative controls + 70 offline-checker controls + 101 other rows. The later 127-row increment is 88 controls + 39 other. The separate older 70-row ledger contains non-controls: combined 22,437 = 22,227 controls + 210 other (= 101 + 39 + 70). These are journal rows, not unique bugs. Seven missing categories: execution 2; test_harness 2; native_collector_correctness 1; test_validity 1; test_instrumentation 1. Zero remain uncategorized. New exploratory failures are kept separately in this results folder’s failures.jsonl.

## Preserved evidence

- `campaign-v4/manifest.json`, `campaign-v4/state.json`, `campaign-v4/summary/{summary.json,summary.md}` and manifest-selected `runs/` contain the corrected samples, exact commands, seeds, metrics and raw logs.
- `attribution-summary-v4.json`, `attribution-campaign-v4.json` and attribution-labelled `runs/` contain separate diagnostics.
- `benchmark-v3-to-v4.patch` and `benchmark-v4/CHANGE-NOTE.md` document the output-allocation fix. The superseded 57-completed-process campaign remains in `campaign/` and its original run directories; none of its timings is pooled.
- `LEDGER-RECONCILIATION.md`, `ledger-reclassification.json`, `ledger-reconnected-counts.json` preserve historical row arithmetic and classifications.
- `ms-baseline/cmc-probe.stderr`, `ms-baseline/build-receipt.json`, collector measurement/attribution receipts, and diagnostic-controls-v2 artifacts retain the baseline/build/control limitations.
