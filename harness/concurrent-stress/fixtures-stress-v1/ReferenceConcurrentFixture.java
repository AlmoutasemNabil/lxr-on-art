// Correctness-only FinalMark reference probe. Run in a fresh 64 MiB host process.
import java.lang.ref.PhantomReference;
import java.lang.ref.Reference;
import java.lang.ref.ReferenceQueue;
import java.lang.ref.SoftReference;
import java.lang.ref.WeakReference;

public final class ReferenceConcurrentFixture {
  private static native long completed(int kind);
  private static native void mutatorHeartbeat();
  private static native void fullCollect();

  private static final int RC = 1, INITIAL = 2, FINAL = 3, FULL = 4;
  private static final long LIMIT = 512L << 20;
  private static final long DEADLINE_NS = 60_000_000_000L;
  private static volatile long pressureBytes;
  private static volatile Object sink;
  private static volatile byte[][] ballast;
  private static volatile int finalized;
  private static volatile int childSeen;

  private static void check(boolean ok, String message) {
    if (!ok) throw new AssertionError(message);
  }

  private static final class Child {
    final int guard;
    Child(int value) { guard = value; }
  }
  private static final class Finalizable {
    final Child child;
    Finalizable(Child child) { this.child = child; }
    @Override protected void finalize() {
      childSeen = child.guard;  // Late retained closure must preserve the child.
      finalized++;
    }
  }
  private static final class Holders {
    final ReferenceQueue<Object> queue = new ReferenceQueue<>();
    final WeakReference<Object> weak;
    final SoftReference<Object> soft;
    final PhantomReference<Object> phantom;
    final PhantomReference<Finalizable> finalizerPhantom;
    Holders() {
      weak = new WeakReference<>(new Object(), queue);
      soft = new SoftReference<>(new Object(), queue);
      phantom = new PhantomReference<>(new Object(), queue);
      finalizerPhantom = new PhantomReference<>(new Finalizable(new Child(0x51a7)), queue);
    }
  }

  private static byte[] pressure(int bytes) {
    check(pressureBytes + bytes <= LIMIT, "pressure exceeded 512 MiB");
    byte[] chunk = new byte[bytes];
    chunk[0] = (byte) pressureBytes;
    pressureBytes += bytes;
    return chunk;
  }
  private static final class AllocationMutator implements Runnable {
    volatile boolean stop;
    volatile Throwable error;
    @Override public void run() {
      try {
        for (int i = 0; i < ballast.length && !stop; i++) {
          if ((i & 1023) == 0) ConcurrentTiming.jitter(100 + i);
          ballast[i] = pressure(1024);
          mutatorHeartbeat();
        }
        int pressureRound = 0;
        while (!stop) {
          if ((pressureRound++ & 63) == 0) ConcurrentTiming.jitter(100000 + pressureRound);
          sink = pressure(16 * 1024);
          mutatorHeartbeat();
        }
      } catch (Throwable failure) {
        error = failure;
      }
    }
  }

  // Return only primitive state; a referent must never escape into this frame.
  private static boolean weakPresent(Holders h) { return h.weak.get() != null; }
  private static boolean softPresent(Holders h) { return h.soft.get() != null; }
  private static long[] counts() {
    return new long[] {completed(RC), completed(INITIAL), completed(FINAL), completed(FULL)};
  }
  private static String countsJson(long[] c) {
    return "\"rc\":" + c[0] + ",\"initial\":" + c[1]
        + ",\"final\":" + c[2] + ",\"full\":" + c[3];
  }
  private static int drain(Holders h) {
    int seen = 0;
    Reference<?> ref;
    while ((ref = h.queue.poll()) != null) {
      if (ref == h.weak) seen |= 1;
      else if (ref == h.phantom) seen |= 2;
      else if (ref == h.finalizerPhantom) seen |= 4;
      else if (ref == h.soft) seen |= 8;
      else throw new AssertionError("unexpected reference enqueued");
    }
    return seen;
  }

  private static void test() throws Exception {
    long[] startup = counts();
    check(startup[0] == 0 && startup[1] == 0 && startup[2] == 0 && startup[3] == 0,
        "collection occurred before reference setup");
    Holders h = new Holders(); // Only holders escape; target locals do not.
    startup = counts();
    check(startup[0] == 0 && startup[1] == 0 && startup[2] == 0 && startup[3] == 0,
        "collection occurred during reference setup");
    System.out.println("{\"event\":\"references_startup\"," + countsJson(startup) + "}");
    ballast = new byte[24 * 1024][];
    AllocationMutator mutator = new AllocationMutator();
    Thread thread = new Thread(mutator, "lxr-reference-allocation-mutator");
    thread.setDaemon(true);
    long deadline = System.nanoTime() + DEADLINE_NS;
    try {
      ConcurrentTiming.jitter(2);
      thread.start();
      while (completed(FINAL) == 0) {
        if (mutator.error != null) throw new AssertionError("allocation mutator failed", mutator.error);
        ConcurrentTiming.jitter(3);
        check(completed(FULL) == 0, "Full fallback before first FinalMark");
        check(System.nanoTime() < deadline, "no natural InitialMark/FinalMark cycle");
        mutatorHeartbeat();
        Thread.yield();
      }
    } finally {
      mutator.stop = true;
      if (thread.isAlive()) thread.join(10_000);
      check(!thread.isAlive(), "allocation mutator did not stop");
    }
    if (mutator.error != null) throw new AssertionError("allocation mutator failed", mutator.error);
    long[] firstFinal = counts();
    check(firstFinal[1] == 1 && firstFinal[2] == 1 && firstFinal[3] == 0,
        "first natural cycle counts differ from one Initial/Final pair");

    int queued = 0;
    deadline = System.nanoTime() + DEADLINE_NS;
    while ((queued & 3) != 3) {
      queued |= drain(h);
      check((queued & 12) == 0, "soft or finalizable phantom queued at first FinalMark");
      check(System.nanoTime() < deadline, "ordinary weak/phantom not enqueued after FinalMark");
      Thread.yield();
    }
    queued |= drain(h);
    check((queued & 12) == 0, "soft or finalizable phantom queued at first FinalMark");
    check(!weakPresent(h) && softPresent(h), "weak/soft referents disagree with nonemergency policy");
    check((queued & 4) == 0, "finalizable phantom queued before finalization control");
    System.out.println("{\"event\":\"references_first_final\"," + countsJson(firstFinal)
        + ",\"queue_bits\":" + queued + ",\"soft_present\":true}");

    deadline = System.nanoTime() + DEADLINE_NS;
    while (finalized == 0) {
      System.runFinalization(); // Runs finalizers; does not request collection.
      check(System.nanoTime() < deadline, "finalizer did not run after FinalMark");
      Thread.yield();
    }
    check(finalized == 1 && childSeen == 0x51a7,
        "finalizer ran wrong number of times or child did not survive late closure");
    check(completed(FINAL) == 1 && completed(FULL) == 0,
        "another tracing collection occurred before explicit Full control");
    check((drain(h) & 4) == 0, "finalizable phantom queued before Full control");

    System.out.println("{\"event\":\"references_final_only_endpoint\"," + countsJson(counts())
        + ",\"weak_present\":" + weakPresent(h) + ",\"soft_present\":" + softPresent(h)
        + ",\"ordinary_phantom_enqueued\":" + ((queued & 2) != 0)
        + ",\"finalized\":" + finalized + ",\"child_seen\":" + childSeen + "}");
    ConcurrentTiming.jitter(4);

    int afterFullQueue = 0;
    for (int i = 0; i < 2 && (afterFullQueue & 4) == 0; i++) {
      fullCollect(); // Explicit positive control only after first Final and finalizer.
      afterFullQueue |= drain(h);
    }
    deadline = System.nanoTime() + DEADLINE_NS;
    while ((afterFullQueue & 4) == 0 && System.nanoTime() < deadline) {
      afterFullQueue |= drain(h);
      Thread.yield();
    }
    check((afterFullQueue & 4) != 0 && completed(FULL) > 0,
        "finalizable phantom did not enqueue after subsequent Full control");
    check(finalized == 1, "finalizer ran more than once");
    long[] fullEndpoint = counts();
    System.out.println("{\"event\":\"references_full_control\"," + countsJson(fullEndpoint)
        + ",\"queue_bits\":" + afterFullQueue
        + ",\"finalized\":" + finalized + ",\"child_seen\":" + childSeen + "}");
    Reference.reachabilityFence(h);
    Reference.reachabilityFence(ballast);
  }

  public static void main(String[] args) throws Exception {
    check(args.length == 3 && args[1].equals("references"), "usage: JNI_LIBRARY references");
    ConcurrentTiming.start(args[2]);
    ConcurrentTiming.jitter(1);
    System.load(args[0]);
    test();
    ConcurrentTiming.end();
    System.out.println("{\"event\":\"fixture_result\",\"case\":\"references\",\"status\":\"passed\"}");
  }
}
