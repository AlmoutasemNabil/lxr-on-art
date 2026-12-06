# Logging correction

The first campaign is superseded, not combined with v4. In `runs/campaign-ms-cache-2x-r00/stderr.log`, allocation fails in `StreamEncoder` while the first `emit("begin")` creates an 8 KiB buffer after warmup. This is a measurement-output failure, not demonstrated Node/payload failure. Prior LXR cache OOM causes remain unproven.

V4 initializes a 4096-byte ASCII output buffer and 20-byte digit buffer before population. It emits through `PrintStream.write(byte[],offset,length)`, avoiding StringBuilder, boxing, Arrays.toString, and the text encoder in the successful output path. The pinned `libcore/ojluni/src/main/java/java/io/PrintStream.java:585` byte-write path directly delegates to the underlying stream; lazy encoder initialization is in `getTextOut()` at line439. Result output remains outside the native timing boundaries. The workload, verification and operation ordering are unchanged.

The writer is private, single-threaded, and used only with fixed ASCII keys, the three validated workload names, and bounded numeric records. The largest record is under1KiB. Negative-accumulation decimal conversion handles Long.MIN_VALUE. Nine local JVM checks compare v3/v4 endpoint fields for all workloads at seeds0, Long.MIN_VALUE and Long.MAX_VALUE; elapsed time and scope labels are deliberately excluded. These are serializer checks, not ART correctness/performance results.

Recalibrate all six combinations because the resident output buffer changes bootstrap occupancy. Re-run MS cache at the old2x heap and LXR cache at the old4x heap as separate regression pilots. Then freeze a new campaign using identical seeds/order and new heap estimates, retaining every fresh-process attempt. No prior campaign time is accepted into the new aggregate.
