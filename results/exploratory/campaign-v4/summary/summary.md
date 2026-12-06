# Manifest-selected run summary

> Exploratory container measurements only; these summaries do not establish a collector performance claim.
> RSS is the median process high-water reading through the end-of-timing snapshot, including startup/warmup; not timed-window-only peak or full-process shutdown RSS.
> GC CPU share is the median of per-run GC CPU / process CPU ratios; pause percentiles pool individual pauses, not run percentiles.
> Some cells lack complete paired evidence. Do not infer relative timing or RSS for those cells; restrict comparisons to complete checksum-matched cells and this exploratory configuration.

Counts: {"failed": 40, "incomplete": 0, "invalid": 0, "missing": 0, "passed": 80}

| Workload | Heap ratio | MiB | Collector | Passed / expected | Failed / missing / invalid / incomplete | Wall median [min, max] s | Process CPU median s | GC CPU share median | RSS median KiB | Pooled pause p50 / p99 / max ms (n) |
|---|---|---|---|---|---|---|---|---|---|---|
| cache | 2 | 8.234375 | LXR | 0 / 10 | 10 / 0 / 0 / 0 | — [—, —] | — | — | — | — / — / — (0) |
| cache | 2 | 8.234375 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 9.30898 [9.22292, 9.782] | 9.2812 | 0.00812927 | 45692 | 2.245 / 2.96 / 3.318 (220) |
| cache | 4 | 16.46875 | LXR | 0 / 10 | 10 / 0 / 0 / 0 | — [—, —] | — | — | — | — / — / — (0) |
| cache | 4 | 16.46875 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 9.16294 [9.08497, 9.50326] | 9.15637 | 0.00330697 | 54496 | 2.287 / 3.265 / 3.265 (50) |
| churn | 2 | 8.234375 | LXR | 0 / 10 | 10 / 0 / 0 / 0 | — [—, —] | — | — | — | — / — / — (0) |
| churn | 2 | 8.234375 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 14.9151 [14.7575, 16.1333] | 14.85 | 0.00857204 | 45488 | 1.649 / 2.188 / 3.139 (540) |
| churn | 4 | 16.46875 | LXR | 10 / 10 | 0 / 0 / 0 / 0 | 22.1386 [21.8553, 22.5704] | 22.1537 | 0.293176 | 78186 | 179.662 / 212.926 / 228.5 (367) |
| churn | 4 | 16.46875 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 14.7282 [14.5292, 16.4529] | 14.7126 | 0.0037186 | 56132 | 1.47 / 2.291 / 2.515 (110) |
| list | 2 | 8.234375 | LXR | 0 / 10 | 10 / 0 / 0 / 0 | — [—, —] | — | — | — | — / — / — (0) |
| list | 2 | 8.234375 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 15.0731 [14.9089, 15.4963] | 15.01 | 0.0072124 | 45636 | 1.32 / 1.793 / 18.861 (500) |
| list | 4 | 16.46875 | LXR | 10 / 10 | 0 / 0 / 0 / 0 | 22.3858 [22.1696, 23.2237] | 22.3867 | 0.287621 | 75854 | 181.757 / 211.1 / 213.473 (359) |
| list | 4 | 16.46875 | MS | 10 / 10 | 0 / 0 / 0 / 0 | 14.9433 [14.7863, 15.3449] | 14.9276 | 0.00357386 | 55132 | 1.333 / 1.595 / 1.616 (114) |

Pause scope: individual pauses pooled across passed runs within each cell; runs with more pauses have more weight. Quantiles use nearest rank. Missing values are shown as —. Per-metric sample counts and missing counts are in summary.json.

GC kind counts (LXR pause phases; stock collection log lines within markers):

- cache / 2 / LXR: null; contributing runs 0/0.
- cache / 2 / MS: {"Alloc mark sweep": 110, "Alloc sticky mark sweep": 110}; contributing runs 10/10.
- cache / 4 / LXR: null; contributing runs 0/0.
- cache / 4 / MS: {"Alloc mark sweep": 30, "Alloc sticky mark sweep": 20}; contributing runs 10/10.
- churn / 2 / LXR: null; contributing runs 0/0.
- churn / 2 / MS: {"Alloc mark sweep": 270, "Alloc sticky mark sweep": 270}; contributing runs 10/10.
- churn / 4 / LXR: {"LXR kind=1": 347, "LXR kind=2": 10, "LXR kind=3": 10}; contributing runs 10/10.
- churn / 4 / MS: {"Alloc mark sweep": 60, "Alloc sticky mark sweep": 50}; contributing runs 10/10.
- list / 2 / LXR: null; contributing runs 0/0.
- list / 2 / MS: {"Alloc mark sweep": 250, "Alloc sticky mark sweep": 250}; contributing runs 10/10.
- list / 4 / LXR: {"LXR kind=1": 339, "LXR kind=2": 10, "LXR kind=3": 10}; contributing runs 10/10.
- list / 4 / MS: {"Alloc mark sweep": 60, "Alloc sticky mark sweep": 54}; contributing runs 10/10.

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
- cache / 4 / 0: **incomplete**; checksums {"MS": 8582223257238940118}; LXR: failed or missing endpoint checksum.
- cache / 4 / 1: **incomplete**; checksums {"MS": 1266173951623161456}; LXR: failed or missing endpoint checksum.
- cache / 4 / 2: **incomplete**; checksums {"MS": 5902400643988153005}; LXR: failed or missing endpoint checksum.
- cache / 4 / 3: **incomplete**; checksums {"MS": -5085275997056272738}; LXR: failed or missing endpoint checksum.
- cache / 4 / 4: **incomplete**; checksums {"MS": -6537692473448268829}; LXR: failed or missing endpoint checksum.
- cache / 4 / 5: **incomplete**; checksums {"MS": 7993339119910484089}; LXR: failed or missing endpoint checksum.
- cache / 4 / 6: **incomplete**; checksums {"MS": -4512812415184636004}; LXR: failed or missing endpoint checksum.
- cache / 4 / 7: **incomplete**; checksums {"MS": -7134294520977510081}; LXR: failed or missing endpoint checksum.
- cache / 4 / 8: **incomplete**; checksums {"MS": 637328392196914251}; LXR: failed or missing endpoint checksum.
- cache / 4 / 9: **incomplete**; checksums {"MS": -218944104382865490}; LXR: failed or missing endpoint checksum.
- churn / 2 / 0: **incomplete**; checksums {"MS": -5805445524564554976}; LXR: failed or missing endpoint checksum.
- churn / 2 / 1: **incomplete**; checksums {"MS": -2147582839027515360}; LXR: failed or missing endpoint checksum.
- churn / 2 / 2: **incomplete**; checksums {"MS": -1835003506734156216}; LXR: failed or missing endpoint checksum.
- churn / 2 / 3: **incomplete**; checksums {"MS": 5907388247147862456}; LXR: failed or missing endpoint checksum.
- churn / 2 / 4: **incomplete**; checksums {"MS": -8913747741624255632}; LXR: failed or missing endpoint checksum.
- churn / 2 / 5: **incomplete**; checksums {"MS": -1979656378045858176}; LXR: failed or missing endpoint checksum.
- churn / 2 / 6: **incomplete**; checksums {"MS": -1549171038943748704}; LXR: failed or missing endpoint checksum.
- churn / 2 / 7: **incomplete**; checksums {"MS": -5966117698558162816}; LXR: failed or missing endpoint checksum.
- churn / 2 / 8: **incomplete**; checksums {"MS": 4277564222632888592}; LXR: failed or missing endpoint checksum.
- churn / 2 / 9: **incomplete**; checksums {"MS": 4741105004100315216}; LXR: failed or missing endpoint checksum.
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
- list / 2 / 0: **incomplete**; checksums {"MS": -2213156901684999392}; LXR: failed or missing endpoint checksum.
- list / 2 / 1: **incomplete**; checksums {"MS": 8802080226878545952}; LXR: failed or missing endpoint checksum.
- list / 2 / 2: **incomplete**; checksums {"MS": 187043775292724808}; LXR: failed or missing endpoint checksum.
- list / 2 / 3: **incomplete**; checksums {"MS": -4518320798340056648}; LXR: failed or missing endpoint checksum.
- list / 2 / 4: **incomplete**; checksums {"MS": 1822073785596484464}; LXR: failed or missing endpoint checksum.
- list / 2 / 5: **incomplete**; checksums {"MS": 6814217016613019264}; LXR: failed or missing endpoint checksum.
- list / 2 / 6: **incomplete**; checksums {"MS": -4751411514874569312}; LXR: failed or missing endpoint checksum.
- list / 2 / 7: **incomplete**; checksums {"MS": -5344269390019663744}; LXR: failed or missing endpoint checksum.
- list / 2 / 8: **incomplete**; checksums {"MS": -1902005854881060592}; LXR: failed or missing endpoint checksum.
- list / 2 / 9: **incomplete**; checksums {"MS": -3988819897732224944}; LXR: failed or missing endpoint checksum.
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
- campaign-v4-lxr-list-2x-r00: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r00: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r00: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r00: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r01: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r01: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r01: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r01: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r02: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r02: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r02: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r02: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r03: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r03: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r03: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r03: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r04: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r04: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r04: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r04: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r05: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r05: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r05: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r05: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r06: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r06: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r06: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r06: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r07: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r07: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r07: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r07: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r08: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r08: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r08: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r08: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-list-2x-r09: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-4x-r09: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-churn-2x-r09: failed (oom); AssertionError('ART process failed').
- campaign-v4-lxr-cache-2x-r09: failed (oom); AssertionError('ART process failed').
