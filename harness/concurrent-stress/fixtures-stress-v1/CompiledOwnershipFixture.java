// Copyright 2026 The AndroidARC Authors
// SPDX-License-Identifier: Apache-2.0
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Restricted compiled-store fixture; ownership is checked by the real heap walk. */
public final class CompiledOwnershipFixture {
  private static native byte[] compile(String method);
  private static native long[] invoke(String method, Object[][] arrays);
  private static native long collect();
  private static native long address(Object object);
  private static native boolean allocated(long address);
  private static native boolean headless();
  private static native long preparePublish(Object[][] arrays);
  private static native long destinationAddress(Object[][] arrays);
  private static native void beginPublishWatch(Object[][] arrays);
  private static native long endPublishWatch();
  private static native Object[][] imageFixture();

  public static void $noinline$single(Object[][] g) { g[0][0] = g[1][0]; }
  public static void $noinline$nullStore(Object[][] g) { g[0][0] = null; }
  public static void $noinline$clearSource(Object[][] g) { g[1][0] = null; }
  public static void $noinline$self(Object[][] g) { g[0][0] = g[0][0]; }
  public static void $noinline$bounds(Object[][] g) { g[0][99999] = null; }
  public static void $noinline$partialFail(Object[][] g) { g[0][0] = g[1][0]; g[0][99999] = null; }
  public static void $noinline$typeStore(Object[][] g) { g[0][0] = g[1][0]; }
  public static void $noinline$redundant(Object[][] g) {
    Object[] dst = g[0];
    Object value = g[1][0];
    for (int i = 0; i < 100000; ++i) {
      dst[0] = value;
      dst[0] = value;
      dst[1] = value;
      dst[1] = value;
      dst[0] = null;
      dst[0] = null;
    }
  }
  public static void $noinline$carry(Object[][] g) {
    Object[] dst = g[0];
    Object[] src = g[1];
    for (int k = 0; k < 4000; ++k) {
      for (int i = 0; i < dst.length - 1; ++i) {
        dst[i] = src[i];
        src[i] = dst[i + 1];
      }
    }
  }
  public static void $noinline$clear(Object[][] g) {
    Object[] dst = g[0];
    for (int i = 0; i < dst.length; ++i) dst[i] = null;
  }
  public static void $noinline$publish(Object[][] g) {
    Object value = g[1][0];
    g[1][0] = null;
    Object[] dst = g[0];
    Object[] src = g[2];
    for (int i = 0; i < 20000000; ++i) dst[1] = src[i & 1];
    dst[0] = value;
  }

  // Deliberately excluded by the native opcode allowlist.
  public static void $noinline$badInvoke(Object[][] g) { System.gc(); }
  public static void $noinline$badAllocation(Object[][] g) { g[0][0] = new Object(); }

  private static void require(boolean ok, String why) {
    if (!ok) throw new AssertionError(why);
  }

  private static Object[][] fixture(int size, boolean uniform) {
    Object[][] g = new Object[][] {new Object[size], new Object[size]};
    Object shared = uniform ? new Object() : null;
    for (int i = 0; i < size; ++i) {
      g[0][i] = uniform ? shared : new Object();
      g[1][i] = uniform ? shared : new Object();
    }
    return g;
  }

  private static Object[][] emptyFixture(int size) {
    return new Object[][] {new Object[size], new Object[size]};
  }

  private static long[] runMethod(String name, Object[][] g) {
    long[] result = invoke("$noinline$" + name, g);
    require(result != null && result.length == 3, "bad native invocation result: " + name);
    require(result[0] >= 0 && result[1] <= result[2], "bad invocation counters: " + name);
    return result;
  }

  private static void collectTwice() {
    require(collect() > 0, "first real collection did not complete");
    require(collect() > 0, "second real collection did not complete");
  }

  private static long sourceOnlyGraph(Object[][] g) {
    g[1][0] = new Object();
    return address(g[1][0]);
  }

  private static long[] overwriteGraph(Object[][] g) {
    g[0][0] = new Object();
    g[1][0] = new Object();
    return new long[] {address(g[0][0]), address(g[1][0])};
  }

  private static long[] clearGraph(Object[][] g) {
    long[] tokens = new long[g[0].length];
    for (int i = 0; i < g[0].length; ++i) {
      g[0][i] = new Object();
      tokens[i] = address(g[0][i]);
    }
    return tokens;
  }

  private static void verifyOwnership() {
    Object[][] g = emptyFixture(1);
    long token = sourceOnlyGraph(g);
    collectTwice();
    require(allocated(token), "source-only target missing before transfer");
    runMethod("single", g);
    g[1][0] = null;
    collectTwice();
    require(allocated(token), "destination failed to retain transferred target");
    runMethod("nullStore", g);
    collectTwice();
    require(!allocated(token), "cleared target remains allocated");

    g = emptyFixture(1);
    long[] overwritten = overwriteGraph(g);
    collectTwice();
    runMethod("single", g);
    g[1][0] = null;
    collectTwice();
    require(!allocated(overwritten[0]), "overwritten old target remains allocated");
    require(allocated(overwritten[1]), "replacement target was reclaimed");
    runMethod("nullStore", g);
    collectTwice();
    require(!allocated(overwritten[1]), "cleared replacement remains allocated");

    g = emptyFixture(8);
    long[] cleared = clearGraph(g);
    collectTwice();
    for (long address : cleared) require(allocated(address), "clear target missing before clear");
    runMethod("clear", g);
    collectTwice();
    for (long address : cleared) require(!allocated(address), "clear failed to release array element");
  }

  private static void correctness() {
    Object[][] g = fixture(2, false);
    Object transferred = g[1][0];
    runMethod("single", g);
    require(g[0][0] == transferred, "ordinary store failed");

    runMethod("nullStore", g);
    require(g[0][0] == null, "null store failed");
    g[0][0] = g[0][1];
    Object self = g[0][0];
    runMethod("self", g);
    require(g[0][0] == self, "self store failed");

    Object[][] typed = new Object[][] {new CharSequence[2], new Object[] {"value", null}};
    runMethod("typeStore", typed);
    require(typed[0][0] == typed[1][0], "valid covariant store failed");

    Object old = g[0][0];
    boolean caught = false;
    try { runMethod("bounds", g); }
    catch (ArrayIndexOutOfBoundsException expected) { caught = true; }
    require(caught && g[0][0] == old, "bounds exception semantics changed");

    caught = false;
    try { runMethod("partialFail", g); }
    catch (ArrayIndexOutOfBoundsException expected) { caught = true; }
    require(caught && g[0][0] == g[1][0], "partial-failure store semantics changed");

    Object[][] badType = new Object[][] {new String[2], new Object[] {new Object(), null}};
    old = badType[0][0];
    caught = false;
    try { runMethod("typeStore", badType); }
    catch (ArrayStoreException expected) { caught = true; }
    require(caught && badType[0][0] == old, "array-store exception semantics changed");

    Object[][] publish = new Object[][] {new Object[2], new Object[] {new Object()}, new Object[] {new Object(), new Object()}};
    Object saved = publish[1][0];
    Object last = publish[2][1];
    runMethod("publish", publish);
    require(publish[1][0] == null && publish[0][0] == saved && publish[0][1] == last,
        "publish live-value or endpoint semantics changed");
  }

  private static Object[][] publishGraph() {
    return new Object[][] {new Object[2], new Object[1],
        new Object[] {new Object(), new Object()}};
  }

  private static void verifyCompiledRootAcrossGc() {
    // Native setup returns only an integer token. No interpreted frame or JNI
    // caller receives a reference to this target.
    Object[][] control = publishGraph();
    long controlToken = preparePublish(control);
    require(controlToken != 0, "native control target creation failed");
    collectTwice();  // Mature the source edge before the clearing prewrite.
    control[1][0] = null;
    collectTwice();
    require(!allocated(controlToken), "old-edge log alone retained unrooted control target");

    for (int attempt = 0; attempt < 4; ++attempt) {
      Object[][] graph = publishGraph();
      long token = preparePublish(graph);
      require(token != 0, "native publish target creation failed");
      collectTwice();  // The target must be old before compiled source clearing.
      AtomicBoolean running = new AtomicBoolean(true);
      AtomicReference<Throwable> workerFailure = new AtomicReference<>();
      Thread worker = new Thread(() -> {
        for (int collection = 0; collection < 16 && running.get(); ++collection) {
          try {
            collect();
          } catch (Throwable failure) {
            workerFailure.compareAndSet(null, failure);
            break;
          }
        }
      }, "compiled-ownership-collector");
      long overlappingPauses;
      long[] invocation = null;
      beginPublishWatch(graph);
      try {
        worker.start();
        invocation = runMethod("publish", graph);
      } finally {
        running.set(false);
        boolean interrupted = false;
        while (worker.isAlive()) {
          try {
            worker.join();
          } catch (InterruptedException ignored) {
            interrupted = true;
          }
        }
        overlappingPauses = endPublishWatch();
        if (interrupted) Thread.currentThread().interrupt();
      }
      Throwable failure = workerFailure.get();
      if (failure != null) throw new AssertionError("collector worker failed", failure);
      require(invocation != null && invocation[2] - invocation[1] >= overlappingPauses,
          "pause observer and completed-collection epochs disagree");
      require(graph[1][0] == null && destinationAddress(graph) == token && allocated(token),
          "compiled local failed to survive collection or publish exact target");
      runMethod("nullStore", graph);
      collectTwice();
      require(!allocated(token), "published target not reclaimed after compiled clear");
      if (overlappingPauses >= 2) {
        System.out.println("{\"event\":\"gc_root_overlap\",\"attempt\":" + attempt
            + ",\"both_null_completed_pauses\":" + overlappingPauses
            + ",\"collections_during_invoke\":" + (invocation[2] - invocation[1]) + "}");
        return;
      }
    }
    throw new AssertionError("no invocation completed two pauses while source and destination were null");
  }

  private static void verifyConcurrentCompiledStores() {
    Object[][] graph = fixture(2, false);
    require(graph[0][0] != graph[1][0] && graph[0][1] != graph[1][0],
        "contention graph lacks distinct initial and source objects");
    long before = collect();
    require(before > 0, "contention baseline collection failed");
    CountDownLatch start = new CountDownLatch(1);
    CountDownLatch release = new CountDownLatch(1);
    AtomicReference<Throwable> failure = new AtomicReference<>();
    AtomicInteger[] calls = {new AtomicInteger(), new AtomicInteger()};
    Thread[] workers = new Thread[2];
    for (int workerIndex = 0; workerIndex < workers.length; ++workerIndex) {
      final int index = workerIndex;
      workers[index] = new Thread(() -> {
        try {
          start.await();
          for (int call = 0; call < 8; ++call) {
            runMethod("redundant", graph);
            calls[index].incrementAndGet();
          }
          release.await();  // Keep both threads alive through the GC requests.
        } catch (Throwable caught) {
          failure.compareAndSet(null, caught);
        }
      }, "compiled-store-worker-" + index);
    }
    long after = before;
    try {
      workers[0].start();
      workers[1].start();
      start.countDown();
      for (int request = 0; request < 8; ++request) {
        if (failure.get() != null) {
          throw new AssertionError("contention worker failed", failure.get());
        }
        require(workers[0].isAlive() && workers[1].isAlive(),
            "contention workers ended before GC requests completed");
        after = collect();
      }
    } finally {
      start.countDown();
      release.countDown();
      boolean interrupted = false;
      for (Thread worker : workers) {
        if (worker == null) continue;
        while (worker.isAlive()) {
          try {
            worker.join();
          } catch (InterruptedException ignored) {
            interrupted = true;
          }
        }
      }
      if (interrupted) Thread.currentThread().interrupt();
    }
    if (failure.get() != null) throw new AssertionError("contention worker failed", failure.get());
    require(calls[0].get() == 8 && calls[1].get() == 8,
        "concurrent compiled store call count mismatch");
    require(after - before >= 8, "eight real contention collections did not complete");
    require(graph[0][0] == null && graph[0][1] == graph[1][0],
        "concurrent compiled stores produced wrong final endpoints");
    System.out.println("{\"event\":\"compiled_store_contention\",\"worker0_calls\":"
        + calls[0].get() + ",\"worker1_calls\":" + calls[1].get()
        + ",\"gc_delta\":" + (after - before) + "}");
  }

  private static void verifyImageArrayFallback() {
    Object[][] graph = imageFixture();
    require(graph != null && graph.length == 2 && graph[0].length > 0 && graph[1].length == 1,
        "native image-root fixture is malformed");
    Object original = graph[0][0];
    require(original != null && graph[1][0] == original,
        "image-root fixture lacks an existing reference");
    long owner = address(graph[0]);
    require(owner > 0, "image-root owner address is invalid");
    runMethod("single", graph);  // Writes the exact existing reference back.
    require(graph[0][0] == original && graph[1][0] == original,
        "image-root identity changed after same-reference compiled store");
    collectTwice();
    require(graph[0][0] == original && graph[1][0] == original,
        "image-root identity changed after collection");
    System.out.println("{\"event\":\"image_array_fallback\",\"owner\":" + owner
        + ",\"same_reference\":true}");
  }

  private static void benchmark(String workload) {
    require(workload.equals("redundant") || workload.equals("carry"), "unsupported benchmark");
    for (int sample = -3; sample < 10; ++sample) {
      Object[][] g = fixture(workload.equals("carry") ? 32 : 2, false);
      Object sourceTail = workload.equals("carry") ? g[1][31] : null;
      // Exercise mature slots rearmed by real collections, outside the clock.
      collectTwice();
      long[] result = runMethod(workload, g);
      if (workload.equals("redundant")) {
        require(g[0][0] == null && g[0][1] == g[1][0], "wrong redundant endpoints");
      } else {
        for (int i = 0; i < 31; ++i) {
          require(g[0][i] == g[0][31] && g[1][i] == g[0][31], "wrong carry endpoint " + i);
        }
        require(g[1][31] == sourceTail, "carry changed src[31]");
      }
      if (sample >= 0) {
        System.out.println("{\"event\":\"timing\",\"workload\":\"" + workload
            + "\",\"sample\":" + sample + ",\"elapsed_ns\":" + result[0]
            + ",\"collections_before\":" + result[1] + ",\"collections_after\":" + result[2] + "}");
      }
    }
  }

  public static void main(String[] args) throws Exception {
    require(args.length >= 3, "JNI_LIBRARY MODE CODE_DIRECTORY [redundant|carry]");
    String mode = args[1];
    require(mode.equals("stock") || mode.equals("conservative") || mode.equals("optimized"), "bad mode");
    System.load(args[0]);
    require(headless() == !mode.equals("stock"), "headless mode mismatch");
    File dir = new File(args[2]);
    require(dir.isDirectory(), "code directory missing");
    String[] names = {"single", "nullStore", "self", "bounds", "partialFail", "typeStore", "redundant", "carry", "clear", "publish"};
    for (String name : names) {
      byte[] code = compile("$noinline$" + name);
      require(code != null && code.length > 0, "compilation failed: " + name);
      try (FileOutputStream out = new FileOutputStream(new File(dir, name + ".bin"))) { out.write(code); }
      System.out.println("{\"event\":\"compiled\",\"name\":\"" + name + "\",\"bytes\":" + code.length + "}");
    }
    for (String name : new String[] {"badInvoke", "badAllocation"}) {
      boolean rejected = false;
      try { compile("$noinline$" + name); } catch (IllegalStateException expected) { rejected = true; }
      require(rejected, "unsafe fixture accepted: " + name);
    }
    correctness();
    verifyOwnership();
    if (args.length == 3 && !mode.equals("stock")) {
      verifyCompiledRootAcrossGc();
      verifyConcurrentCompiledStores();
      verifyImageArrayFallback();
    }
    System.out.println("{\"event\":\"correctness\",\"passed\":true,\"mode\":\"" + mode + "\"}");
    if (args.length == 4) benchmark(args[3]);
    else require(args.length == 3, "unexpected arguments");
  }
}
