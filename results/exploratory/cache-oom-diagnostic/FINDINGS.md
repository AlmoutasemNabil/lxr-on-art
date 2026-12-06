# Cache OOM diagnosis

The correctness-only audit run reproduced the 20 MiB OOM with the same workload argv, changing only the collector wrapper. Gates were unarmed and marking mutations disabled. This is allocation diagnosis, not performance evidence. No collector source or profile was changed.

`policy-rows.json` confirms the configured limit is **5,120 pages = 20 MiB**. The first RC and next three Full pauses each report used=4,997, reserved=5,112, Immix=4,955 and LOS=42 pages. They make no accounting progress. The last Full, during the OOM/unwind path, falls to used=61 pages and releases 2,280 clean Immix data pages plus 33 LOS pages. State-dependent retention or fragmentation remains unresolved; this does **not** establish a leak.

## Three different quantities

- **Logical retained graph:** 4,063,328 aligned bytes, measured by summing this workload's actual object sizes; this excludes runtime objects and allocator/metadata overhead.
- **Charged occupancy:** the helper's `Heap::GetBytesAllocated()` result. For LXR this includes estimated side-metadata charges, not just object/data bytes. The 64 MiB calibration's 8,863,744 bytes must be called charged occupancy, not physical occupied memory.
- **Physical RSS:** not established by these page/accounting records. Neither logical graph size nor charged occupancy is a process RSS measurement.

The exact getter chain is `native-metrics/signal_metrics.cc:71` → `<AOSP_ROOT>/out/lxr-phase1-closeout-v2/art/runtime/gc/heap.h:577` → binding `api.rs:671` → MMTk used pages. In `<WORKSPACE>/results/lxr-exploratory-20261120/measurement-src-v3/core/src/policy/space.rs:356`, `reserved_pages()` explicitly adds data pages and estimated metadata pages; `util/metadata/side_metadata/global.rs:1580` sums the page-rounded metadata charges.

## Existing profile handicap

All following relative source references are under `<WORKSPACE>/results/lxr-exploratory-20261120/measurement-src-v3/`:

- `binding/binding-src/metadata.rs:26` and `object_model.rs:20` select a side forwarding-pointer table for the headless profile, avoiding ART lockword/header writes.
- `core/src/policy/immix/immixspace.rs:375` includes that table in RC Immix metadata even with this campaign's nonmoving/no-evacuation features.
- `core/src/vm/object_model.rs:655` defines forwarding-pointer metadata as one word per minimum object region; `core/src/util/constants.rs:93` defines that region as one word. On this 64-bit build this is **8 metadata bytes per 8 data bytes**, an additional approximately 100% data-page charge before other metadata and rounding.
- `core/src/plan/lxr/global.rs:289` also reserves predicted survival plus defrag headroom; the observed difference between reserved and used is only 115 pages at failure. A wrong heap limit or huge collection reserve is not supported by these records.
- `core/src/policy/immix/line.rs:21` uses 256-byte lines. `immixspace.rs:1202` conservatively skips the first dead line of each interior recyclable hole. Random replacement can produce unusable isolated holes, unlike sequential churn. This is a plausible mechanism, not a proven cause.

The forwarding metadata charge helps explain the large graph-to-budget amplification. Removing it would change the candidate/profile and is out of scope for this campaign; treat it as a handicap and future engineering question. The final release counts indicate substantial data-page reclamation after the application graph unwinds, but do not reveal how many objects were live beforehand.

No Full live-object count is available in this audit-on/sanity-off artifact. `sanity_traversal_scanned.visited_objects` is emitted only by `core/src/util/sanity/sanity_checker.rs:283`; CM packet scan counts do not answer this Full-only case.

## Later harness finding

The first v3 comparison batch was stopped after stock MS cache failed allocating the first PrintStream encoder outside timing. These older LXR logs do not establish whether their failing request was workload data or output initialization. The budget/metadata observations above remain source/log facts, but application capacity, retention, fragmentation, and leak conclusions are not established. See `../benchmark-v4/CHANGE-NOTE.md`; v4 removes output formatting/encoder allocations and reruns the workloads.
