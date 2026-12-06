# Phase 1 close-out — LXR correctness

**Status: closed for the declared research configuration.** The required ungated long runs passed on native reference fix v2 + core reuse fix v2. Phase 2 may now begin; this checkpoint makes no performance claim.

| Profile | Duration | Passed tracing cycles | Failed | Pass/fail per 1,000 |
|---|---:|---:|---:|---:|
| Release | 28,808.713 s (8 h) | 54,141 | 0 | 1000 / 0 |
| Debug | 7,202.025 s (2 h) | 2,939 | 0 | 1000 / 0 |

Each process used four application threads, allocation pressure, random shared-array/graph mutations, weak reads and object drops, with recorded seeds and no scheduling gate or explicit GC. Every completed tracing cycle—Final or Full—had a nonempty native heap sanity traversal. RC pauses were counted separately: 216,571 release and 11,734 debug. Master seeds were 1837649152041 and 835029184671 respectively. Restricted inline compiled array stores executed; allocation and Reference.get remained interpreted.

The original ungated pilots exposed real defects that the accepted gated campaign missed: retained Java referents could lose their RC leases, and recycled RC-dead holes could retain stale object-identity metadata. The native fix also repairs the analogous system-weak lease path found during source review. Three failed native pilots remain failed in the ledger. Setup/build errors and a malformed diagnostic-log pilot are also retained; the logger was corrected without relaxing the checker. The corrected candidate passed 48 existing control outcomes (26 clean, 22 detected intentional omissions), both short pilots, the single soft-before-OOME testcase in both profiles, and the long runs above. The earlier 48,000 gated runs remain evidence for their original binary.

**GAP-REF-001 is a documented design limitation:** reference processing occurs at tracing Final/Full; referents are retained through RC pauses. Weak/soft/phantom queueing and finalizers can be delayed until tracing. No RC-time reference processor was added. At the first pressure-induced OOME, all 64 soft-only referents were cleared in both profiles.

**Scope and remaining work:** one GC worker, nonmoving x86_64, sanity/audit instrumentation enabled, existing Linux container. This is finite correctness evidence, not exhaustive scheduling, full Java/ART compatibility or production readiness. Evacuation and parallel GC workers remain required before a competitive performance evaluation; otherwise any result must explicitly describe the handicapped configuration. Lazy decrements and nursery lazy sweeping remain disabled. General compiled allocation/field stores/calls, bare-metal Linux with fixed CPU affinity/frequency, production CMC plus mark-sweep baselines at equal heaps, ARM64 feasibility, allocation-heavy workload/heap sweeps and end-to-end metrics remain for later phases.

Detailed evidence: LONG-STRESS.md; long-stress-summary.json; CORRECTIONS.md; feature-matrix.json; ledger-non-control-table.md; ledger-closeout-addendum.md; reference-design-limitation.md. Complete checker patches: validator-diff-v4-v5.patch and validator-diff-v5-v6.patch.
