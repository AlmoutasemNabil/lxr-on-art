#!/usr/bin/env python3
"""Generate headline quantities, criteria and CSV from saved research records.
SPDX-License-Identifier: Apache-2.0
"""
import csv,json
from pathlib import Path
root=Path(__file__).resolve().parents[2]
data=root/'results/bounded-round'
gate=json.loads((data/'campaign/rc-gate.json').read_text())
checks=json.loads((data/'correctness-summary.json').read_text())
protocol=json.loads((data/'protocol.json').read_text())
summary=json.loads((data/'campaign/summary/summary.json').read_text())
medians=[c['rc_pooled_p50_ns']/1e6 for c in gate['cells'] if c['rc_pooled_p50_ns'] is not None]
cache=next(c for c in gate['cells'] if c['workload']=='cache' and c['heap_ratio']==min(x['heap_ratio'] for x in gate['cells']))
def _cell(w,h,c):
 return next((x for x in summary['cells'] if x['workload']==w and x['heap_ratio']==h and x['collector']==c),None)
_wall=[];_rss=[];_p50=[]
for x in summary['cells']:
 if x['collector']!='LXR' or x['passed']!=x['expected']:continue
 m=_cell(x['workload'],x['heap_ratio'],'MS')
 if not m or m['passed']!=m['expected']:continue
 _wall.append(x['metrics']['wall_seconds']['median']/m['metrics']['wall_seconds']['median'])
 _rss.append(x['metrics']['peak_rss_kib']['median']/m['metrics']['peak_rss_kib']['median'])
 _p50.append(x['pauses']['p50_ns']/m['pauses']['p50_ns'])
def _pct(a):return f"{round((min(a)-1)*100)}–{round((max(a)-1)*100)}%"
text=f'''# Counting the Cost: Bringing Reference-Counting Garbage Collection to the Android Runtime

AlmoatasemBellah Mohd Nabil H. Abdallah · independent researcher · [almoutasem.com](https://almoutasem.com)

This repository, **LXR on ART**, is the artifact for the paper above.

An integration and correctness case study of LXR in ART, built on existing MMTk–ART work, with a **negative exploratory performance result**. This is deferred coalescing reference counting plus tracing. It is not a general verdict on LXR or reference counting.

## Headline result

The continuation test, recorded locally before the final round, failed. Successful-cell RC pause medians were **{min(medians):.2f}–{max(medians):.2f} ms**, above the strict **{gate['threshold_ns_strictly_below']/1e6:g} ms** target. Cache completed **{cache['completed_runs']}/{cache['expected_runs']}** processes at the original **{cache['heap_ratio']:g}×** heap cap. Engineering stopped.

These are handicapped exploratory container measurements: nonmoving LXR, a single GC worker and interpreted workloads. Production ART CMC was unavailable. In the {len(_wall)} cells where both collectors completed, this restricted build was **{_pct(_wall)} slower** than ART mark-sweep in wall time, used **{_pct(_rss)} more memory**, and had **median pauses {round(min(_p50))}–{round(max(_p50))} times longer**. It was better on no measure.

Read the [paper (PDF)](docs/paper/counting-the-cost.pdf) or its [Word source](docs/paper/counting-the-cost.docx). The archived version is [doi:10.5281/zenodo.24908099](https://doi.org/10.5281/zenodo.24908099). Supporting material: the [generated evidence draft](docs/paper/paper-draft.txt) that supplies the paper's result tables, the [barrier benchmark summary](results/compiled-ownership/benchmark-v6/summary.json) behind its Table 3, [result table](results/bounded-round/RESULTS-TABLE.txt), [generated CSV](results/bounded-round/campaign/summary/summary.csv), [feature matrix](results/bounded-round/FEATURE-MATRIX.json), and [verbatim criteria](results/PRE-REGISTERED-CRITERIA.md).

## What is validated

- Historical tested source: **{checks['controls']['completed']}** control outcomes matched expectations, including deliberate faults; the ungated release run completed **{checks['stress']['completed_tracing_cycles']:,}** checked tracing cycles with **{checks['stress']['unexpected_failures']}** unexpected failures. Fault controls used diagnostic instrumentation, not the measurement binary.
- Release preparation: each upstream-based patch sequence reconstructs its recorded target tree; manuscript quantities and the gate regenerate from saved data. Scrub and archive hash checks are documented under `docs/provenance/`.
- Original and released hashes distinguish evidence from privacy/path substitutions. Historical validation is not claimed to validate every later packaging edit.

## What is not validated

A clean rebuild and fresh runtime replay; production CMC comparisons; bare-metal or ARM64 performance; evacuation or parallel-worker performance; arbitrary interleavings beyond finite tests. Historical build recipes depend on generated build graphs and boot-image overlays that are not bundled. No claim of general algorithmic superiority is made.

## Layout

```text
patches/       Ordered ART, MMTk core and ART-binding deltas; exact bases in provenance
harness/       Fixtures, drivers, validators, analysis, historical recipes, release checks
results/       Reports, compact JSON/CSV, ledgers, protocols, feature matrix, raw-log index
docs/          Paper, reproduction guide, licensing, provenance, scrub and exclusion reports
LICENSES/      Exact upstream licence texts and attribution
LICENSE        Licence for new standalone research material
NOTICE         Component attribution and distribution scope
```

Full upstream source trees, AOSP, binaries, boot images and caches are excluded. Large raw logs are outside Git in a scrubbed local archive prepared for a later Zenodo deposit; [the manifest](results/raw-log-manifest.json) and [archive receipt](docs/provenance/raw-archive.json) provide hashes. The Zenodo record is doi:10.5281/zenodo.24908099.

## Reproduce

Start with [REPRODUCING.md](docs/REPRODUCING.md). To regenerate the paper and headline data without executing ART:

```sh
python3 -B docs/paper/generate_paper.py
python3 -B harness/release/render_readme.py
```

Fetch each upstream at the exact commit in [patch provenance](docs/provenance/patches.json), then apply its ordered series with `git apply --unidiff-zero --index`. The guide explains the source layout, dependencies, raw-log restoration and the limits of the historical build recipes. [Scope and exclusions](docs/SCOPE-AND-EXCLUSIONS.md) lists material needing care.

## Licences and prior work

ART's pinned NOTICE specifies Apache-2.0. MMTk core and the inherited ART binding each provide MIT and Apache-2.0 grants; those grants and notices are preserved. The root licence does not relicense inherited components. See [licence findings](docs/LICENSING.md), [NOTICE](NOTICE), and [verified related work](docs/paper/related-work.json). The binding derives from the existing `k-sareen/mmtk-art` integration; this is not claimed as the first MMTk port to ART.

## AI-use disclosure

Implementation, experiments, data analysis and drafting were AI-assisted under human direction. Human authors remain responsible for source review, citations, licensing decisions and publication claims. Generated claims and finite passing tests do not substitute for independent replication.
'''
(root/'README.md').write_text(text)
criteria='# Locally pre-registered hypothesis and stopping criteria\n\nCopied verbatim from `bounded-round/protocol.json`; the saved protocol is the authority. Registration was local, not independently notarized.\n\n> '+protocol['hypothesis']+'\n\n'
criteria+='\n\n'.join('> '+x for x in protocol['falsification_and_stop'])+'\n'
(root/'results/PRE-REGISTERED-CRITERIA.md').write_text(criteria)
with (data/'campaign/summary/summary.csv').open('w',newline='') as f:
 writer=csv.writer(f)
 writer.writerow(['workload','heap_ratio','collector','passed','expected','wall_seconds_median','gc_cpu_percent_median','pause_p50_ns','pause_p99_ns','pause_max_ns','peak_rss_kib_median'])
 for c in summary['cells']:
  metrics=c.get('metrics',{});pauses=c.get('pauses',{})
  def median(k):return metrics.get(k,{}).get('median','')
  writer.writerow([c['workload'],c['heap_ratio'],c['collector'],c['passed'],c['expected'],median('wall_seconds'),(median('gc_cpu_share')*100 if median('gc_cpu_share') not in ('',None) else ''),pauses.get('p50_ns',''),pauses.get('p99_ns',''),pauses.get('max_ns',''),median('peak_rss_kib')])
print('Generated README, verbatim criteria and summary CSV from saved records.')
