// Deterministic timing choices; scheduling itself remains intentionally concurrent.
public final class ConcurrentTiming {
  private static long seed;
  private static final java.util.concurrent.atomic.AtomicLong calls = new java.util.concurrent.atomic.AtomicLong();
  private static long mix(long x) {
    x ^= x >>> 30; x *= 0xbf58476d1ce4e5b9L;
    x ^= x >>> 27; x *= 0x94d049bb133111ebL;
    return x ^ (x >>> 31);
  }
  public static void start(String value) {
    seed = Long.parseLong(value);
    System.out.println("{\"event\":\"timing_seed\",\"seed\":" + seed + "}");
  }
  public static void jitter(long point) {
    long choice = mix(seed ^ point);
    calls.incrementAndGet();
    int yields = (int) (choice & 7);
    for (int i = 0; i < yields; i++) Thread.yield();
    int spins = (int) ((choice >>> 4) & 127);
    for (int i = 0; i < spins; i++) Thread.onSpinWait();
    if ((choice & 0x1000) != 0) java.util.concurrent.locks.LockSupport.parkNanos(1000 + ((choice >>> 16) & 0x1ffff));
  }
  public static void end() {
    System.out.println("{\"event\":\"timing_summary\",\"seed\":" + seed + ",\"jitter_calls\":" + calls.get() + "}");
  }
}
