# Manifest-selected run summary

> Exploratory container measurements only; these summaries do not establish a collector performance claim.
> RSS is the median process high-water reading through the end-of-timing snapshot, including startup/warmup; not timed-window-only peak or full-process shutdown RSS.
> GC CPU share is the median of per-run GC CPU / process CPU ratios; pause percentiles pool individual pauses, not run percentiles.
> Some cells lack complete paired evidence. Do not infer relative timing or RSS for those cells; restrict comparisons to complete checksum-matched cells and this exploratory configuration.

Counts: {"failed": 10, "incomplete": 0, "invalid": 0, "missing": 0, "passed": 110}

| Workload | Heap ratio | MiB | Collector | Passed / expected | Failed / missing / invalid / incomplete | Wall median [min, max] s | Process CPU median s | GC CPU share median | RSS median KiB | Pooled pause p50 / p99 / max ms (n) |
|---|---|---|---|---|---|---|---|---|---|---|
| cache | 2 | 8.234375 | LXR | 0 / 10 | 10 / 0 / 0 / 0 | — [—, —] | — | — | — | — / — / — (0) |
| cache | 2 | 8.234375 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 9.58068 [9.23971, 10.2508] | 9.55332 | 0.00824343 | 45730 | 2.31 / 3.555 / 4.567 (220) |
| cache | 4 | 16.46875 | LXR | 10 / 10 | 0 / 0 / 0 / 0 | 10.4868 [10.1887, 10.9131] | 10.4982 | 0.053338 | 67062 | 48.6367 / 105.973 / 107.008 (100) |
| cache | 4 | 16.46875 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 9.28023 [9.09799, 9.66311] | 9.27756 | 0.00329604 | 55328 | 2.38 / 3.35 / 3.35 (50) |
| churn | 2 | 8.234375 | LXR | 10 / 10 | 0 / 0 / 0 / 0 | 17.9181 [17.3276, 19.7659] | 17.9169 | 0.0967014 | 58146 | 37.9574 / 55.9242 / 100.728 (458) |
| churn | 2 | 8.234375 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 14.9504 [14.786, 15.5269] | 14.8888 | 0.00855901 | 45580 | 1.642 / 2.203 / 3.533 (540) |
| churn | 4 | 16.46875 | LXR | 10 / 10 | 0 / 0 / 0 / 0 | 16.3197 [16.2206, 17.3477] | 16.3274 | 0.0377078 | 66612 | 41.925 / 104.033 / 111.156 (130) |
| churn | 4 | 16.46875 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 14.7263 [14.5096, 15.2388] | 14.7104 | 0.00372055 | 56050 | 1.451 / 2.444 / 2.48 (110) |
| list | 2 | 8.234375 | LXR | 10 / 10 | 0 / 0 / 0 / 0 | 18.3793 [17.9925, 19.2642] | 18.3821 | 0.103583 | 56692 | 38.79 / 107.561 / 126.318 (461) |
| list | 2 | 8.234375 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 15.3415 [14.8941, 15.7834] | 15.284 | 0.00711087 | 45602 | 1.33 / 1.88 / 2.041 (500) |
| list | 4 | 16.46875 | LXR | 10 / 10 | 0 / 0 / 0 / 0 | 16.7365 [16.551, 18.2009] | 16.7362 | 0.0349474 | 64428 | 43.1142 / 108.667 / 110.559 (120) |
| list | 4 | 16.46875 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 15.1019 [14.7498, 15.3715] | 15.0882 | 0.00350597 | 56128 | 1.345 / 1.644 / 2.067 (113) |

Pause scope: individual pauses pooled across passed runs within each cell; runs with more pauses have more weight. Quantiles use nearest rank. Missing values are shown as —. Per-metric sample counts and missing counts are in summary.json.

GC kind counts (LXR pause phases; stock collection log lines within markers):

- cache / 2 / LXR: null; contributing runs 0/0.
- cache / 2 / MS: {"Alloc mark sweep": 110, "Alloc sticky mark sweep": 110}; contributing runs 10/10.
- cache / 4 / LXR: {"LXR kind=1": 80, "LXR kind=2": 10, "LXR kind=3": 10}; contributing runs 10/10.
- cache / 4 / MS: {"Alloc mark sweep": 30, "Alloc sticky mark sweep": 20}; contributing runs 10/10.
- churn / 2 / LXR: {"LXR kind=1": 450, "LXR kind=2": 4, "LXR kind=3": 4}; contributing runs 10/10.
- churn / 2 / MS: {"Alloc mark sweep": 270, "Alloc sticky mark sweep": 270}; contributing runs 10/10.
- churn / 4 / LXR: {"LXR kind=1": 110, "LXR kind=2": 10, "LXR kind=3": 10}; contributing runs 10/10.
- churn / 4 / MS: {"Alloc mark sweep": 60, "Alloc sticky mark sweep": 50}; contributing runs 10/10.
- list / 2 / LXR: {"LXR kind=1": 427, "LXR kind=2": 17, "LXR kind=3": 17}; contributing runs 10/10.
- list / 2 / MS: {"Alloc mark sweep": 250, "Alloc sticky mark sweep": 250}; contributing runs 10/10.
- list / 4 / LXR: {"LXR kind=1": 100, "LXR kind=2": 10, "LXR kind=3": 10}; contributing runs 10/10.
- list / 4 / MS: {"Alloc mark sweep": 60, "Alloc sticky mark sweep": 53}; contributing runs 10/10.

Endpoint checksum pairs (workload, heap ratio, replicate):

- cache / 2 / 0: **incomplete**; checksums {"MS": 8582223257238940118}; LXR: failed or missing endpoint checksum.
- cache / 2 / 1: **incomplete**; checksums {"MS": 1266173951623161456}; LXR: failed or missing endpoint checksum.
- cache / 2 / 2: **incomplete**; checksums {"MS": 5902400643988153005}; LXR: failed or missing endpoint checksum.
- cache / 2 / 3: **incomplete**; checksums {"MS": -5085275997056272738}; LXR: failed or missing endpoint checksum.
- cache / 2 / 4: **incomplete**; checksums {"MS": -6537692473448268829}; LXR: failed or missing endpoint checksum.
- cache / 2 / 5: **incomplete**; checksums {"MS": 7993339119910484089}; LXR: failed or missing endpoint checksum.
- cache / 2 / 6: **incomplete**; checksums {"MS": -4512812415184636004}; LXR: failed or missing endpoint checksum.
- cache / 2 / 7: **incomplete**; checksums {"MS": -7134294520977510081}; LXR: failed or missing endpoint checksum.
- cache / 2 / 8: **incomplete**; checksums {"MS": 637328392196914251}; LXR: failed or missing endpoint checksum.
- cache / 2 / 9: **incomplete**; checksums {"MS": -218944104382865490}; LXR: failed or missing endpoint checksum.
- cache / 4 / 0: **matched**; checksums {"LXR": 8582223257238940118, "MS": 8582223257238940118}.
- cache / 4 / 1: **matched**; checksums {"LXR": 1266173951623161456, "MS": 1266173951623161456}.
- cache / 4 / 2: **matched**; checksums {"LXR": 5902400643988153005, "MS": 5902400643988153005}.
- cache / 4 / 3: **matched**; checksums {"LXR": -5085275997056272738, "MS": -5085275997056272738}.
- cache / 4 / 4: **matched**; checksums {"LXR": -6537692473448268829, "MS": -6537692473448268829}.
- cache / 4 / 5: **matched**; checksums {"LXR": 7993339119910484089, "MS": 7993339119910484089}.
- cache / 4 / 6: **matched**; checksums {"LXR": -4512812415184636004, "MS": -4512812415184636004}.
- cache / 4 / 7: **matched**; checksums {"LXR": -7134294520977510081, "MS": -7134294520977510081}.
- cache / 4 / 8: **matched**; checksums {"LXR": 637328392196914251, "MS": 637328392196914251}.
- cache / 4 / 9: **matched**; checksums {"LXR": -218944104382865490, "MS": -218944104382865490}.
- churn / 2 / 0: **matched**; checksums {"LXR": -5805445524564554976, "MS": -5805445524564554976}.
- churn / 2 / 1: **matched**; checksums {"LXR": -2147582839027515360, "MS": -2147582839027515360}.
- churn / 2 / 2: **matched**; checksums {"LXR": -1835003506734156216, "MS": -1835003506734156216}.
- churn / 2 / 3: **matched**; checksums {"LXR": 5907388247147862456, "MS": 5907388247147862456}.
- churn / 2 / 4: **matched**; checksums {"LXR": -8913747741624255632, "MS": -8913747741624255632}.
- churn / 2 / 5: **matched**; checksums {"LXR": -1979656378045858176, "MS": -1979656378045858176}.
- churn / 2 / 6: **matched**; checksums {"LXR": -1549171038943748704, "MS": -1549171038943748704}.
- churn / 2 / 7: **matched**; checksums {"LXR": -5966117698558162816, "MS": -5966117698558162816}.
- churn / 2 / 8: **matched**; checksums {"LXR": 4277564222632888592, "MS": 4277564222632888592}.
- churn / 2 / 9: **matched**; checksums {"LXR": 4741105004100315216, "MS": 4741105004100315216}.
- churn / 4 / 0: **matched**; checksums {"LXR": -5805445524564554976, "MS": -5805445524564554976}.
- churn / 4 / 1: **matched**; checksums {"LXR": -2147582839027515360, "MS": -2147582839027515360}.
- churn / 4 / 2: **matched**; checksums {"LXR": -1835003506734156216, "MS": -1835003506734156216}.
- churn / 4 / 3: **matched**; checksums {"LXR": 5907388247147862456, "MS": 5907388247147862456}.
- churn / 4 / 4: **matched**; checksums {"LXR": -8913747741624255632, "MS": -8913747741624255632}.
- churn / 4 / 5: **matched**; checksums {"LXR": -1979656378045858176, "MS": -1979656378045858176}.
- churn / 4 / 6: **matched**; checksums {"LXR": -1549171038943748704, "MS": -1549171038943748704}.
- churn / 4 / 7: **matched**; checksums {"LXR": -5966117698558162816, "MS": -5966117698558162816}.
- churn / 4 / 8: **matched**; checksums {"LXR": 4277564222632888592, "MS": 4277564222632888592}.
- churn / 4 / 9: **matched**; checksums {"LXR": 4741105004100315216, "MS": 4741105004100315216}.
- list / 2 / 0: **matched**; checksums {"LXR": -2213156901684999392, "MS": -2213156901684999392}.
- list / 2 / 1: **matched**; checksums {"LXR": 8802080226878545952, "MS": 8802080226878545952}.
- list / 2 / 2: **matched**; checksums {"LXR": 187043775292724808, "MS": 187043775292724808}.
- list / 2 / 3: **matched**; checksums {"LXR": -4518320798340056648, "MS": -4518320798340056648}.
- list / 2 / 4: **matched**; checksums {"LXR": 1822073785596484464, "MS": 1822073785596484464}.
- list / 2 / 5: **matched**; checksums {"LXR": 6814217016613019264, "MS": 6814217016613019264}.
- list / 2 / 6: **matched**; checksums {"LXR": -4751411514874569312, "MS": -4751411514874569312}.
- list / 2 / 7: **matched**; checksums {"LXR": -5344269390019663744, "MS": -5344269390019663744}.
- list / 2 / 8: **matched**; checksums {"LXR": -1902005854881060592, "MS": -1902005854881060592}.
- list / 2 / 9: **matched**; checksums {"LXR": -3988819897732224944, "MS": -3988819897732224944}.
- list / 4 / 0: **matched**; checksums {"LXR": -2213156901684999392, "MS": -2213156901684999392}.
- list / 4 / 1: **matched**; checksums {"LXR": 8802080226878545952, "MS": 8802080226878545952}.
- list / 4 / 2: **matched**; checksums {"LXR": 187043775292724808, "MS": 187043775292724808}.
- list / 4 / 3: **matched**; checksums {"LXR": -4518320798340056648, "MS": -4518320798340056648}.
- list / 4 / 4: **matched**; checksums {"LXR": 1822073785596484464, "MS": 1822073785596484464}.
- list / 4 / 5: **matched**; checksums {"LXR": 6814217016613019264, "MS": 6814217016613019264}.
- list / 4 / 6: **matched**; checksums {"LXR": -4751411514874569312, "MS": -4751411514874569312}.
- list / 4 / 7: **matched**; checksums {"LXR": -5344269390019663744, "MS": -5344269390019663744}.
- list / 4 / 8: **matched**; checksums {"LXR": -1902005854881060592, "MS": -1902005854881060592}.
- list / 4 / 9: **matched**; checksums {"LXR": -3988819897732224944, "MS": -3988819897732224944}.
- bounded-round-lxr-cache-2x-r00: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r01: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r02: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r03: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r04: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r05: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r06: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r07: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r08: failed (oom); AssertionError('ART process failed').
- bounded-round-lxr-cache-2x-r09: failed (oom); AssertionError('ART process failed').
