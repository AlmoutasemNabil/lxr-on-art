// Copyright 2026 The AndroidARC Authors
// SPDX-License-Identifier: Apache-2.0
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** Bounded ART thread/barrier correctness regression. No timing benchmark. */
public final class HeadlessConcurrentSmoke {
    private static final int WAVES = 3;
    private static final int WORKERS = 3;
    private static final int ROUNDS = 2;
    private static final int MAX_WRITES = 4096;
    private static final long WAIT_NS = 15_000_000_000L;
    private static volatile Graph root;
    private static boolean headless;
    private static long requests;

    private static void require(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    private static long[] snapshot() {
        long[] value = HeadlessReferenceSmoke.nativeSnapshot(headless);
        require(value != null && value.length == 7 && value[0] == 2
                && value[1] == (headless ? 1 : 0) && value[2] == 1 && value[3] == 1
                && value[4] >= 0, "actual ownership/interpreter/thread snapshot mismatch");
        require(headless ? value[5] > 0 && value[6] >= 0 : value[5] == -1 && value[6] == -1,
                "unexpected native metric availability");
        return value;
    }
    private static void collect() {
        long before = snapshot()[4];
        long completed = HeadlessReferenceSmoke.nativeCollect(headless, false);
        requests++;
        require(completed > before && snapshot()[4] >= completed,
                "actual completed collection counter did not advance");
    }
    private static void await(CountDownLatch latch, String stage) throws InterruptedException {
        require(latch.await(15, TimeUnit.SECONDS), stage + " timed out");
    }

    private static final class Node {
        final int wave;
        final int identity;
        final long canary;
        final Node self;
        final byte[] payload = new byte[32];
        Node(int wave, int identity) {
            this.wave = wave;
            this.identity = identity;
            this.canary = 0x6f23ab19c57d0081L ^ ((long) wave << 32) ^ identity;
            this.self = this;
            payload[0] = (byte) identity;
            payload[payload.length - 1] = (byte) (identity ^ 0x5a);
        }
    }
    private static final class Graph {
        final int wave;
        final Node anchor;
        Node plain;
        volatile Node published;
        final AtomicReference<Node> sharedCas;
        final Node[] copied = new Node[4];
        final Node[] perWorker = new Node[WORKERS];
        final ArrayList<AtomicReference<Node>> ownedCas = new ArrayList<>();
        Graph(int wave) {
            this.wave = wave;
            anchor = new Node(wave, 0);
            plain = anchor;
            published = anchor;
            sharedCas = new AtomicReference<>(anchor);
            for (int i = 0; i < copied.length; i++) copied[i] = anchor;
            for (int i = 0; i < WORKERS; i++) {
                perWorker[i] = anchor;
                ownedCas.add(new AtomicReference<>(anchor));
            }
        }
    }
    private static final class Round {
        final CountDownLatch start = new CountDownLatch(1);
        final CountDownLatch ready = new CountDownLatch(WORKERS);
        final CountDownLatch done = new CountDownLatch(WORKERS);
        volatile boolean stop;
    }
    private static final class Counts {
        long writes;
        long ownedCasSuccess;
        long sharedCasSuccess;
        long sharedCasFailure;
        long expectedCasFailure;
        long copies;
        void add(Counts other) {
            writes += other.writes;
            ownedCasSuccess += other.ownedCasSuccess;
            sharedCasSuccess += other.sharedCasSuccess;
            sharedCasFailure += other.sharedCasFailure;
            expectedCasFailure += other.expectedCasFailure;
            copies += other.copies;
        }
    }
    private static final class Writer implements Runnable {
        final Graph graph;
        final int index;
        final Round[] rounds;
        final AtomicReference<Throwable> failure;
        final Counts counts = new Counts();
        Writer(Graph graph, int index, Round[] rounds, AtomicReference<Throwable> failure) {
            this.graph = graph;
            this.index = index;
            this.rounds = rounds;
            this.failure = failure;
        }
        private void write(int round, int iteration, Node impossible) {
            Node value = new Node(graph.wave, 1 + index * 100000 + round * 10000 + iteration);
            graph.plain = value;
            graph.published = value;
            Node observed = graph.sharedCas.get();
            if (graph.sharedCas.compareAndSet(observed, value)) counts.sharedCasSuccess++;
            else counts.sharedCasFailure++;
            require(!graph.sharedCas.compareAndSet(impossible, value),
                    "CAS with an unpublished identity unexpectedly succeeded");
            counts.expectedCasFailure++;
            AtomicReference<Node> owned = graph.ownedCas.get(index);
            require(owned.compareAndSet(owned.get(), value), "single-writer CAS failed");
            counts.ownedCasSuccess++;
            graph.perWorker[index] = value;
            Node[] source = {value, value, value, value};
            System.arraycopy(source, 0, graph.copied, 0, source.length);
            counts.copies++;
            counts.writes++;
        }
        @Override public void run() {
            try {
                long before = snapshot()[4]; // JNI checks this real ART worker's mutator binding.
                Node impossible = new Node(graph.wave, -100 - index);
                for (int number = 0; number < rounds.length; number++) {
                    Round round = rounds[number];
                    await(round.start, "worker start");
                    boolean announced = false;
                    try {
                        if (failure.get() != null || round.stop) return;
                        long deadline = System.nanoTime() + WAIT_NS;
                        write(number, 0, impossible);
                        round.ready.countDown();
                        announced = true;
                        int iteration = 1;
                        // Stay active until the coordinator's actual collection
                        // returns; both iteration and wall-clock bounds apply.
                        while (!round.stop) {
                            require(iteration < MAX_WRITES && System.nanoTime() < deadline,
                                    "worker exceeded bounded collection/write round");
                            if (failure.get() != null) return;
                            write(number, iteration++, impossible);
                            if ((iteration & 3) == 0) Thread.yield();
                        }
                    } finally {
                        if (!announced) round.ready.countDown();
                        round.done.countDown();
                    }
                }
                require(snapshot()[4] > before, "worker did not span an actual collection");
            } catch (Throwable error) {
                failure.compareAndSet(null, error);
                for (Round round : rounds) {
                    round.stop = true;
                    round.ready.countDown();
                    round.start.countDown();
                }
            }
        }
    }
    private static void checkNode(Node node, int wave) {
        require(node != null && node.wave == wave && node.identity >= 0 && node.self == node
                && node.canary == (0x6f23ab19c57d0081L ^ ((long) wave << 32) ^ node.identity)
                && node.payload.length == 32 && node.payload[0] == (byte) node.identity
                && node.payload[31] == (byte) (node.identity ^ 0x5a), "rooted node damaged");
    }
    private static void checkGraph(Graph graph) {
        require(root == graph && graph.anchor.identity == 0, "root/anchor identity changed");
        checkNode(graph.anchor, graph.wave);
        checkNode(graph.plain, graph.wave);
        checkNode(graph.published, graph.wave);
        checkNode(graph.sharedCas.get(), graph.wave);
        for (Node node : graph.copied) checkNode(node, graph.wave);
        for (int index = 0; index < WORKERS; index++) {
            checkNode(graph.perWorker[index], graph.wave);
            require(graph.perWorker[index] == graph.ownedCas.get(index).get(),
                    "quiescent single-writer CAS/array identities disagree");
        }
        // Shared racy fields may each hold a different valid node. No final
        // winner, total store order, or uniform arraycopy snapshot is assumed.
    }
    private static void rethrow(AtomicReference<Throwable> failure) {
        Throwable error = failure.get();
        if (error != null) throw new AssertionError("worker failure", error);
    }
    private static Counts runWorkers(Graph graph) throws InterruptedException {
        Round[] rounds = new Round[ROUNDS];
        for (int i = 0; i < rounds.length; i++) rounds[i] = new Round();
        AtomicReference<Throwable> failure = new AtomicReference<>();
        Writer[] writers = new Writer[WORKERS];
        Thread[] threads = new Thread[WORKERS];
        try {
            for (int i = 0; i < WORKERS; i++) {
                writers[i] = new Writer(graph, i, rounds, failure);
                threads[i] = new Thread(writers[i], "headless-wave-" + graph.wave + "-" + i);
                threads[i].setDaemon(true); // An outer process timeout still bounds native hangs.
                threads[i].start();
            }
            for (Round round : rounds) {
                round.start.countDown();
                await(round.ready, "workers becoming active");
                rethrow(failure);
                collect();
                round.stop = true;
                await(round.done, "workers reaching quiescence");
                rethrow(failure);
                checkGraph(graph);
            }
        } finally {
            for (Round round : rounds) { round.stop = true; round.start.countDown(); }
            long deadline = System.nanoTime() + WAIT_NS;
            for (Thread thread : threads) {
                if (thread == null) continue;
                long remaining = deadline - System.nanoTime();
                if (remaining > 0) thread.join(Math.max(1, TimeUnit.NANOSECONDS.toMillis(remaining)));
                if (thread.isAlive()) {
                    thread.interrupt();
                    failure.compareAndSet(null, new AssertionError("worker join timed out"));
                }
            }
        }
        rethrow(failure);
        Counts counts = new Counts();
        for (Writer writer : writers) counts.add(writer.counts);
        require(counts.writes >= WORKERS * ROUNDS && counts.ownedCasSuccess == counts.writes
                && counts.expectedCasFailure == counts.writes && counts.copies == counts.writes
                && counts.sharedCasSuccess + counts.sharedCasFailure == counts.writes,
                "missing reference mutation coverage");
        return counts; // Contains primitives only: no Thread, Writer, Graph or Node escapes.
    }
    private static final class Retirement {
        final ReferenceQueue<Object> queue = new ReferenceQueue<>();
        final ArrayList<WeakReference<Object>> markers = new ArrayList<>();
        final Counts counts;
        Retirement(Graph graph, Counts counts) {
            this.counts = counts;
            Set<Object> identities = Collections.newSetFromMap(new IdentityHashMap<>());
            identities.add(graph);
            identities.add(graph.anchor);
            identities.add(graph.plain);
            identities.add(graph.published);
            identities.add(graph.sharedCas.get());
            Collections.addAll(identities, graph.copied);
            Collections.addAll(identities, graph.perWorker);
            for (Object object : identities) markers.add(new WeakReference<>(object, queue));
        }
    }
    private static Retirement runWave(int wave) throws InterruptedException {
        Graph graph = new Graph(wave);
        root = graph;
        Counts counts = runWorkers(graph);
        // runWorkers' Thread/Runnable frames have ended and every thread joined.
        collect();
        checkGraph(graph);
        return new Retirement(graph, counts);
    }
    private static int retire(Retirement retirement) throws InterruptedException {
        Set<Reference<?>> remaining = Collections.newSetFromMap(new IdentityHashMap<>());
        remaining.addAll(retirement.markers);
        long deadline = System.nanoTime() + WAIT_NS;
        for (int attempt = 0; !remaining.isEmpty(); attempt++) {
            require(attempt < 32 && System.nanoTime() < deadline, "graph reclamation timed out");
            collect();
            Reference<?> reference;
            while ((reference = retirement.queue.poll()) != null) {
                require(remaining.remove(reference), "unexpected/duplicate retired marker");
            }
            if (!remaining.isEmpty()) Thread.sleep(10);
        }
        for (WeakReference<Object> marker : retirement.markers) {
            require(marker.get() == null, "queued graph marker retained its referent");
        }
        Reference.reachabilityFence(retirement);
        return retirement.markers.size();
    }
    public static void main(String[] args) throws Exception {
        require(args.length == 1 && (args[0].equals("stock") || args[0].equals("headless")),
                "HeadlessConcurrentSmoke stock|headless");
        headless = args[0].equals("headless");
        System.loadLibrary(System.getProperty("art.headless.smoke.library", "art_headless_smoke"));
        long[] initial = snapshot();
        collect();
        Counts total = new Counts();
        int retired = 0;
        for (int wave = 1; wave <= WAVES; wave++) {
            Retirement retirement = runWave(wave);
            // The frame containing all strong graph/marker-construction locals
            // has ended before removing the final explicit graph root.
            root = null;
            retired += retire(retirement);
            total.add(retirement.counts);
        }
        long[] end = snapshot();
        require(end[4] > initial[4] && total.sharedCasSuccess > 0, "incomplete concurrency trial");
        System.out.println("{\"schema\":1,\"suite\":\"headless-concurrent-smoke\",\"status\":\"passed\""
                + ",\"collector\":\"" + args[0] + "\",\"waves\":" + WAVES
                + ",\"threads_joined\":" + (WAVES * WORKERS) + ",\"mutation_rounds\":" + (WAVES * ROUNDS)
                + ",\"collections_before\":" + initial[4] + ",\"collections_after\":" + end[4]
                + ",\"native_gc_requests\":" + requests + ",\"scalar_writes\":" + total.writes
                + ",\"volatile_writes\":" + total.writes + ",\"owned_cas_success\":" + total.ownedCasSuccess
                + ",\"shared_cas_success\":" + total.sharedCasSuccess
                + ",\"shared_cas_failure\":" + total.sharedCasFailure
                + ",\"expected_cas_failure\":" + total.expectedCasFailure
                + ",\"arraycopies\":" + total.copies + ",\"retired_markers\":" + retired
                + ",\"scope\":\"correctness_only_no_timing_measurement\"}");
    }
}
