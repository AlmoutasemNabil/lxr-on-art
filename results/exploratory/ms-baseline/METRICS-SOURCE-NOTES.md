# Stock MS metrics

Pinned ART: 6484611fd45e69db9f33f98bfd6864014b030ecf.

`runtime/gc/collector/garbage_collector.cc:193-221` scopes ThreadCpuNanoTime around GarbageCollector::Run/RunPhases. This is calling-thread CPU, not wall time, and excludes worker CPU. `runtime/gc/heap.cc:1274` GetTotalGcCpuTime sums collector counters. Native unmodified dump output reports throughput per cpu-time, not the raw nanosecond counter. JNI access to the public native method can obtain raw exact counter if dynamically exported symbols permit.

MS can parallelize: `runtime/gc/collector/mark_sweep.cc:858-865` GetThreadCount returns configured parallel or concurrent count plus the main GC thread. To make the existing CPU counter complete for GC execution, use explicit `-XX:ParallelGCThreads=0 -XX:ConcGCThreads=0`, and report the choice. `runtime/parsed_options.cc:203-208` accepts both. This choice does change default stock threading and therefore must be common/explicit in the experiment.

`-verbose:gc` is insufficient for all collection pause records. `runtime/gc/heap.cc:2949-2991` LogGC conditions non-explicit output on slow thresholds while in jank-perceptible process state (CareAboutPauseTimes at :233). Use `-XX:LongPauseLogThreshold=0 -XX:LongGCLogThreshold=0` (accepted at parsed_options.cc:215-220), foreground/jank-perceptible process state, and ANDROID_LOG_TAGS='*:i'. Each INFO GC freed record includes collection kind, per-pause durations, and total wall duration. Check actual collection count against parsed records before trusting tail quantiles. Durations are truncated to microseconds in the logging code.

`-XX:DumpGCPerformanceOnShutdown` (parsed_options.cc:221) emits cumulative wall timings and pauses. Heap::DumpGcPerformanceInfo :1278-1322 prints Total time spent in GC, Total GC time, total paused time, collection counts. Those GC times are wall, not CPU. SIGQUIT invokes runtime cumulative dumps but must be outside timed measurement boundaries.

## Heap cap accounting

Stock MS bounds Java allocations rather than all collector/native mappings. `runtime/gc/heap-inl.h:447-476` computes `new_footprint = num_bytes_allocated_ + alloc_size` and rejects growth above `growth_limit_`. The adjacent allocation-trigger comment at :480 explicitly distinguishes Java allocated bytes from native allocation while maintaining Java heap bounds. `runtime/gc/accounting/space_bitmap.cc:83-98` allocates bitmap memory with a separate anonymous MemMap of ComputeBitmapSize(heap_capacity). `runtime/gc/accounting/card_table.cc:56-73` likewise allocates a separate card-table anonymous mapping sized heap_capacity/kCardSize +256. These side mappings are not debited from the Java allocated-byte cap in that allocation check. Heap size also differs from object payload because object/allocator overhead and fragmentation still matter. Equal requested `-Xmx` across stock and an LXR fixed budget that charges side metadata is therefore not equal usable object capacity or equal process/native footprint. Record this accounting asymmetry rather than relabeling equal command-line caps as equal effective capacity.

## Future build shortcut

Clean ART supports `ART_HOST_CODEGEN_ARCHS=x86_64` (`art/build/codegen.go:44-50`, space-separated list; unset means all supported architectures). This narrows host compiler/disassembler sources and ARM VIXL dependencies without changing requested MS/no-read-barrier collector configuration. Not applied to this campaign: VIXL already built when evaluated, and changing architecture defines would regenerate graph and rebuild existing ART objects. Current receipt preserves production default host codegen selection.

## Observed shutdown CPU output

Fresh MS smoke also showed `Runtime::~Runtime` shutdown output `GC CPU time ... out of process CPU time ...` (`runtime/runtime.cc:388`), alongside cumulative per-collector details. These displayed values use PrettyDuration and are rounded; JNI exact nanosecond counters remain preferable for measurement. Smoke selected CollectorTypeMS and logged10 explicit mark sweep collections,8/8 semantics checks, no imageless fallback.

Single same-runtime CMC FG+BG behavior probe selected CollectorTypeCMC, warned userfaultfd unsupported (Operation not permitted), explicitly fell back to stop-the-world compaction, then exited139/SIGSEGV before a successful logged collection. This is availability/behavior evidence, not CMC performance.
