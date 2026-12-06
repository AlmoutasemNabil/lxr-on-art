# Licence findings

The licence evidence was downloaded directly from the pinned upstream revisions; URLs and SHA-256 hashes are in [the fetch record](provenance/upstream-licences.json). This was a repository inspection, not an assumption based on the project name.

| Component | Finding | Preserved material |
| --- | --- | --- |
| ART | Apache-2.0 in the exact upstream NOTICE; individual file notices also govern | `LICENSES/ART-NOTICE`, source patch file headers |
| MMTk core | `MIT OR Apache-2.0`; confirmed by both licence files, COPYRIGHT and Cargo package metadata | both texts and COPYRIGHT in `LICENSES/` |
| MMTk ART binding | both MIT and Apache-2.0 grants present at the pinned revision | both texts in `LICENSES/` |
| AOSP atrace/cutils support | Apache-2.0 file headers and component licence files | original notices beside the selected support sources |
| New standalone research material | Apache-2.0, consistent with the research workspace's existing licence | root LICENSE and NOTICE |

The binding lineage is explicitly credited to `k-sareen/mmtk-art`. This is not a claim of the first MMTk port to ART. Original authorship names and copyright attribution are retained; workstation contacts are redacted. Unchanged upstream files are not copied into patches merely to remove public metadata. Zero-context diffs avoid reproducing unrelated unmodified contact lines.

Licence checks cover the material distributed here. No compiler output, binary, full AOSP checkout or transitive vendored crate source is included. A future binary release requires another dependency-notice review; this document does not claim exhaustive legal clearance for an unbuilt runtime. Generated merged notices for excluded prebuilt archives are deliberately omitted, rather than presented as the source distribution's licence inventory.
