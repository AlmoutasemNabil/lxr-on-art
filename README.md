# Counting the Cost: Bringing Reference-Counting Garbage Collection to the Android Runtime

AlmoatasemBellah Mohd Nabil H. Abdallah · independent researcher · [almoutasem.com](https://almoutasem.com)

This repository, **LXR on ART**, is the artifact for the paper above.

An integration and correctness case study of LXR in ART, built on existing MMTk–ART work, with a **negative exploratory performance result**. This is deferred coalescing reference counting plus tracing. It is not a general verdict on LXR or reference counting.

## Headline result

The continuation test, recorded locally before the final round, failed. Successful-cell RC pause medians were **37.96–48.35 ms**, above the strict **10 ms** target. Cache completed **0/10** processes at the original **2×** heap cap. Engineering stopped.

These are handicapped exploratory container measurements: nonmoving LXR, a single GC worker and interpreted workloads. Production ART CMC was unavailable. In the 5 cells where both collectors completed, this restricted build was **11–20% slower** than ART mark-sweep in wall time, used **15–28% more memory**, and had **median pauses 20–32 times longer**. It was better on no measure.

Read the [paper (PDF)](docs/paper/counting-the-cost.pdf) or its [Word source](docs/paper/counting-the-cost.docx). The archived version is [doi:10.5281/zenodo.24908099](https://doi.org/10.5281/zenodo.24908099). Supporting material: the [generated evidence draft](docs/paper/paper-draft.txt) that supplies the paper's result tables, the [barrier benchmark summary](results/compiled-ownership/benchmark-v6/summary.json) behind its Table 3, [result table](results/bounded-round/RESULTS-TABLE.txt), [generated CSV](results/bounded-round/campaign/summary/summary.csv), [feature matrix](results/bounded-round/FEATURE-MATRIX.json), and [verbatim criteria](results/PRE-REGISTERED-CRITERIA.md).

## What is validated

- Historical tested source: **48** control outcomes matched expectations, including deliberate faults; the ungated release run completed **16,765** checked tracing cycles with **0** unexpected failures. Fault controls used diagnostic instrumentation, not the measurement binary.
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
