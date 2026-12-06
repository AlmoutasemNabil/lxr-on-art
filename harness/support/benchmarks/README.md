# ART workload suite

`java/ArcBench.java` produces the same Java classes/DEX for baseline and experimental
ART. It emits JSON for acyclic allocations, cycles with descendants, ordinary
and volatile reference overwrites, overlapping bulk array copies, long-chain
disposal, and a primitive arithmetic control. A batch is the unit of work;
different workloads are not equivalent operations and must not be compared with
one another as throughput.

Reported percentiles are **whole-batch wall times, not GC pause times**. Collect
ART GC logs/Perfetto separately to attribute pauses. `total_batch_ns` excludes
setup, warmup, sample sorting, and reporting. Use multiple fresh processes,
alternate baseline/experimental order, identical heap limits, pinned source and
toolchain revisions, and recorded JIT/AOT mode. Keep raw samples/logs and metadata.
Warmup counts are configurable and do not prove steady state; inspect stability.

The ordinary `overwrite` workload is intentionally optimizable: intermediate
field stores and self-assignment may disappear after optimization. Its returned
checksum and volatile sink do not guarantee those stores execute. Inspect
optimized code or use an interpreter configuration before interpreting it as
reference-store traffic.

The separate `volatile-overwrite` workload uses volatile reference fields, making
each access observable under Java's volatile semantics. Its timings include
volatile ordering and synchronization costs as well as any reference barrier
cost; it does not isolate a plain write barrier. Both overwrite workloads compute
the same checksum for identical arguments. The primitive control provides a
non-reference arithmetic workload.

Cycles and bulk copies are required correctness/compatibility cases, not optional
performance outliers. A collector which leaks cyclic objects has not passed.

Running these classes on the Mac's bundled HotSpot JVM only validates the harness.
It is **not an Android benchmark**. The standalone C++ engine has different object
layout and execution costs and must never be compared to these Java results as
evidence that ARC improves ART. Device power/thermal/frame results require a
physical Android device; a Linux container can establish host correctness and
host ART behavior only.

The host runner records a deterministic shuffled workload order, whole-process
CPU time and peak RSS from GNU time, and validates all checksums using an
independent arithmetic oracle in `tools/validate-benchmarks.py`. Process resource
figures include startup/warmup; batch JSON does not. A shuffled baseline alone
does not replace alternating baseline/modified runs on the same machine.

The first restricted host comparison is defined in
[`headless-comparison-protocol.json`](headless-comparison-protocol.json).
It is blocked on native Java collector ownership. Both variants need the same
headless build profile, including the C++ interpreter and matching barrier/TLAB
settings; adding `-Xint` to the earlier normal ART baseline is insufficient.
The preferred control is stock MS ownership in the same eventual binary as the
candidate, with actual collector selection verified at runtime. The earlier JIT
baseline also used different Docker file sharing and is historical context only.

The present runner still hardcodes JIT and runs one variant at a time. Its
reference-semantic preflight must also receive the actual candidate collector
selection before it can validate that candidate. Do not feed standalone C++ or
MockVM timings into an ART speedup report. The protocol records the required
paired runs and metrics; it is not evidence that the comparison has executed.

`java/ArcSemantics.java` is a separate compatibility fixture suite. Its eight
cases exercise alias/null stores, rooted cycles, overlapping and partially
failing arraycopy, atomic stores, reflection, live reference referents, volatile
publication/monitors, and exception paths. `System.gc()` provides collection
opportunities; the suite does not assert that a collection occurred, prove
unreachable cycles are reclaimed, or validate finalization/resurrection. ART's
full runtime/reference tests remain necessary. Compile with
`bash tools/check-java-semantics.sh compile`; the host build/test runner executes
the same DEX with interpreter and JIT-enabled ART configurations.

`java/ReferenceSemantics.java` separately requires observable reference-queue
delivery for an unreachable cycle with aliased weak references and an unreachable
phantom referent. It also tests soft-reference clearing before heap-allocation
OOM, finalizer resurrection followed by a second collection without a second
finalization, and preservation of a strongly rooted weak/soft/phantom fixture
through those collection opportunities. These exercise the Java contracts for
[weak references](https://docs.oracle.com/en/java/javase/11/docs/api/java.base/java/lang/ref/WeakReference.html),
[soft references](https://docs.oracle.com/en/java/javase/11/docs/api/java.base/java/lang/ref/SoftReference.html),
[phantom references](https://docs.oracle.com/en/java/javase/11/docs/api/java.base/java/lang/ref/PhantomReference.html),
and [finalization](https://docs.oracle.com/en/java/javase/11/docs/api/java.base/java/lang/Object.html#finalize()).
Finalization is a legacy behavior that a compatible runtime must handle; it is
not a recommended application ownership mechanism.

A sixth case holds a monitor on one thread while another thread is blocked on
it, observes weak-reference collection, and verifies stable identity hashes,
exclusive ownership, and successful monitor handoff afterward. This guards the
ART header's identity/monitor state during future forwarding changes. It does
not force a particular object to move or inspect the runtime's lock encoding.

The runner requires a 64 MiB heap, uses bounded waits, and fails if an observation
does not occur within the test budget. Such a timeout is not by itself proof of
a Java-specification violation: explicit collection requests are not deadlines.
No fixture calls `Reference.clear()` or `enqueue()` to manufacture a pass. Queue
delivery does not measure reclaimed bytes, prove all collector races correct,
or establish atomic weak clearing across mutator threads. The tests run before
host benchmarks and their OOM/GC timings are discarded. Compile with
`bash tools/check-reference-semantics.sh compile`; run the actual built ART with
`bash tools/run-art-container.sh references`.
