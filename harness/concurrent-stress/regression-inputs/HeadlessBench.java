// Copyright 2026 The AndroidARC Authors
// SPDX-License-Identifier: Apache-2.0
import java.util.Arrays;

/** Activation-checked wrapper around the unchanged ArcBench workloads. */
public final class HeadlessBench {
    private static volatile byte[] activationRoot;
    private static boolean headless;

    private static void require(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    private static long[] snapshot() {
        long[] values = HeadlessReferenceSmoke.nativeSnapshot(headless);
        require(values != null && values.length == 7 && values[0] == 2,
                "invalid snapshot ABI");
        require(values[1] == (headless ? 1 : 0) && values[2] == 1 && values[3] == 1,
                "actual ownership/interpreter/non-zygote mismatch");
        require(values[4] >= 0, "missing actual collection counter");
        require(headless ? values[5] > 0 && values[6] >= 0 : values[5] == -1 && values[6] == -1,
                "unexpected private counter availability");
        return values;
    }
    private static long usedBytes() {
        Runtime runtime = Runtime.getRuntime();
        return runtime.totalMemory() - runtime.freeMemory();
    }
    private static void monotonic(long[] before, long[] after) {
        for (int index = 4; index < 7; ++index) {
            require(after[index] >= before[index], "native counter decreased");
        }
    }
    public static void main(String[] args) throws Exception {
        require(args.length == 6, "HeadlessBench stock|headless WORKLOAD WARMUP SAMPLES SIZE RUN_ID");
        require(args[0].equals("stock") || args[0].equals("headless"), "invalid collector");
        require(args[5].matches("[a-zA-Z0-9_-]{1,100}"), "invalid run identifier");
        headless = args[0].equals("headless");
        System.loadLibrary(System.getProperty("art.headless.smoke.library", "art_headless_smoke"));
        long[] before = snapshot();
        activationRoot = new byte[64 * 1024];
        activationRoot[0] = 37;
        activationRoot[activationRoot.length - 1] = 53;
        long completed = HeadlessReferenceSmoke.nativeCollect(headless, false);
        long[] activated = snapshot();
        require(completed > before[4] && activated[4] >= completed,
                "preflight collection did not advance the actual counter");
        require(activationRoot[0] == 37 && activationRoot[activationRoot.length - 1] == 53,
                "preflight strong large object corrupted");
        if (headless) require(activated[5] > before[5] && activated[6] > before[6],
                "actual posted allocation/pause counters did not advance");
        activationRoot = null;
        System.out.println("{\"schema\":1,\"event\":\"activation\",\"run_id\":\"" + args[5]
                + "\",\"collector\":\"" + args[0] + "\",\"snapshot_before\":" + Arrays.toString(before)
                + ",\"snapshot_after\":" + Arrays.toString(activated)
                + ",\"native_collection_return\":" + completed + "}");

        long[] workloadBefore = snapshot();
        if (args[1].equals("semantics")) {
            ArcSemantics.main(new String[0]);
        } else {
            ArcBench.main(new String[] {args[1], args[2], args[3], args[4]});
        }
        long[] workloadAfter = snapshot();
        monotonic(workloadBefore, workloadAfter);
        long usedBeforeReclaim = usedBytes();
        long reclaimCompleted = HeadlessReferenceSmoke.nativeCollect(headless, true);
        long[] reclaimed = snapshot();
        long usedAfterReclaim = usedBytes();
        require(reclaimCompleted > workloadAfter[4] && reclaimed[4] >= reclaimCompleted,
                "post-workload collection did not complete");
        monotonic(workloadAfter, reclaimed);
        // These real native deltas cover the entire ArcBench.main call: setup,
        // warmup, measured batches and JSON formatting. They are not a per-batch
        // GC-pause distribution. Reclamation is outside all batch timings.
        System.out.println("{\"schema\":1,\"event\":\"collector_counters\",\"run_id\":\"" + args[5]
                + "\",\"collector\":\"" + args[0] + "\",\"scope\":\"whole_workload_call\""
                + ",\"snapshot_before\":" + Arrays.toString(workloadBefore)
                + ",\"snapshot_after\":" + Arrays.toString(workloadAfter)
                + ",\"snapshot_after_reclaim\":" + Arrays.toString(reclaimed)
                + ",\"reclaim_collection_return\":" + reclaimCompleted
                + ",\"runtime_used_bytes_before_reclaim\":" + usedBeforeReclaim
                + ",\"runtime_used_bytes_after_reclaim\":" + usedAfterReclaim
                + ",\"pause_comparison\":\"incomplete_stock_metric_unavailable\"}");
    }
}
