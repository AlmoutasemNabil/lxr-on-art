# Scope and exclusions

Included: final upstream-based source patch sequences, fixtures, historical drivers and validators, analysis scripts, reports, compact per-process JSON, summaries, protocols, feature matrices and failure ledgers. Failed attempts are retained and labelled by their historical filenames; they do not become successful runs merely by appearing in the artifact.

Full Rust source snapshots, modified ART overlays, AOSP checkouts, vendored Git-repo tooling, generated binaries, compiler outputs, boot images, caches and local operational continuation notes are excluded. Their omission is recorded in `docs/provenance/exclusions.json`; complete histories of the earliest experiments were outside the earlier paper artifact and are not silently claimed to be present here.

Large raw logs and raw audit streams are a separate local archive intended for Zenodo, with per-file hashes. No archive was uploaded and no public release or visibility change was made.

Items needing care: historical scripts assume a mixed source/result layout and generated build graphs; the source export relocates the binding workspace; the measurements do not validate those packaging edits. Superseded diagnostic source snapshots are excluded; their associated records remain evidence, not a promise to reconstruct every historical failed build. Only the pinned final and pre-bounded source stages have complete exported sequences. A future runtime-binary release needs transitive dependency licence review. Authorship and publication metadata remain for the human authors to settle.
