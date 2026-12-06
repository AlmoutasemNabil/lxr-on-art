/* Copyright 2026 The AndroidARC Authors
 * SPDX-License-Identifier: Apache-2.0
 */

import java.util.Arrays;
import java.util.Locale;

/** Same bytecode/workloads for baseline and experimental ART. No runtime substitution. */
public final class ArcBench {
    private static final int ROOT_COUNT = 128;
    private static final Node[] roots = new Node[ROOT_COUNT];
    private static volatile Node escape;
    private static volatile long sink;
    private static Node[] source;
    private static Node[] destination;
    private static VolatileSlots[] volatileSlots;

    private static final class Node {
        Node left;
        Node right;
        final long value;
        final byte[] payload;
        Node(long value) {
            this.value = value;
            this.payload = new byte[32];
            this.payload[0] = (byte) value;
        }
    }

    // Separate from Node so other workloads retain ordinary reference fields.
    private static final class VolatileSlots {
        volatile Node left;
        volatile Node right;
    }

    private static void setup() {
        Arrays.fill(roots, null);
        source = new Node[ROOT_COUNT];
        destination = new Node[ROOT_COUNT];
        volatileSlots = new VolatileSlots[ROOT_COUNT];
        for (int i = 0; i < ROOT_COUNT; ++i) {
            source[i] = new Node(i);
            volatileSlots[i] = new VolatileSlots();
        }
        System.arraycopy(source, 0, destination, 0, ROOT_COUNT);
        escape = null;
        sink = 0;
    }

    private static long batch(String workload, int count, long sequence) {
        long result = 0;
        switch (workload) {
            case "acyclic":
                for (int i = 0; i < count; ++i) {
                    Node parent = new Node(sequence + i);
                    parent.left = new Node(i);
                    parent.right = new Node(~i);
                    // Two references to the same child: multiplicity must be preserved.
                    parent.right.left = parent.left;
                    roots[i & (ROOT_COUNT - 1)] = parent;
                    result += parent.value + parent.left.value;
                }
                break;
            case "cycles":
                for (int i = 0; i < count; ++i) {
                    Node a = new Node(sequence + i);
                    Node b = new Node(i);
                    Node c = new Node(~i);
                    a.left = b;
                    b.left = a;
                    b.right = c; // Garbage retained downstream of a cycle matters too.
                    roots[i & (ROOT_COUNT - 1)] = a;
                    result += a.value + c.value;
                }
                break;
            case "overwrite":
                for (int i = 0; i < count; ++i) {
                    int slot = (int) ((sequence + i) & (ROOT_COUNT - 1));
                    Node owner = source[slot];
                    owner.left = source[(slot + 1) & (ROOT_COUNT - 1)];
                    owner.right = owner.left;
                    // Plain stores, including this self-assignment, may be optimized away.
                    owner.left = owner.left;
                    result += owner.right.value;
                    owner.left = null;
                    owner.right = null;
                }
                break;
            case "volatile-overwrite":
                for (int i = 0; i < count; ++i) {
                    int slot = (int) ((sequence + i) & (ROOT_COUNT - 1));
                    VolatileSlots owner = volatileSlots[slot];
                    owner.left = source[(slot + 1) & (ROOT_COUNT - 1)];
                    owner.right = owner.left;
                    // This performs a volatile read and write, even with the same value.
                    owner.left = owner.left;
                    result += owner.right.value;
                    owner.left = null;
                    owner.right = null;
                }
                break;
            case "arraycopy":
                for (int i = 0; i < count; ++i) {
                    System.arraycopy(source, 0, destination, 0, ROOT_COUNT);
                    System.arraycopy(destination, 0, destination, 1, ROOT_COUNT - 1);
                    result += destination[i & (ROOT_COUNT - 1)].value;
                }
                break;
            case "chain-drop":
                Node head = null;
                for (int i = 0; i < count; ++i) {
                    Node next = new Node(sequence + i);
                    next.left = head;
                    head = next;
                }
                escape = head;
                result = escape.value;
                head = null;
                escape = null;
                break;
            case "primitive-control":
                long x = sequence | 1L;
                for (int i = 0; i < count; ++i) {
                    x ^= x << 13;
                    x ^= x >>> 7;
                    x ^= x << 17;
                    result += x;
                }
                break;
            default:
                throw new IllegalArgumentException("Unknown workload: " + workload);
        }
        return result;
    }

    private static String jsonString(String input) {
        StringBuilder out = new StringBuilder("\"");
        for (int i = 0; i < input.length(); ++i) {
            char c = input.charAt(i);
            if (c == '\\' || c == '"') out.append('\\').append(c);
            else if (c < 32) out.append(String.format(Locale.ROOT, "\\u%04x", (int) c));
            else out.append(c);
        }
        return out.append('"').toString();
    }

    private static long percentile(long[] sorted, double fraction) {
        return sorted[Math.max(0, (int) Math.ceil(fraction * sorted.length) - 1)];
    }

    public static void main(String[] args) {
        if (args.length < 1 || args.length > 4) {
            throw new IllegalArgumentException(
                "Usage: ArcBench WORKLOAD [warmup-batches=100] [measured-batches=1000] [batch-size=1024]");
        }
        String workload = args[0];
        int warmup = args.length > 1 ? Integer.parseInt(args[1]) : 100;
        int samples = args.length > 2 ? Integer.parseInt(args[2]) : 1000;
        int size = args.length > 3 ? Integer.parseInt(args[3]) : 1024;
        if (warmup < 0 || warmup > 100000 || samples < 1 || samples > 100000 || size < 1) {
            throw new IllegalArgumentException("Invalid benchmark sizes");
        }
        setup();
        for (int i = 0; i < warmup; ++i) sink ^= batch(workload, size, (long) i * size);
        long[] durations = new long[samples];
        long elapsed = 0;
        for (int i = 0; i < samples; ++i) {
            long start = System.nanoTime();
            long value = batch(workload, size, (long) (warmup + i) * size);
            // Includes the escape sink so compiler liveness is constrained consistently.
            sink ^= value;
            long duration = System.nanoTime() - start;
            durations[i] = duration;
            elapsed += duration;
        }
        long[] ordered = durations.clone();
        Arrays.sort(ordered);
        Runtime runtime = Runtime.getRuntime();
        System.out.printf(Locale.ROOT,
            "{\"schema\":1,\"workload\":%s,\"vm\":%s,\"vm_version\":%s," +
            "\"runtime\":%s,\"arch\":%s,\"warmup_batches\":%d,\"samples\":%d," +
            "\"batch_size\":%d,\"total_batch_ns\":%d,\"p50_batch_ns\":%d," +
            "\"p95_batch_ns\":%d,\"p99_batch_ns\":%d,\"max_batch_ns\":%d," +
            "\"max_heap_bytes\":%d,\"checksum\":%d,\"batch_ns\":%s}%n",
            jsonString(workload), jsonString(System.getProperty("java.vm.name", "unknown")),
            jsonString(System.getProperty("java.vm.version", "unknown")),
            jsonString(System.getProperty("java.runtime.name", "unknown")),
            jsonString(System.getProperty("os.arch", "unknown")), warmup, samples, size, elapsed,
            percentile(ordered, .50), percentile(ordered, .95),
            percentile(ordered, .99), ordered[samples - 1], runtime.maxMemory(), sink,
            Arrays.toString(durations));
    }
}
