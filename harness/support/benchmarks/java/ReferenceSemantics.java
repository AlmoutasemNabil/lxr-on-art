// SPDX-License-Identifier: Apache-2.0
import java.lang.ref.PhantomReference;
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.SoftReference;
import java.lang.ref.WeakReference;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BooleanSupplier;

/** Behavioral collector checks, deliberately separate from timing workloads. */
public final class ReferenceSemantics {
    private static final long WAIT_NS = 20_000_000_000L;
    private static final Object STRONG_ROOT = new Object();
    private static final AtomicInteger FINALIZATIONS = new AtomicInteger();
    private static volatile Resurrecting resurrected;

    private static final class Node {
        Node next;
    }

    @SuppressWarnings("deprecation")
    private static final class Resurrecting {
        final int value = 42;
        Resurrecting cycle = this;

        @Override
        protected void finalize() {
            resurrected = this;
            FINALIZATIONS.incrementAndGet();
        }
    }

    private static void require(boolean condition, String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static void await(String operation, BooleanSupplier completed) throws Exception {
        long started = System.nanoTime();
        while (!completed.getAsBoolean()) {
            if (System.nanoTime() - started > WAIT_NS) {
                throw new AssertionError(operation + " not observed within test budget");
            }
            System.gc();
            System.runFinalization();
            Thread.sleep(10);
        }
    }

    private static void queued(ReferenceQueue<Object> queue, Reference<?>... expected)
            throws Exception {
        Set<Reference<?>> remaining = new HashSet<>();
        for (Reference<?> reference : expected) {
            require(remaining.add(reference), "fixture contains duplicate reference");
        }
        await("reference queue delivery", () -> {
            Reference<?> reference;
            while ((reference = queue.poll()) != null) {
                require(remaining.remove(reference), "unexpected or repeated queue entry");
            }
            return remaining.isEmpty();
        });
        require(queue.poll() == null, "extra queue entry after completion");
        Reference.reachabilityFence(expected);
    }

    // Factories end the allocating frame before collection is requested. No
    // test calls clear()/enqueue(); evidence must come from the runtime itself.
    private static WeakReference<?>[] weakCycle(ReferenceQueue<Object> queue) {
        Node first = new Node();
        Node second = new Node();
        first.next = second;
        second.next = first;
        return new WeakReference<?>[] {
            new WeakReference<>(first, queue), new WeakReference<>(first, queue),
            new WeakReference<>(second, queue)
        };
    }

    private static void checkWeakCycle() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        WeakReference<?>[] references = weakCycle(queue);
        queued(queue, references);
        for (WeakReference<?> reference : references) {
            require(reference.get() == null, "queued weak reference retained its referent");
        }
    }

    private static Reference<?>[] phantomObject(ReferenceQueue<Object> queue) {
        Object object = new Object();
        return new Reference<?>[] {
            new WeakReference<>(object, queue), new PhantomReference<>(object, queue)
        };
    }

    private static void checkPhantom() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        Reference<?>[] references = phantomObject(queue);
        queued(queue, references);
        require(references[0].get() == null && references[1].get() == null,
                "collected phantom fixture exposed a referent");
    }

    private static SoftReference<byte[]> softPayload(ReferenceQueue<Object> queue) {
        return new SoftReference<>(new byte[8 * 1024 * 1024], queue);
    }

    private static void exhaustHeap() {
        // A fixed 64 MiB heap makes this a bounded heap-allocation OOM, not a
        // native-memory or thread-exhaustion test. Keep every block live until
        // the failing allocation; otherwise optimization could drop pressure.
        byte[][] blocks = new byte[128][];
        boolean exhausted = false;
        try {
            for (int i = 0; i < blocks.length; i++) {
                blocks[i] = new byte[1024 * 1024];
                blocks[i][0] = (byte) i;
            }
        } catch (OutOfMemoryError expected) {
            exhausted = true;
        }
        Reference.reachabilityFence(blocks);
        require(exhausted, "bounded pressure did not exhaust the configured heap");
    }

    private static void checkSoftPressure() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        SoftReference<byte[]> reference = softPayload(queue);
        exhaustHeap();
        // SoftReference's contract requires clearing softly reachable objects
        // before heap allocation throws OOM; it promises no earlier deadline.
        require(reference.get() == null, "soft referent survived heap-allocation OOM");
        queued(queue, reference);
    }

    private static WeakReference<Resurrecting> finalizable(ReferenceQueue<Object> queue) {
        return new WeakReference<>(new Resurrecting(), queue);
    }

    private static Reference<?>[] releaseResurrected(ReferenceQueue<Object> queue) {
        Resurrecting object = resurrected;
        require(object != null && object.value == 42 && object.cycle == object,
                "resurrected object's fields or cycle were damaged");
        Reference<?>[] references = {
            new WeakReference<>(object, queue), new PhantomReference<>(object, queue)
        };
        resurrected = null;
        return references;
    }

    private static void checkResurrection() throws Exception {
        ReferenceQueue<Object> queue = new ReferenceQueue<>();
        WeakReference<Resurrecting> before = finalizable(queue);
        await("finalizer resurrection", () -> FINALIZATIONS.get() == 1 && resurrected != null);
        require(before.get() == null, "weak reference was not cleared before finalization");
        queued(queue, before);
        Reference<?>[] after = releaseResurrected(queue);
        queued(queue, after);
        require(after[0].get() == null, "released resurrection remains weakly accessible");
        require(FINALIZATIONS.get() == 1, "finalizer executed more than once");
        require(resurrected == null, "object resurrected again after second collection");
    }

    private static void checkMonitorAndHash() throws Exception {
        Object monitor = new Object();
        int hash = System.identityHashCode(monitor);
        CountDownLatch owned = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        AtomicInteger entered = new AtomicInteger();
        AtomicInteger workerFailures = new AtomicInteger();
        Thread owner = new Thread(() -> {
            try {
                synchronized (monitor) {
                    owned.countDown();
                    release.await();
                    if (System.identityHashCode(monitor) != hash) {
                        workerFailures.incrementAndGet();
                    }
                }
            } catch (Throwable failure) {
                workerFailures.incrementAndGet();
            }
        }, "arc-monitor-owner");
        Thread contender = new Thread(() -> {
            try {
                synchronized (monitor) {
                    if (System.identityHashCode(monitor) != hash) {
                        workerFailures.incrementAndGet();
                    }
                    entered.incrementAndGet();
                }
            } catch (Throwable failure) {
                workerFailures.incrementAndGet();
            }
        }, "arc-monitor-contender");
        owner.start();
        try {
            require(owned.await(20, TimeUnit.SECONDS), "monitor owner did not start");
            contender.start();
            await("monitor contention", () -> contender.getState() == Thread.State.BLOCKED);
            // Queue delivery establishes collection activity while a monitor is
            // both owned and contended. A System.gc() call alone is not evidence.
            checkWeakCycle();
            require(System.identityHashCode(monitor) == hash, "identity hash changed across GC");
            require(entered.get() == 0, "contender entered a still-owned monitor");
        } finally {
            release.countDown();
            owner.join(20_000);
            contender.join(20_000);
        }
        require(!owner.isAlive() && !contender.isAlive(), "monitor workers did not finish");
        require(entered.get() == 1 && workerFailures.get() == 0,
                "monitor ownership or identity hash was damaged");
        Reference.reachabilityFence(monitor);
    }

    public static void main(String[] args) throws Exception {
        require(Runtime.getRuntime().maxMemory() == 64L * 1024 * 1024,
                "run this fixture with -Xms64m -Xmx64m");
        ReferenceQueue<Object> rootedQueue = new ReferenceQueue<>();
        WeakReference<Object> rootedWeak = new WeakReference<>(STRONG_ROOT, rootedQueue);
        SoftReference<Object> rootedSoft = new SoftReference<>(STRONG_ROOT, rootedQueue);
        PhantomReference<Object> rootedPhantom = new PhantomReference<>(STRONG_ROOT, rootedQueue);
        checkWeakCycle();
        checkPhantom();
        checkSoftPressure();
        checkResurrection();
        checkMonitorAndHash();
        require(rootedWeak.get() == STRONG_ROOT && rootedSoft.get() == STRONG_ROOT,
                "collector cleared a strongly rooted referent");
        require(rootedPhantom.get() == null && rootedQueue.poll() == null,
                "strongly rooted object entered its reference queue");
        Reference.reachabilityFence(rootedPhantom);
        System.out.println("{\"schema\":1,\"suite\":\"arc-reference-semantics\","
                + "\"passed\":6,\"finalizations\":1,\"vm\":\""
                + System.getProperty("java.vm.name") + "\"}");
    }
}
