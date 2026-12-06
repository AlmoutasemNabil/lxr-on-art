// Copyright 2026 The AndroidARC Authors
// SPDX-License-Identifier: Apache-2.0
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.WeakReference;
import java.lang.reflect.Constructor;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Paths;

/** One rooted-loader observation. Diagnostic only, never a timing measurement. */
public final class HeadlessLoaderDiagnostic {
    private static volatile Object loaderRoot;
    private static boolean headless;

    private static void require(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    private static long[] snapshot() {
        long[] values = HeadlessReferenceSmoke.nativeSnapshot(headless);
        require(values != null && values.length == 7 && values[0] == 2,
                "invalid native snapshot ABI");
        require(values[1] == (headless ? 1 : 0) && values[2] == 1 && values[3] == 1,
                "wrong collector/interpreter/non-zygote ownership");
        require(values[4] >= 0 && (headless ? values[5] > 0 && values[6] >= 0
                : values[5] == -1 && values[6] == -1), "invalid native counters");
        return values;
    }
    private static WeakReference<?>[] loadPayload(String path, ReferenceQueue<Object> queue)
            throws Exception {
        // Keep this creation sequence identical to HeadlessReferenceSmoke.
        byte[] dex = Files.readAllBytes(Paths.get(path));
        Class<?> loaderType = Class.forName("dalvik.system.InMemoryDexClassLoader");
        Constructor<?> constructor = loaderType.getConstructor(ByteBuffer.class, ClassLoader.class);
        ClassLoader loader = (ClassLoader) constructor.newInstance(ByteBuffer.wrap(dex), null);
        Class<?> payload = loader.loadClass("HeadlessLoaderPayload");
        require(((Integer) payload.getMethod("run").invoke(null)).intValue() == 42,
                "separate DEX payload resolution/invocation failed");
        Object token = payload.getField("TOKEN").get(null);
        loaderRoot = loader;
        return new WeakReference<?>[] {new WeakReference<>(loader, queue),
                new WeakReference<>(payload, queue), new WeakReference<>(token, queue)};
    }
    private static int markerBits(WeakReference<?>[] markers) {
        int bits = 0;
        for (int index = 0; index < markers.length; index++) {
            if (markers[index].get() != null) bits |= 1 << index;
        }
        return bits; // All temporary strong results end with this helper frame.
    }
    private static void reportMarkers(String phase, int bits, long[] counters) {
        System.out.println("{\"schema\":1,\"suite\":\"headless-loader-diagnostic\",\"event\":\"markers\""
                + ",\"phase\":\"" + phase + "\",\"collector\":\"" + (headless ? "headless" : "stock")
                + "\",\"loader_root_present\":" + (loaderRoot != null)
                + ",\"loader_live\":" + ((bits & 1) != 0) + ",\"class_live\":" + ((bits & 2) != 0)
                + ",\"token_live\":" + ((bits & 4) != 0) + ",\"collections\":" + counters[4] + "}");
        System.out.flush();
    }
    private static void inspectLiveClass(WeakReference<?>[] markers) throws Exception {
        Object value = markers[1].get();
        if (value == null) {
            System.out.println("{\"schema\":1,\"suite\":\"headless-loader-diagnostic\",\"event\":\"class-inspection\","
                    + "\"status\":\"skipped_class_marker_cleared\"}");
            return;
        }
        require(value instanceof Class<?>, "live class marker has wrong type");
        Class<?> payload = (Class<?>) value;
        // This inspection happens only after the post-GC liveness row is emitted.
        // Never reload a missing class through loaderRoot: that would hide loss.
        Object token = payload.getField("TOKEN").get(null);
        boolean tokenMatches = token != null && token == markers[2].get();
        boolean loaderMatches = payload.getClassLoader() == loaderRoot;
        int result = ((Integer) payload.getMethod("run").invoke(null)).intValue();
        System.out.println("{\"schema\":1,\"suite\":\"headless-loader-diagnostic\",\"event\":\"class-inspection\","
                + "\"status\":\"queried_live_class\",\"static_token_present\":" + (token != null)
                + ",\"token_matches_marker\":" + tokenMatches + ",\"loader_matches_root\":" + loaderMatches
                + ",\"run_result\":" + result + "}");
        System.out.flush();
        require(token != null && tokenMatches && loaderMatches && result == 42,
                "live class static/native state is inconsistent");
        Reference.reachabilityFence(value);
        Reference.reachabilityFence(token);
    }
    public static void main(String[] args) throws Exception {
        require(args.length == 2 && (args[0].equals("stock") || args[0].equals("headless")),
                "HeadlessLoaderDiagnostic stock|headless <separate-payload.dex>");
        headless = args[0].equals("headless");
        System.loadLibrary(System.getProperty("art.headless.smoke.library", "art_headless_smoke"));
        snapshot();
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        WeakReference<?>[] markers = loadPayload(args[1], queue);
        int before = markerBits(markers);
        long[] initial = snapshot();
        reportMarkers("before_gc", before, initial);
        require(before == 7, "payload markers already missing before explicit collection");
        long completed = HeadlessReferenceSmoke.nativeCollect(headless, false);
        long[] after = snapshot();
        require(completed > initial[4] && after[4] >= completed,
                "actual native collection counter did not advance");
        int live = markerBits(markers);
        reportMarkers("after_gc", live, after);
        inspectLiveClass(markers);
        System.out.println("{\"schema\":1,\"suite\":\"headless-loader-diagnostic\",\"event\":\"summary\","
                + "\"status\":\"" + (live == 7 ? "rooted_graph_observed_live" : "observed_broken_rooted_graph")
                + "\",\"collector\":\"" + args[0] + "\",\"native_gc_requests\":1,\"collections_before\":"
                + initial[4] + ",\"collections_after\":" + after[4]
                + ",\"scope\":\"diagnostic_only_no_timing_measurement\"}");
        System.out.flush();
        Reference.reachabilityFence(markers);
        Reference.reachabilityFence(queue);
        require(live == 7, "rooted loader graph has cleared markers; see diagnostic rows");
    }
}
