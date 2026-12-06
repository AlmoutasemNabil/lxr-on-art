// Copyright 2026 The AndroidARC Authors
// SPDX-License-Identifier: Apache-2.0

/** Matched post-SuspendAll/pre-ResumeAll pauses around the whole ArcBench main. */
public final class HeadlessPauseProbe {
    public static native void beginWindow(boolean headless);
    // count, total_ns, max_ns, overflow, followed by every pause duration.
    public static native long[] endWindow(boolean headless);

    private static void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
    private static long[] snapshot(boolean headless) {
        long[] values = HeadlessReferenceSmoke.nativeSnapshot(headless);
        require(values != null && values.length == 7 && values[0] == 2,
                "invalid native activation receipt");
        require(values[1] == (headless ? 1 : 0) && values[2] == 1 && values[3] == 1,
                "requires exact selected heap mode, forced interpreter and non-zygote runtime");
        require(values[4] >= 0, "invalid actual GC counter");
        require(headless ? values[5] > 0 && values[6] >= 0 : values[5] == -1 && values[6] == -1,
                "invalid private counter availability");
        return values;
    }
    private static void validate(long[] values) {
        require(values != null && values.length >= 4 && values[0] == values.length - 4
                && values[1] >= 0 && values[2] >= 0 && values[3] == 0,
                "invalid or incomplete native pause receipt");
        long total = 0;
        long maximum = 0;
        for (int i = 4; i < values.length; ++i) {
            require(values[i] >= 0 && total <= Long.MAX_VALUE - values[i],
                    "invalid pause duration or total overflow");
            total += values[i];
            maximum = Math.max(maximum, values[i]);
        }
        require(total == values[1] && maximum == values[2], "pause summary mismatch");
    }
    private static String json(String value) {
        StringBuilder out = new StringBuilder("\"");
        for (int i = 0; i < value.length(); ++i) {
            char c = value.charAt(i);
            if (c == '\\' || c == '"') out.append('\\').append(c);
            else if (c < 32) {
                out.append("\\u");
                String hex = Integer.toHexString(c);
                for (int j = hex.length(); j < 4; ++j) out.append('0');
                out.append(hex);
            } else out.append(c);
        }
        return out.append('"').toString();
    }
    public static void main(String[] args) throws Exception {
        require(args.length == 5 && (args[0].equals("headless") || args[0].equals("stock")),
                "usage: HeadlessPauseProbe headless|stock WORKLOAD WARMUP SAMPLES SIZE");
        boolean headless = args[0].equals("headless");
        System.loadLibrary(System.getProperty("art.headless.smoke.library", "art_headless_smoke"));
        long before = snapshot(headless)[4];
        beginWindow(headless);
        long completed;
        long[] preflight;
        try {
            completed = HeadlessReferenceSmoke.nativeCollect(headless, false);
        } finally {
            preflight = endWindow(headless);
        }
        validate(preflight);
        require(completed > before && snapshot(headless)[4] >= completed,
                "preflight actual completed collection did not advance");
        require(preflight[0] > 0 && preflight[1] > 0 && preflight[2] > 0,
                "preflight collection produced no measured GC pause");

        String[] benchmark = {args[1], args[2], args[3], args[4]};
        long[] pauses;
        beginWindow(headless);
        try {
            // Includes class initialization, setup, warmup, measured batches,
            // summary computation and ArcBench's output formatting/printing.
            ArcBench.main(benchmark);
        } finally {
            pauses = endWindow(headless);
        }
        validate(pauses);
        StringBuilder durations = new StringBuilder("[");
        for (int i = 4; i < pauses.length; ++i) {
            if (i != 4) durations.append(',');
            durations.append(pauses[i]);
        }
        durations.append(']');
        System.out.println("{\"schema\":1,\"event\":\"gc-pauses\",\"collector\":" + json(args[0])
                + ",\"workload\":" + json(args[1])
                + ",\"phase_scope\":\"whole-ArcBench.main-including-setup-warmup-printing\""
                + ",\"pause_boundary\":\"post-SuspendAll-to-pre-ResumeAll\""
                + ",\"preflight_pause_count\":" + preflight[0]
                + ",\"count\":" + pauses[0] + ",\"total_ns\":" + pauses[1]
                + ",\"max_ns\":" + pauses[2] + ",\"overflow\":" + pauses[3]
                + ",\"pause_ns\":" + durations + "}");
    }
}
