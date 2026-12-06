# AllocationSignal workload preparation

This standalone Java 8 source prepares functional allocation workloads. The
provided host HotSpot runs are smoke checks only, never LXR or CMC results.
Elapsed nanoseconds describe this workload invocation and establish no GC, RSS,
CPU, or collector performance claim. No ART driver or restricted compiler gate is
integrated. Java reference field and array stores still require future compiler
and runtime integration review.

Compile and run from this directory:

```sh
'<ANDROID_STUDIO>/Contents/jbr/Contents/Home/bin/javac' --release 8 -d classes AllocationSignal.java
'<ANDROID_STUDIO>/Contents/jbr/Contents/Home/bin/java' -cp classes AllocationSignal churn 128 64 10001 42 101
python3 smoke.py
```

CLI: `AllocationSignal churn|list|cache liveNodes payloadBytes iterations seed
[warmupIterations]`. Seeds are signed 64-bit integers, including zero. Default
warmup is `min(iterations, 10000)`. Inputs are bounded: 1–1,000,000 nodes,
1–1,048,576 bytes per payload, at most 256 MiB total retained payload, and
1–1,000,000,000 measured operations (warmup may also be zero). These bounds are
validation limits, not a guarantee that a particular device has sufficient memory.

- `churn`: replace one slot per operation in a bounded ring of retained nodes.
- `list`: retire the head and append a new tail, keeping the retained list length
  fixed, including at capacity one.
- `cache`: fixed direct-mapped capacity; alternate guaranteed hit reads with
  guaranteed eviction misses. Keys map to their slot, using two possible keys per
  slot. The global operation parity continues through warmup.

Each allocated node and its touched byte array enter the retained graph. Each
node has an immutable token and immutable payload checksum; reads and retirement
check the full payload checksum. Initialization and warmup occur before timing.
Full retained-set verification occurs before and after timing. The final consumed
checksum includes those verification passes. No growing operation history or
other growing auxiliary structure is retained, and `System.gc()` is never called.
Temporary replacement overlap can occur during an operation; retained node counts
are fixed at operation boundaries. A fixed-state LCG drives tokens/cache slot
selection, so operation counts and logical checksums do not depend on collector
choice. Checksumming and payload initialization intentionally form part of the
measured workload; this is not a pure allocator microbenchmark.

The two stdout lines are JSON `begin` and `end` events. Each includes parameters,
seed, planned/measured operation count, before/after retained counts, elapsed
nanoseconds, consumed checksum, measured allocations, cache hits, and evictions.
The begin event reports zero elapsed time and zero measured counters; its after
count is the currently verified pre-window count. The end event reports actual
elapsed time and post-window verified count. Allocations count node/payload pairs,
not JVM allocation bytes. Retained counts count nodes, excluding payload arrays,
slot arrays, and runtime metadata. Timing ends before final verification and JSON
serialization. Output allocation happens outside the measured window.

The future ART driver must independently establish that GC actually happens
inside each measured window and capture its own runtime evidence. This program
does not observe GC. Calibration to a common live heap across workload shapes,
runtime configurations, or collectors remains pending; matching node counts or
payload sizes is not evidence of equal total live heap.

`smoke.py` compiles with `--release 8`, runs each mode twice for three input sets
(including single-node and extreme seed cases), compares all JSON fields except
elapsed time, checks fixed counts and allocation/hit/eviction counts, and tests
input rejection. Raw stdout/stderr and a summary are retained in `logs/`.
