/** Standalone functional workload smoke test; not collector performance evidence. */
public final class AllocationSignal {
    private static final long MAX_STEPS = 1000000000L;
    private static final long MAX_PAYLOAD_TOTAL = 256L * 1024L * 1024L;

    private static final class Node {
        final byte[] payload;
        final long token;
        final long checksum;
        final int key;
        Node next;

        Node(int size, long token, int key) {
            this.token = token;
            this.key = key;
            payload = new byte[size];
            for (int i = 0; i < size; i++) payload[i] = value(token, i);
            checksum = checksum(payload, token);
        }

        long check() {
            long actual = checksum(payload, token);
            if (actual != checksum) throw new IllegalStateException("Payload corruption");
            return actual;
        }
    }

    private static byte value(long token, int offset) {
        return (byte) ((token >>> ((offset & 7) * 8)) ^ (offset * 31));
    }

    private static long checksum(byte[] payload, long token) {
        long result = token;
        for (int i = 0; i < payload.length; i++) result = result * 31 + payload[i];
        return result;
    }

    private static final class State {
        final String workload;
        final int capacity;
        final int payloadBytes;
        final Node[] slots;
        Node head;
        Node tail;
        long rng;
        long consumed;
        long step;
        long allocations;
        long hits;
        long evictions;

        State(String workload, int capacity, int payloadBytes, long seed) {
            this.workload = workload;
            this.capacity = capacity;
            this.payloadBytes = payloadBytes;
            rng = seed;
            slots = workload.equals("list") ? null : new Node[capacity];
            for (int i = 0; i < capacity; i++) {
                Node node = make(i);
                if (slots != null) slots[i] = node;
                else {
                    if (tail == null) head = node;
                    else tail.next = node;
                    tail = node;
                }
            }
        }

        long random() {
            // Full-period LCG, including seed zero; Java overflow is intentional.
            rng = rng * 6364136223846793005L + 1442695040888963407L;
            return rng;
        }

        Node make(int key) {
            allocations++;
            return new Node(payloadBytes, random(), key);
        }

        void run(long operations) {
            for (long i = 0; i < operations; i++, step++) {
                if (workload.equals("churn")) {
                    int slot = (int) (step % capacity);
                    consumed = consumed * 31 + slots[slot].check();
                    slots[slot] = make(slot);
                } else if (workload.equals("list")) {
                    Node old = head;
                    consumed = consumed * 31 + old.check();
                    Node replacement = make(old.key);
                    head = old.next;
                    if (head == null) head = replacement;
                    else tail.next = replacement;
                    tail = replacement;
                    old.next = null;
                } else {
                    int slot = (int) ((random() >>> 1) % capacity);
                    Node old = slots[slot];
                    // Alternate guaranteed hit reads and guaranteed eviction misses.
                    int key = (step & 1) == 0 ? old.key
                            : (old.key < capacity ? old.key + capacity : old.key - capacity);
                    if (old.key == key) {
                        consumed = consumed * 31 + old.check();
                        hits++;
                    } else {
                        consumed = consumed * 31 + old.check();
                        slots[slot] = make(key);
                        evictions++;
                    }
                }
            }
        }

        int verify() {
            int count = 0;
            if (slots != null) {
                for (int i = 0; i < slots.length; i++) {
                    Node node = slots[i];
                    if (node == null || node.key % capacity != i || node.next != null)
                        throw new IllegalStateException("Invalid retained slot");
                    consumed = consumed * 31 + node.check();
                    count++;
                }
            } else {
                Node last = null;
                for (Node node = head; node != null; node = node.next) {
                    if (++count > capacity) throw new IllegalStateException("List cycle/overflow");
                    consumed = consumed * 31 + node.check();
                    last = node;
                }
                if (last != tail) throw new IllegalStateException("Invalid list tail");
            }
            if (count != capacity) throw new IllegalStateException("Live count mismatch");
            return count;
        }
    }

    private static long number(String value, String name, long min, long max) {
        long result = Long.parseLong(value);
        if (result < min || result > max)
            throw new IllegalArgumentException(name + " must be in [" + min + "," + max + "]");
        return result;
    }

    private static void emit(String event, State state, long seed, long iterations,
                             long warmup, int before, int after, long elapsed,
                             long allocations, long hits, long evictions) {
        System.out.println("{\"event\":\"" + event + "\",\"scope\":\"workload_smoke\""
                + ",\"workload\":\"" + state.workload + "\",\"live_nodes\":" + state.capacity
                + ",\"payload_bytes\":" + state.payloadBytes + ",\"seed\":" + seed
                + ",\"operations\":" + iterations + ",\"warmup_operations\":" + warmup
                + ",\"before_live_count\":" + before + ",\"after_live_count\":" + after
                + ",\"elapsed_nanos\":" + elapsed + ",\"allocations\":" + allocations
                + ",\"cache_hits\":" + hits + ",\"evictions\":" + evictions
                + ",\"consumed_checksum\":" + state.consumed + "}");
    }

    public static void main(String[] args) {
        if (args.length < 5 || args.length > 6)
            throw new IllegalArgumentException(
                    "Usage: AllocationSignal churn|list|cache liveNodes payloadBytes iterations seed [warmupIterations]");
        String workload = args[0];
        if (!workload.equals("churn") && !workload.equals("list") && !workload.equals("cache"))
            throw new IllegalArgumentException("Unknown workload: " + workload);
        int live = (int) number(args[1], "liveNodes", 1, 1000000);
        int bytes = (int) number(args[2], "payloadBytes", 1, 1048576);
        if ((long) live * bytes > MAX_PAYLOAD_TOTAL)
            throw new IllegalArgumentException("Retained payload exceeds 256 MiB");
        long iterations = number(args[3], "iterations", 1, MAX_STEPS);
        long seed = Long.parseLong(args[4]);
        long warmup = args.length == 6 ? number(args[5], "warmupIterations", 0, MAX_STEPS)
                : Math.min(iterations, 10000L);
        State state = new State(workload, live, bytes, seed);
        state.run(warmup);
        int before = state.verify();
        long initialAllocations = state.allocations;
        long initialHits = state.hits;
        long initialEvictions = state.evictions;
        emit("begin", state, seed, iterations, warmup, before, before, 0, 0, 0, 0);
        long start = System.nanoTime();
        state.run(iterations);
        long elapsed = System.nanoTime() - start;
        int after = state.verify();
        emit("end", state, seed, iterations, warmup, before, after, elapsed,
                state.allocations - initialAllocations, state.hits - initialHits,
                state.evictions - initialEvictions);
    }
}
