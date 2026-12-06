// Copyright 2026 The AndroidARC Authors
// SPDX-License-Identifier: Apache-2.0
import java.lang.ref.PhantomReference;
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.SoftReference;
import java.lang.ref.WeakReference;
import java.lang.reflect.Constructor;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;

/** Explicit headless/stock ART correctness trial. Never silently changes mode. */
public final class HeadlessReferenceSmoke {
    private static final int MAX_ATTEMPTS = 64;
    private static final long WAIT_NS = 15_000_000_000L;
    private static volatile Object strongRoot;
    private static volatile Object loaderRoot;
    private static volatile Finalizable resurrected;
    private static final AtomicInteger FINALIZATIONS = new AtomicInteger();
    private static long requests;
    private static int passed;
    private static String stage = "activation";
    private static boolean expectedHeadless;
    // abi, active-profile, forced-interpreter, non-zygote, completed-GCs,
    // actual posted-allocation bytes, actual completed-pause nanoseconds.
    public static native long[] nativeSnapshot(boolean headless);
    public static native long nativeCollect(boolean headless, boolean clearSoft);

    private static final class Node {
        final int value;
        Node next;
        Node(int value) { this.value = value; }
    }
    @SuppressWarnings("deprecation")
    private static final class Finalizable {
        final int value = 73;
        final Finalizable self = this;
        @Override protected void finalize() {
            resurrected = this;
            FINALIZATIONS.incrementAndGet();
        }
    }
    private static void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
    private static String json(String value) {
        return value.replace("\\", "\\\\").replace("\"", "\\\"")
                .replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t");
    }
    private static long[] snapshot() {
        long[] values = nativeSnapshot(expectedHeadless);
        require(values != null && values.length == 7 && values[0] == 2,
                "invalid native activation receipt");
        require(values[1] == (expectedHeadless ? 1 : 0) && values[2] == 1 && values[3] == 1,
                "requires exact selected heap mode, forced interpreter and non-zygote runtime");
        require(values[4] >= 0, "invalid actual GC counter");
        require(expectedHeadless ? values[5] > 0 && values[6] >= 0 : values[5] == -1 && values[6] == -1,
                "invalid private counter availability");
        return values;
    }
    private static void collect(boolean clearSoft) {
        long before = snapshot()[4];
        long completed = nativeCollect(expectedHeadless, clearSoft);
        requests++;
        long[] after = snapshot();
        require(completed > before && after[4] >= completed,
                "native collection did not advance actual completed-collection counter");
    }
    private static void passed(String name) {
        passed++;
        long[] counters = snapshot();
        System.out.println("{\"schema\":2,\"event\":\"case\",\"name\":\"" + name
                + "\",\"status\":\"passed\",\"collections\":" + counters[4]
                + ",\"collector\":\"" + mode() + "\",\"allocated_bytes\":" + metric(counters[5]) + "}");
    }
    private static String mode() { return expectedHeadless ? "headless" : "stock"; }
    private static String metric(long value) { return expectedHeadless ? Long.toString(value) : "null"; }
    private static void budget(long start, int attempts, String operation) {
        require(attempts < MAX_ATTEMPTS && System.nanoTime() - start < WAIT_NS,
                operation + " exceeded 64 collections / 15 seconds");
    }
    private static void queued(ReferenceQueue<Object> queue, Reference<?>... expected)
            throws Exception {
        Set<Reference<?>> remaining = new HashSet<>();
        for (Reference<?> reference : expected) require(remaining.add(reference), "duplicate fixture");
        long start = System.nanoTime();
        int attempts = 0;
        while (true) {
            Reference<?> reference;
            while ((reference = queue.poll()) != null) {
                require(remaining.remove(reference), "unexpected/repeated queue entry in " + stage);
            }
            if (remaining.isEmpty()) break;
            budget(start, attempts++, "reference queue delivery in " + stage);
            collect(false);
            Thread.sleep(10);
        }
        require(queue.poll() == null, "extra queue entry");
        Reference.reachabilityFence(expected);
    }
    private static WeakReference<Object> installStrong(ReferenceQueue<Object> queue, int value) {
        Node node = new Node(value);
        node.next = node;
        strongRoot = node;
        return new WeakReference<>(node, queue);
    }
    private static void checkStrong(WeakReference<Object> reference, int value) {
        Node node = (Node) strongRoot;
        require(reference.get() == node && node.value == value && node.next == node,
                "strong object/cycle damaged");
    }
    private static WeakReference<Object> installNonMovableArray(ReferenceQueue<Object> queue)
            throws Exception {
        Class<?> runtimeType = Class.forName("dalvik.system.VMRuntime");
        Object runtime = runtimeType.getMethod("getRuntime").invoke(null);
        Object[] array = (Object[]) runtimeType.getMethod("newNonMovableArray", Class.class, int.class)
                .invoke(runtime, Object.class, 1);
        Node child = new Node(97);
        child.next = child;
        array[0] = child;
        strongRoot = array;
        return new WeakReference<>(child, queue);
    }
    private static void checkNonMovableArray(WeakReference<Object> reference) {
        Object[] array = (Object[]) strongRoot;
        Node child = (Node) array[0];
        require(array.length == 1 && child != null && child.value == 97
                && child.next == child && reference.get() == child,
                "small nonmovable array lost its strong child/cycle");
        // End this helper frame before the next collection so interpreter
        // registers cannot accidentally retain the child after its slot clears.
    }
    private static void clearNonMovableArrayElement() {
        ((Object[]) strongRoot)[0] = null;
    }
    private static void checkEmptyNonMovableArray() {
        Object[] array = (Object[]) strongRoot;
        require(array.length == 1 && array[0] == null, "rooted nonmovable array was corrupted");
    }
    private static void strong() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        WeakReference<Object> old = installStrong(queue, 11);
        collect(false);
        checkStrong(old, 11);
        require(queue.poll() == null, "strong object cleared");
        WeakReference<Object> replacement = installStrong(queue, 29);
        queued(queue, old);
        require(old.get() == null, "overwrite ownership failed");
        checkStrong(replacement, 29);
        strongRoot = null;
        queued(queue, replacement);
        require(replacement.get() == null, "null overwrite retained old owner");
        WeakReference<Object> child = installNonMovableArray(queue);
        collect(false);
        checkNonMovableArray(child);
        require(queue.poll() == null, "rooted nonmovable array child was enqueued");
        clearNonMovableArrayElement();
        queued(queue, child);
        require(child.get() == null, "nonmovable array null store retained old child");
        checkEmptyNonMovableArray();
        strongRoot = null;
    }
    private static WeakReference<Object> weakLos(ReferenceQueue<Object> queue) {
        byte[] bytes = new byte[256 * 1024];
        bytes[0] = 19;
        return new WeakReference<>(bytes, queue);
    }
    private static void weak() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        WeakReference<Object> reference = weakLos(queue);
        queued(queue, reference);
        require(reference.get() == null, "weak-only large referent survived");
    }
    private static SoftReference<byte[]> newSoft(ReferenceQueue<Object> queue) {
        byte[] bytes = new byte[256 * 1024];
        bytes[0] = 41;
        bytes[bytes.length - 1] = 42;
        return new SoftReference<>(bytes, queue);
    }
    private static void checkSoftCanaries(SoftReference<byte[]> reference) {
        byte[] value = reference.get();
        require(value != null && value[0] == 41 && value[value.length - 1] == 42,
                "normal non-emergency Full did not retain soft referent");
        Reference.reachabilityFence(value);
    }
    private static void soft() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        SoftReference<byte[]> reference = newSoft(queue);
        collect(false);
        if (expectedHeadless) {
            checkSoftCanaries(reference); // frame ends before explicit clear-soft collection
            require(queue.poll() == null, "retained soft reference was enqueued");
        } else {
            // This profile uses stock MarkSweep, whose InitializePhase forces
            // clear-soft for every non-sticky collection. nativeCollect requests
            // Full, so false is not a promise of soft retention in stock mode.
            require(reference.get() == null, "stock MarkSweep Full did not clear soft referent");
            queued(queue, reference);
            // Exercise the explicit clear request on a fresh referent instead
            // of counting an already-cleared reference as another success.
            reference = newSoft(queue);
        }
        collect(true);
        require(reference.get() == null, "explicit native clear-soft request was ignored");
        queued(queue, reference);
    }
    private static Reference<?>[] newFinalizable(ReferenceQueue<Object> weakQueue,
                                                ReferenceQueue<Object> phantomQueue) {
        Finalizable value = new Finalizable();
        return new Reference<?>[] { new WeakReference<>(value, weakQueue),
                new PhantomReference<>(value, phantomQueue) };
    }
    private static WeakReference<Object> releaseResurrection(ReferenceQueue<Object> queue) {
        Finalizable value = resurrected;
        require(value != null && value.value == 73 && value.self == value,
                "finalizer zombie/resurrected fields damaged");
        WeakReference<Object> after = new WeakReference<>(value, queue);
        resurrected = null;
        return after;
    }
    private static boolean hasResurrected() {
        return FINALIZATIONS.get() == 1 && resurrected != null;
    }
    private static void finalization() throws Exception {
        ReferenceQueue<Object> weakQueue = new ReferenceQueue<>();
        ReferenceQueue<Object> phantomQueue = new ReferenceQueue<>();
        Reference<?>[] references = newFinalizable(weakQueue, phantomQueue);
        long start = System.nanoTime();
        int attempts = 0;
        // Never call runFinalization(): an unbounded managed wait would obscure
        // the collector's own timeout. The real ART finalizer daemon must run.
        while (!hasResurrected()) {
            budget(start, attempts++, "finalizer resurrection");
            collect(false);
            Thread.sleep(10);
        }
        require(FINALIZATIONS.get() == 1, "finalizer ran more than once");
        require(references[0].get() == null, "weak referent survived initial finalization");
        queued(weakQueue, references[0]);
        collect(false);
        require(phantomQueue.poll() == null, "phantom queued while referent was resurrected/rooted");
        WeakReference<Object> after = releaseResurrection(weakQueue);
        queued(weakQueue, after);
        queued(phantomQueue, references[1]);
        require(after.get() == null && FINALIZATIONS.get() == 1 && resurrected == null,
                "post-finalization reclamation/finalizer-once failed");
        Reference.reachabilityFence(references);
    }
    private static WeakReference<?>[] newCycle(ReferenceQueue<Object> queue) {
        Node a = new Node(1), b = new Node(2);
        a.next = b; b.next = a;
        return new WeakReference<?>[] {new WeakReference<>(a, queue), new WeakReference<>(b, queue)};
    }
    private static void cycles() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        WeakReference<?>[] references = newCycle(queue);
        queued(queue, references);
        for (WeakReference<?> reference : references) require(reference.get() == null, "cycle survived");
    }
    private static WeakReference<?>[] loadPayload(String path, ReferenceQueue<Object> queue)
            throws Exception {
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
    private static void nativeLoader(String payload) throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        WeakReference<?>[] references = loadPayload(payload, queue);
        collect(false);
        checkLoaderLive(references);
        require(queue.poll() == null, "rooted loader graph enqueued");
        loaderRoot = null;
        queued(queue, references);
        for (WeakReference<?> reference : references) require(reference.get() == null,
                "released loader/class/static graph survived repeated Full collections");
    }
    private static void checkLoaderLive(WeakReference<?>[] references) {
        // End the frame containing temporary strong results before removing the
        // loader root. Forced-interpreter register liveness must not pin them.
        for (WeakReference<?> reference : references) require(reference.get() != null,
                "rooted loader lost native-owned class/static data");
    }
    public static void main(String[] args) throws Exception {
        try {
            require(args.length == 2 && (args[0].equals("headless") || args[0].equals("stock")),
                    "usage: HeadlessReferenceSmoke headless|stock <separate-payload.dex>");
            expectedHeadless = args[0].equals("headless");
            System.loadLibrary(System.getProperty("art.headless.smoke.library", "art_headless_smoke"));
            long[] initial = snapshot();
            collect(false);
            passed(stage);
            stage = "strong-overwrite-null"; strong(); passed(stage);
            stage = "weak-large-object"; weak(); passed(stage);
            stage = "soft-retain-explicit-clear"; soft(); passed(stage);
            stage = "finalizer-resurrection-phantom"; finalization(); passed(stage);
            stage = "unreachable-cycle"; cycles(); passed(stage);
            stage = "native-classloader-dexcache"; nativeLoader(args[1]); passed(stage);
            long[] end = snapshot();
            require(end[4] > initial[4], "actual collector counter did not advance");
            if (expectedHeadless) require(end[5] > initial[5] && end[6] > initial[6],
                    "actual headless allocation/pause counters did not advance");
            require(passed == 7 && FINALIZATIONS.get() == 1, "incomplete suite");
            System.out.println("{\"schema\":2,\"event\":\"summary\",\"suite\":\"headless-reference-smoke\","
                    + "\"status\":\"passed\",\"cases\":7,\"finalizations\":1,\"native_gc_requests\":" + requests
                    + ",\"collections_before\":" + initial[4] + ",\"collections_after\":" + end[4]
                    + ",\"collector\":\"" + mode() + "\",\"headless_private_metrics\":\""
                    + (expectedHeadless ? "measured" : "unavailable_stock") + "\""
                    + ",\"allocated_bytes_before\":" + metric(initial[5]) + ",\"allocated_bytes_after\":" + metric(end[5])
                    + ",\"pause_ns_before\":" + metric(initial[6]) + ",\"pause_ns_after\":" + metric(end[6]) + "}");
        } catch (Throwable failure) {
            System.out.println("{\"schema\":2,\"event\":\"failure\",\"stage\":\"" + stage
                    + "\",\"error\":\"" + json(failure.toString()) + "\"}");
            throw failure;
        }
    }
}
