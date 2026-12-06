# Scope of the exploratory signal check

This experiment concerns the corrected, restricted ART–LXR integration in a Docker Desktop Linux VM. It does not establish the performance of the LXR algorithm in general, a compiler-integrated LXR implementation, or Android on a phone.

Both workload executions use ART's interpreter with JIT disabled. The LXR profile is nonmoving, uses one GC worker, disables lazy decrements, and includes the correctness-first native-reference integration. The stock MS runtime uses zero auxiliary parallel/concurrent GC threads so its collector-thread CPU counter covers its collector work. CPU affinity is restricted to two VM logical CPUs; host CPU frequency and host scheduling are uncontrolled.

The requested production CMC baseline cannot run through its required userfaultfd path on this kernel. CMC results are unavailable. MS is not substituted for a production CMC result. Any hypothesis about superiority to CMC therefore remains untested.

The audit-off/sanity-off measurement artifact has not passed the exact 48 historical gate-dependent controls. Separate audit-on/sanity-off builds of the corrected logic passed 26 clean and 22 expected fault outcomes. Those controls depend on hooks absent from measurement. Allocating measurement pilots have their own live-graph and payload checks, which do not replace the full concurrency/reference control suite.

Equal requested heap limits are a configuration comparison, not equal object capacity or equal total process memory. LXR's charged budget includes estimated side metadata, including forwarding-pointer metadata unused by this nonmoving profile. Stock MS checks the managed allocation footprint against its growth limit; collector bitmap/card mappings are separate. The graph census, charged post-Full occupancy and Linux RSS must remain distinct. The live-heap basis is a disclosed estimate, not a proof of the smallest executable heap. Capacity failures remain failures; successful samples at a different heap cannot replace them.

The attribution DSO is separate from measurement. Native-owner rescan visits recorded promoted owners, including records with empty native-edge sets; it is not the same operation as the ordinary root callback. Those scopes are nested within pause CPU. FinalMark enumeration is nested within the whole FinalMark discovery scope, itself part of the Final pause. Adding nested times would double count.

Barrier counters count only covered ABI/core entries. They omit native or inline exits before those entry points. They do not measure barrier CPU cost. Per-pause cumulative samples include startup and warmup; approximate timed ranges derived from these samples are not atomic boundary counts.

RSS is the process high-water mark through the end-of-timing native snapshot, including startup, warmup, boot images and runtime/native bookkeeping. It is not timed-window-only peak, average RSS, or an observation of process shutdown. Pause p99 values are descriptive nearest-rank statistics from the observed pauses, not validated estimates of a device's long-run latency tail.

The first campaign was superseded after a lazy PrintStream encoder allocation caused an MS cache OOM outside timing. V4 preallocates output storage, recalibrates heaps, and reruns all cells; no superseded timings are pooled. Earlier LXR cache OOMs cannot independently establish application-allocation failure.
