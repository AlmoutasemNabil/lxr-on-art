# Exploratory measurement requirements and current blockers

The user explicitly authorizes this Docker Desktop experiment. Bare metal is no longer a blocker for this exploratory task. It remains a requirement for later performance claims. LXR native allocating pilots have executed; no accepted comparison campaign samples yet. Stock MS is building. CMC is unavailable because the VM kernel lacks userfaultfd.

## Measurement-build controls

The locally recovered exact historical runner, `recovered/AndroidARC-lxr-phase1-stress-v7-final/lxr-phase1-stress-v7/harness-candidate-v7/run_stress_case.py`, requires `concurrent_enabled`, `lxr_audit` and `sanity_enabled` in preflight. Its validator depends on exact-object retirement records, controlled scan gates and sanity traversal evidence. `require_sanity=False` alone does not remove the audit/gate dependency. The recovered `core/src/util/lxr_audit.rs` owns the mutation gate and suppressed SATB evidence.

Thus changing build flags and deleting validation requirements would not establish the requested 48 outcomes. The corrected current source has been restored and rebuilt. Separate audit-on/sanity-off debug and release binaries passed all48 outcomes (26 clean and22 expected fault injections); the audit-off measurement binary has not passed those exact gate-dependent controls. If a binary retains dormant test hooks, that fact and their overhead must be disclosed; it must not be described as having all audit code compiled out. Passing the older instrumented binary is not evidence that the new measurement binary passed. No such pass is claimed here.

## Metric contract

- Wall time: fixed identical operations, timed after initial population/warmup; record each fresh process. Every accepted sample must contain an actual completed collection during that interval. More iterations are required if a cell has no GC.
- GC CPU share: GC CPU nanoseconds divided by all process CPU nanoseconds over the same interval. Include work executed on mutator threads for stopped root scanning. Summed pause wall time is not GC CPU time. Overlapping/nested phase CPU must not be double counted. If attribution is unavailable, report unavailable.
- Pauses: individual stop-the-world intervals; report per-process p50/p99/max and sample counts. Do not substitute whole concurrent-cycle wall duration. Small pause samples make p99 descriptive rather than a stable tail estimate.
- Peak RSS: report whether it is sampled timed-window RSS or process-lifetime high-water RSS. Linux wait4 ru_maxrss is process-lifetime; it cannot be presented as a timed-region peak. Keep collector/VM bookkeeping included and disclose boot-image/shared mappings.
- LXR attribution: disjoint RC, native root scan and FinalMark heap enumeration scopes. Barrier slow-path counts and sampled cost belong in a separate diagnostic run if observation affects the measurement build. Counts alone do not reveal CPU share.

## Workloads and fairness

The prepared Java workloads have bounded retained graphs, deterministic operation streams and checked live objects. They are not yet integrated into ART's restricted compiled-method gate. Functional HotSpot runs cannot establish ART correctness, the active collector, GC-inside-window, heap ratios, or performance. The graph census is implemented and LXR calibration is complete; stock calibration is pending. The planned basis is an explicit live-heap estimate, not a proved minimal executable heap. Use a common workload-specific retained-live basis and matched initial/maximum/growth bounds, not separate successful-heap minima for each collector. Record managed objects, boot-image requirements and native metadata separately. General allocation/field stores remain outside the existing compiled subset unless explicitly implemented and verified.

The requested design has180 processes;60CMC processes cannot run on this kernel. The recorded available plan has120 LXR/MS processes, with capacity failures retained. Both runtimes use interpreted workloads; no compiler-integration benefit can be inferred. The candidate uses the corrected Phase1 closeout source, not the older checkpoint.

## Charged heap occupancy is not RSS

The native helper field `post_full_managed_bytes` is a legacy field name. In LXR it reports the external collector’s charged heap occupancy, including estimated side-metadata budget. It is not physical resident memory or a count of logically live object bytes. In particular the current nonmoving profile still charges forwarding-pointer side metadata at one word per minimum-size object region, a substantial handicap. Live graph size is separately counted from shallow object sizes rounded to ART8-byte alignment. RSS comes only from Linux ru_maxrss and is labeled process-lifetime high water. Detailed capacity diagnosis is in cache-oom-diagnostic/.

## Collector identity in raw logs

The restricted LXR launcher still requests ART’s MS front-end configuration and then enables `-XX:MMTkHostTrial`, which routes the managed heap to the external LXR implementation. Consequently ART’s startup line says `Using CollectorTypeMS GC` in that process too. That line alone is not LXR identity evidence. The loaded collector artifact hash, external MMTk worker, and LXR RC/Initial/Final/Full pause records distinguish the LXR run. The clean stock MS process has neither the trial option nor an external MMTk worker.
