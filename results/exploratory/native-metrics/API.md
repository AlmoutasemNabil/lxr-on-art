Default-package Java API: `static native long[] snapshot(); static native void capture(long[] destination, int stage); static native long sizeOf(Object object);`. Load the matching variant absolute DSO with System.load.

Both snapshot/capture expose seven sequential samples:
0 CLOCK_MONOTONIC ns
1 CLOCK_PROCESS_CPUTIME_ID ns
2 Linux getrusage(RUSAGE_SELF).ru_maxrss KiB (process lifetime high-water mark)
3 ART Heap::GetTotalGcCpuTime() raw ns
4 ART Heap::GetGcCount() raw cumulative count
5 ART Heap::GetBytesAllocated() current managed allocated bytes
6 Unique MMTk GC worker Linux thread CPU ns, or -1 unavailable

capture requires a preallocated >=7-entry array. Stage 0 is silent; stages 1/2 emit records via one stderr write: SIGNAL_WINDOW stage=1/2 wall_ns=... process_cpu_ns=... gc_cpu_ns=... gc_count=... . It allocates no managed result. Sampling precedes SetLongArrayRegion and marker formatting/write; beginning marker overhead falls inside wall/CPU deltas, ending overhead after the end sample does not. snapshot allocates its result array after sampling. Neither forces GC; sequential counter samples are not atomic.

Worker discovery occurs once, so the first snapshot must happen outside timing after worker startup. It scans /proc/self/task/*/comm for exactly `MMTk GC worker`; absent/ambiguous/error yields -1. The unsigned encoded Linux thread clock ID (~tid << 3) | 6 is first validated against bracketing CLOCK_THREAD_CPUTIME_ID samples for the calling thread. Only one worker is supported. Worker CPU excludes mutator barrier work.

Stock raw GC CPU counts collector calling-thread CPU; it does not necessarily aggregate parallel workers. LXR's external collector may not populate this ART CPU counter; use worker CPU independently. ru_maxrss is process-lifetime high water, NOT window peak RSS; its delta does not measure window RSS. BytesAllocated is a current allocated-byte metric, not minimum live heap.

sizeOf(null)=0; otherwise ART Object::SizeOf gives shallow managed object size including headers and arrays. Caller must de-duplicate identities and explicitly count all workload objects. JNI reference plus ScopedObjectAccess keeps decoding and size access safe. This does not include allocator metadata, capacity, or bootstrap live heap. No minimum-live-heap calibration has been performed.

Build provenance: exact compiler flags extracted from the phase1 Soong libart_headless_smoke release module in build.module_x86_64.4.ninja. LXR uses matching phase1 source/config. Stock uses clean stock source with the same MS/no-read-barrier settings and MMTK_ART_HEADLESS_HOST_TRIAL plus ART_USE_CXX_INTERPRETER removed. Generated asm-support and aconfig include directories are reused from phase1; Runtime/Heap/Object headers come from each variant's mounted source. Stock links libart SONAME; its inline layouts are compiled from stock headers. Final runtime loading must validate linkage.

Heap::GetTotalGcCpuTime and Heap::GetGcCount are LOCAL HIDDEN in libart despite public C++ access. read_only_getters.cc supplies exact read-only definitions from matching ART runtime/gc/heap.cc (phase1 lines 1327-1333 and 1430-1439; stock equivalent excludes MMTK conditional). These hidden definitions bind locally in the helper and do not modify ART. Collector getters are inline; LXR CompletedCollections is explicitly EXPORT.

The getter shim also copies exact `CumulativeLogger::GetIterations` from runtime/base/timing_logger.cc:79-82, preserving its original MutexLock and return, because this dependency is hidden too.
