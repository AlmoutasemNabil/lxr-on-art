# Reproducing the artifact

## Scope

Engineering stopped after the locally pre-registered continuation gate failed. No new collector optimization, build or runtime benchmark was performed during release preparation. Patch reconstruction and saved-data regeneration have been checked; a clean runtime build and replay have **not**.

The measurement configuration is exploratory and handicapped: interpreted allocation-heavy workloads, nonmoving LXR, one GC worker, in a Linux container environment. Production ART CMC was unavailable. Do not describe these results as a general result about LXR or reference counting. Refer to the generated paper, feature matrix, protocol and failure ledgers.

## Regenerate the paper from saved evidence

From the repository root, with Python and its standard library:

```sh
python3 -B docs/paper/generate_paper.py
```

This reads the compact result JSON files; it does not run ART. Numeric claims, the quoted pre-registered criteria and tables are generated from recorded evidence. `docs/paper/numeric-provenance.json` maps them to inputs, hashes and calculations. `docs/provenance/data-regeneration.json` records the release check. No raw-log archive is needed to regenerate the paper; it is needed to replay log validators against the complete original log streams.

## Reconstruct sources

Use `docs/provenance/patches.json` for the exact URLs and commit hashes. Fetch separate checkouts named `art`, `mmtk-core`, and `mmtk-art` as siblings in a new work directory. Check out each recorded upstream commit, then apply its `patches/<component>/series` in order. For each patch, inside the appropriate checkout:

```sh
git apply --check --unidiff-zero --index "$ARTIFACT/patches/$COMPONENT/$PATCH"
git apply --unidiff-zero --index "$ARTIFACT/patches/$COMPONENT/$PATCH"
```

Set the three shell variables to your artifact location, component name and current line from its `series` file. Zero-context patches are intentional: they avoid copying unrelated upstream metadata. The first patch is the integration before the bounded optimization round; the next contains the bounded-round changes. These are reconstructed source stages, not a claim to preserve the original development commit history. The stock ART comparator has no native source delta from the pinned upstream commit.

The core patches modify the upstream layout. The binding patches put the tested binding sources in upstream `mmtk/src` and add the standalone workspace under `research/headless`; its core dependency refers to the sibling `mmtk-core`. Path relocation and privacy substitutions are release-only changes, recorded with original and released file hashes. They have not been runtime-tested. The ART generated prebuilt archive and its aggregated binary notices are excluded and must be recreated as appropriate before a runtime build.

An independent nonexecuting patch check is available:

```sh
python3 -B harness/release/check_patches.py --art "$ART_TREE" --mmtk-core "$CORE_TREE" --mmtk-art "$BINDING_TREE"
```

This uses temporary Git indices based on the recorded commits and compares the resulting trees with the manifest. It does not overwrite working-tree files or build code.

The AOSP project revision inventory records project HEADs, not a cleanliness audit of every non-ART checkout. The saved manifest contains floating defaults; recorded revisions take precedence. Dependencies, prebuilts, Rust toolchains, JDK, Cargo crates and a compatible Linux environment must be obtained separately. Historical container image digests do not guarantee image availability.

## Harness and layout

`harness/bounded-round`, `harness/exploratory` and `harness/concurrent-stress` preserve fixtures, test drivers, validators, analysis and historical build recipes at their original relative suffixes. `harness/support` contains selected tools, benchmarks and the small platform adapter. They include failed and superseded attempts as evidence, not additional validated configurations. The exported final source sequence is authoritative for the final candidate.

The old layout mixed scripts and results. For historical driver reuse, create a separate working directory and overlay the corresponding harness and result subdirectories, then replace path placeholders with your own paths. The pre-release absolute paths, user identities and hostnames were intentionally removed. `<WORKSPACE>`, `<AOSP_ROOT>`, `<USER_HOME>` and other angle-bracket placeholders are data markers, not runnable shell paths. Stable operating-system interfaces, such as procfs and system executables, remain where needed. Some recipes depend on historical generated Ninja graphs and boot-image overlays; they are not a turnkey clean build. Reconstructing those dependencies remains unverified work.

## Separate raw evidence

The uncompressed raw logs exceed the requested Git size budget. `results/raw-log-manifest.json` lists archive members, byte counts, original hashes and scrubbed hashes. `docs/provenance/raw-archive.json` records the local compressed archive and its hash. The archive is prepared for a later Zenodo deposit; no deposit, upload or DOI has been created. It contains scrubbed logs and raw audit streams, no full upstream trees or binaries. Extract into a temporary directory and merge its `results/` paths into a copy of this artifact to run the historical log validators. Do not overwrite frozen original evidence.

## What remains unvalidated

No clean build or fresh runtime replay; no production CMC comparison; no bare-metal or ARM64 performance result; no evacuation or parallel-worker performance evaluation; no claim of general algorithmic superiority; no proof that finite tests cover every runtime interleaving. Original result hashes identify historical bytes, not compiled binaries that can be fetched from this repository.
