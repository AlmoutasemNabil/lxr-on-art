// Correctness only. Collection selection comes exclusively from allocation pressure.
public final class RcConcurrentFixture {
  private static native long completed(int kind);
  private static native long[] prepareAudited(Object[] roots, boolean cycle);
  private static native boolean allocated(long token);
  private static native void noteDropped();
  private static native int auditState(int index);
  private static native void mutatorHeartbeat();

  private static final int RC = 1, INITIAL = 2, FINAL = 3, FULL = 4;
  private static final long LIMIT = 512L << 20;
  private static final long DEADLINE_NS = 60_000_000_000L;
  private static volatile long pressureBytes;
  private static volatile Object sink;
  private static volatile byte[][] ballast;

  private static void check(boolean ok, String message) {
    if (!ok) throw new AssertionError(message);
  }

  private static String counts() {
    return "[" + completed(RC) + "," + completed(INITIAL) + ","
        + completed(FINAL) + "," + completed(FULL) + "]";
  }

  private static void noTrace() {
    check(completed(INITIAL) == 0 && completed(FINAL) == 0 && completed(FULL) == 0,
        "unexpected tracing before RC-only proof");
  }

  private static byte[] pressure(int size) {
    check(pressureBytes + size <= LIMIT, "pressure exceeded 512 MiB");
    byte[] result = new byte[size];
    result[0] = (byte) pressureBytes;
    pressureBytes += size;
    return result;
  }

  private static void nextRc() {
    long before = completed(RC);
    long deadline = System.nanoTime() + DEADLINE_NS;
    while (completed(RC) == before) {
      noTrace();
      check(System.nanoTime() < deadline, "no allocation-triggered RC pause");
      sink = pressure(16 * 1024);
    }
    sink = null;
    noTrace();
  }

  private static final class AllocationMutator implements Runnable {
    volatile boolean stop;
    volatile Throwable error;
    public void run() {
      try {
        // Enough retained pages to cross the actual 20% mature-heap policy.
        // Many ordinary objects also give the concurrent marker real graph work.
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

  private static void cycle() throws Exception {
    check(completed(RC) == 0, "collection occurred before fixture setup");
    noTrace();
    Object[] roots = new Object[1];
    long[] tokens = prepareAudited(roots, true);
    check(tokens != null && tokens.length == 2, "cycle setup failed");
    System.out.println("{\"event\":\"cycle_start\",\"counts\":" + counts() + "}");

    // A nursery-only unreachable cycle may be discarded without ever entering RC.
    // Promote it while rooted first; only then test unreachable mature cyclic garbage.
    nextRc();
    check(auditState(0) == 1 && auditState(1) == 1, "rooted promotion lost cycle");
    System.out.println("{\"event\":\"cycle_promoted\",\"counts\":" + counts() + "}");
    roots[0] = null;
    noteDropped();
    nextRc();
    nextRc();
    check(auditState(0) == 1 && auditState(1) == 1
        && allocated(tokens[0]) && allocated(tokens[1]),
        "unreachable mature cycle did not survive RC-only pauses");
    System.out.println("{\"event\":\"cycle_survived_rc\",\"counts\":" + counts() + "}");

    ballast = new byte[24 * 1024][];
    AllocationMutator mutator = new AllocationMutator();
    Thread thread = new Thread(mutator, "lxr-cm-allocation-mutator");
    thread.setDaemon(true);
    long deadline = System.nanoTime() + DEADLINE_NS;
    try {
      ConcurrentTiming.jitter(2);
      thread.start();
      while (completed(FINAL) == 0) {
        if (mutator.error != null) throw new AssertionError("allocation mutator failed", mutator.error);
        ConcurrentTiming.jitter(3);
        check(completed(FULL) == 0, "Full fallback in concurrent proof");
        check(System.nanoTime() < deadline, "allocation did not complete concurrent tracing");
        mutatorHeartbeat();
        Thread.yield();
      }
      mutator.stop = true;
      thread.join(10_000);
      check(!thread.isAlive(), "allocation mutator did not stop");
      if (mutator.error != null) throw new AssertionError("allocation mutator failed", mutator.error);
      check(completed(INITIAL) > 0 && completed(FULL) == 0,
          "no InitialMark or unexpected Full fallback");
      int first = auditState(0), second = auditState(1);
      boolean firstAllocated = allocated(tokens[0]);
      boolean secondAllocated = allocated(tokens[1]);
      System.out.println("{\"event\":\"cycle_final_diagnostic\",\"counts\":" + counts()
          + ",\"first_state\":" + first + ",\"second_state\":" + second
          + ",\"first_allocated\":" + firstAllocated
          + ",\"second_allocated\":" + secondAllocated + "}");
      // Sticky first-identity retirement is authoritative even if the address was reused.
      check((first & 3) == 3 && (second & 3) == 3, "cycle identities survived FinalMark");
      System.out.println("{\"event\":\"cycle_final_endpoint\",\"counts\":" + counts()
          + ",\"first_state\":" + first + ",\"second_state\":" + second
          + ",\"pressure_bytes\":" + pressureBytes + "}");
    } finally {
      mutator.stop = true;
      if (thread.isAlive()) thread.join(10_000);
      check(!thread.isAlive(), "allocation mutator did not terminate");
    }
    java.lang.ref.Reference.reachabilityFence(roots);
    java.lang.ref.Reference.reachabilityFence(ballast);
  }

  public static void main(String[] args) throws Exception {
    check(args.length == 3 && args[1].equals("cycle"), "usage: JNI_LIBRARY cycle");
    ConcurrentTiming.start(args[2]);
    ConcurrentTiming.jitter(1);
    System.load(args[0]);
    cycle();
    ConcurrentTiming.end();
    System.out.println("{\"event\":\"fixture_result\",\"case\":\"cycle\",\"status\":\"passed\"}");
  }
}
