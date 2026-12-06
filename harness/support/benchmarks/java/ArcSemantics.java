/* Copyright 2026 The AndroidARC Authors
 * SPDX-License-Identifier: Apache-2.0
 */

import java.lang.ref.PhantomReference;
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.SoftReference;
import java.lang.ref.WeakReference;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** Semantic regression cases, not a performance benchmark or GC conformance suite. */
public final class ArcSemantics {
    public static final class Node {
        public Node left;
        public Node right;
        public int value;
        Node(int value) { this.value = value; }
    }

    private static volatile Node published;
    private static volatile Object allocationSink;
    private static Node staticRoot;
    private static int passed;

    private static void require(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static void collectionOpportunity() {
        for (int i = 0; i < 128; ++i) allocationSink = new byte[4096];
        allocationSink = null;
        System.gc();
        // This is a collection opportunity, not an assertion that a GC happened.
    }

    private static void aliases() {
        Node owner = new Node(1);
        owner.left = new Node(29);
        owner.right = owner.left;
        owner.left = null;
        collectionOpportunity();
        require(owner.right.value == 29, "duplicate reference survived one null overwrite");
        Node local = owner.right;
        owner.right = null;
        collectionOpportunity();
        require(local.value == 29, "last heap edge transferred to a stack root");
        Reference.reachabilityFence(owner);
        passed++;
    }

    private static void cyclesAndStaticRoots() {
        Node a = new Node(3);
        Node b = new Node(5);
        a.left = b;
        b.left = a;
        b.right = new Node(7);
        a.right = a;
        staticRoot = a;
        a = null;
        b = null;
        collectionOpportunity();
        require(staticRoot.left.left == staticRoot, "rooted cycle identity");
        require(staticRoot.right == staticRoot, "self-reference identity");
        require(staticRoot.left.right.value == 7, "cycle descendant survival");
        staticRoot = null;
        passed++;
    }

    private static void overlappingAndPartialArraycopy() {
        Node a = new Node(11), b = new Node(13), c = new Node(17);
        Node[] slots = {a, b, c, null};
        System.arraycopy(slots, 0, slots, 1, 3);
        require(slots[0] == a && slots[1] == a && slots[2] == b && slots[3] == c,
                "overlapping arraycopy preserves source values");
        System.arraycopy(slots, 1, slots, 0, 3);
        require(slots[0] == a && slots[1] == b && slots[2] == c && slots[3] == c,
                "reverse overlapping arraycopy");
        Object[] mixed = {a, "wrong element type", b};
        Node[] target = {null, c, c};
        try {
            System.arraycopy(mixed, 0, target, 0, 3);
            throw new AssertionError("arraycopy should reject the incompatible element");
        } catch (ArrayStoreException expected) {
            require(target[0] == a && target[1] == c && target[2] == c,
                    "arraycopy retains its successfully copied prefix on failure");
        }
        collectionOpportunity();
        require(slots[3].value == 17 && target[0].value == 11, "array roots survive");
        passed++;
    }

    private static void atomicStores() {
        Node a = new Node(19), b = new Node(23), wrong = new Node(31);
        AtomicReference<Node> slot = new AtomicReference<>(a);
        require(!slot.compareAndSet(wrong, b) && slot.get() == a,
                "failed CAS has no reference mutation");
        require(slot.compareAndSet(a, b) && slot.get() == b, "successful CAS");
        require(slot.getAndSet(null) == b && slot.get() == null, "atomic null overwrite");
        slot.set(a);
        slot.set(b);
        slot.set(a);
        require(slot.compareAndSet(a, b), "CAS compares current identity after ABA");
        collectionOpportunity();
        require(slot.get().value == 23, "atomic reference root survival");
        passed++;
    }

    private static void reflectiveStores() throws Exception {
        Node owner = new Node(37), value = new Node(41);
        Node.class.getField("left").set(owner, value);
        Node.class.getField("right").set(owner, value);
        Node.class.getField("left").set(owner, null);
        value = null;
        collectionOpportunity();
        require(owner.left == null && owner.right.value == 41, "reflective reference stores");
        passed++;
    }

    private static void strongReferents() {
        Node root = new Node(43);
        ReferenceQueue<Node> queue = new ReferenceQueue<>();
        WeakReference<Node> weak = new WeakReference<>(root, queue);
        SoftReference<Node> soft = new SoftReference<>(root, queue);
        PhantomReference<Node> phantom = new PhantomReference<>(root, queue);
        collectionOpportunity();
        require(weak.get() == root && soft.get() == root,
                "strongly reachable weak/soft referents must survive");
        require(phantom.get() == null && queue.poll() == null,
                "live referent is not enqueued; phantom get remains null");
        Reference.reachabilityFence(root);
        Reference.reachabilityFence(phantom);
        passed++;
    }

    private static void volatilePublication() throws Exception {
        published = null;
        CountDownLatch ready = new CountDownLatch(1);
        AtomicReference<Throwable> failure = new AtomicReference<>();
        Thread reader = new Thread(() -> {
            try {
                ready.countDown();
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
                Node observed;
                while ((observed = published) == null) {
                    if (System.nanoTime() > deadline) throw new AssertionError("publication timeout");
                    Thread.yield();
                }
                require(observed.value == 47 && observed.left.value == 53,
                        "volatile publication exposes initialized fields");
                synchronized (observed) {
                    collectionOpportunity();
                    require(observed.left.value == 53, "monitor/stack roots remain live");
                }
            } catch (Throwable error) {
                failure.set(error);
            }
        }, "arc-semantics-reader");
        reader.setDaemon(true);
        reader.start();
        require(ready.await(10, TimeUnit.SECONDS), "reader startup");
        Node root = new Node(47);
        root.left = new Node(53);
        published = root;
        reader.join(15000);
        require(!reader.isAlive(), "reader completion");
        if (failure.get() != null) throw new AssertionError("reader failure", failure.get());
        published = null;
        passed++;
    }

    private static void exceptionalControlFlow() {
        Node root = new Node(59);
        try {
            collectionOpportunity();
            throw new IllegalArgumentException("expected");
        } catch (IllegalArgumentException expected) {
            require(root.value == 59, "root remains live across exception edge");
        } finally {
            collectionOpportunity();
            require(root.value == 59, "root remains live in finally");
        }
        passed++;
    }

    public static void main(String[] args) throws Exception {
        aliases();
        cyclesAndStaticRoots();
        overlappingAndPartialArraycopy();
        atomicStores();
        reflectiveStores();
        strongReferents();
        volatilePublication();
        exceptionalControlFlow();
        require(passed == 8, "all cases executed");
        System.out.println("{\"schema\":1,\"suite\":\"arc-java-semantics\",\"passed\":" + passed
                + ",\"vm\":\"" + System.getProperty("java.vm.name") + "\"}");
    }
}
