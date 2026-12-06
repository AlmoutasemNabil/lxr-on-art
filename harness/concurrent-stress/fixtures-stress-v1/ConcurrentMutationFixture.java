// Restricted ART correctness fixture. Raw addresses observe identity and never root targets.
import java.io.File;
import java.io.FileOutputStream;
import java.lang.ref.Reference;
import java.lang.ref.WeakReference;

public final class ConcurrentMutationFixture {
  private static native byte[] compileStore(String method);
  private static native long compiledPrewriteCount();
  private static native void recordGateSnapshot(Object[][] graph,long target,int stage);
  private static native long[] prepareStoreGraph(Object[][] graph);
  private static native boolean armScanGate(Object[][] graph, long source, long target);
  private static native void restoreSource(Object[][] graph, long source);
  private static native long[] prepareWeakGraph(Object[][] graph, Object[] holder);
  private static native boolean armWeakScanGate(Object[][] graph, long target);
  private static native boolean readWeakGlobalIntoBlack(Object[][] graph);
  private static native boolean readWeakGlobalIntoSource(Object[][] graph);
  private static native void releaseWeakGlobal();
  private static native int scanGateState();
  private static native void releaseScanGate();
  private static native int targetStatus(long target);
  private static native int auditState(int index);
  private static native long rawSlot(Object[][] graph, int row);
  private static native long completed(int kind);
  private static native void mutatorHeartbeat();
  private static final int RC=1, INITIAL=2, FINAL=3, FULL=4;
  private static final long DEADLINE=60_000_000_000L, LIMIT=512L<<20;
  private static volatile long pressureBytes;
  private static volatile Object sink;
  private static volatile byte[][] ballast;

  private static void check(boolean value,String message) { if (!value) throw new AssertionError(message); }
  private static String counts() { return "["+completed(RC)+","+completed(INITIAL)+","+completed(FINAL)+","+completed(FULL)+"]"; }
  private static byte[] pressure(int size) {
    check(pressureBytes+size<=LIMIT,"allocation pressure exceeded 512 MiB");
    byte[] value=new byte[size];value[0]=(byte)pressureBytes;pressureBytes+=size;return value;
  }
  private static void promote() {
    long before=completed(RC),deadline=System.nanoTime()+DEADLINE;
    while (completed(RC)==before) {
      check(completed(INITIAL)==0&&completed(FINAL)==0&&completed(FULL)==0,"tracing before promotion");
      check(System.nanoTime()<deadline,"no natural promotion pause");sink=pressure(16*1024);
    }
    sink=null;
    check(completed(INITIAL)==0&&completed(FINAL)==0&&completed(FULL)==0,"promotion selected tracing");
  }
  private static final class MarkerStarter implements Runnable {
    volatile Throwable error;
    public void run() {
      try {
        for (int i=0;i<ballast.length&&completed(INITIAL)==0;i++) {
          if ((i&1023)==0) ConcurrentTiming.jitter(100+i);
          ballast[i]=pressure(1024);mutatorHeartbeat();
        }
        int round=0;
        while (completed(INITIAL)==0) {
          if ((round++&63)==0) ConcurrentTiming.jitter(100000+round);
          sink=pressure(16*1024);mutatorHeartbeat();
          check(completed(FULL)==0,"Full while starting concurrent mark");
        }
        // No further allocation-triggered stop while the worker is parked.
        sink=null;
      } catch (Throwable failure) { error=failure; }
    }
  }
  private static void compile(String name,String directory) throws Exception {
    byte[] code=compileStore("$noinline$"+name);
    check(code!=null&&code.length>0,"no optimized code for "+name);
    try (FileOutputStream out=new FileOutputStream(new File(directory,name+".bin"))) { out.write(code); }
    System.out.println("{\"event\":\"compiled\",\"name\":\""+name+"\",\"bytes\":"+code.length+"}");
  }
  // Helpers return before the worker resumes. No target local survives their frame.
  private static void transfer(Object[][] graph,long source) {
    restoreSource(graph,source);CompiledOwnershipFixture.$noinline$single(graph);CompiledOwnershipFixture.$noinline$clearSource(graph);
    check(rawSlot(graph,1)==0,"source deletion did not happen");graph[1]=null;
  }
  private static void exposeJava(Object[][] graph,Object[] holder,boolean compiled) {
    Object target=((WeakReference<?>)holder[0]).get();check(target!=null,"weak target cleared before exposure");
    if (compiled) { graph[1][0]=target;CompiledOwnershipFixture.$noinline$single(graph);CompiledOwnershipFixture.$noinline$clearSource(graph); }
    else graph[0][0]=target;
    holder[0]=null;
  }
  private static void exposeJni(Object[][] graph,boolean compiled) {
    if (compiled) {
      check(readWeakGlobalIntoSource(graph),"JNI weak-global exposure failed");
      CompiledOwnershipFixture.$noinline$single(graph);CompiledOwnershipFixture.$noinline$clearSource(graph);
    } else check(readWeakGlobalIntoBlack(graph),"JNI weak-global exposure failed");
    releaseWeakGlobal();
  }
  private static void warmCompiledCalls() {
    Object[][] warm=new Object[][] {new Object[1],new Object[1]};
    CompiledOwnershipFixture.$noinline$single(warm);
    CompiledOwnershipFixture.$noinline$clearSource(warm);
    rawSlot(warm,0);compiledPrewriteCount();
  }
  private static void run(String test,String mode,String codeDirectory) throws Exception {
    boolean satb=test.equals("satb"),javaWeak=test.equals("weak-java");
    check(satb||javaWeak||test.equals("weak-jni"),"unknown case");
    boolean compiled=!mode.equals("interpreted");check(!satb||compiled,"SATB test requires compiled stores");
    if (compiled) { Class.forName("CompiledOwnershipFixture");compile("single",codeDirectory);compile("clearSource",codeDirectory);warmCompiledCalls(); }
    check(completed(RC)==0&&completed(INITIAL)==0&&completed(FINAL)==0&&completed(FULL)==0,"collection before graph setup");
    Object[][] graph=new Object[][] {new Object[1],new Object[1],null};Object[] holder=new Object[1];
    long[] tokens=satb?prepareStoreGraph(graph):prepareWeakGraph(graph,holder);
    check(tokens!=null&&tokens.length==4,"graph setup failed");
    if (javaWeak) releaseWeakGlobal();else if (!satb) holder[0]=null;
    WeakReference<Object> unexposed=new WeakReference<>(new Object());
    promote();
    check(auditState(0)==1&&auditState(1)==1,"promotion lost target identities");
    check((targetStatus(tokens[2])&2)!=0&&(targetStatus(tokens[3])&2)!=0,"promoted targets unallocated");
    System.out.println("{\"event\":\"mutation_graph_promoted\",\"case\":\""+test+"\",\"mode\":\""+mode
        +"\",\"counts\":"+counts()+",\"black_owner\":"+tokens[0]+",\"source\":"+tokens[1]
        +",\"target\":"+tokens[2]+",\"cycle_peer\":"+tokens[3]+"}");
    check(satb?armScanGate(graph,tokens[1],tokens[2]):armWeakScanGate(graph,tokens[2]),"scan gate refused graph");
    // Leave space below the normal emergency threshold. The controlled graph
    // adds mature occupancy; 24 MiB of payload crossed the 85% space cutoff.
    ballast=new byte[20*1024][];MarkerStarter starter=new MarkerStarter();
    Thread thread=new Thread(starter,"lxr-concurrent-start");thread.setDaemon(true);
    boolean released=false;
    try {
      ConcurrentTiming.jitter(2);thread.start();long deadline=System.nanoTime()+DEADLINE;int gate;
      while (((gate=scanGateState())&4)==0) {
        if (starter.error!=null) throw new AssertionError("mark starter failed",starter.error);
        check(completed(FINAL)==0&&completed(FULL)==0,"tracing ended before controlled mutation");
        check(System.nanoTime()<deadline,"no scan-complete gate");mutatorHeartbeat();Thread.yield();
      }
      thread.join(5000);check(!thread.isAlive()&&starter.error==null,"allocation thread still active at scan gate");
      int before=targetStatus(tokens[2]);
      check((gate&7)==7&&(gate&8)==0,"required owner/source scan ordering absent");
      check(before==7,"target not white and allocated during actual concurrent marking");
      check(completed(INITIAL)==1&&completed(FINAL)==0&&completed(FULL)==0,"not first active tracing cycle");
      recordGateSnapshot(graph,tokens[2],0);
      long compiledBefore=compiledPrewriteCount();
      ConcurrentTiming.jitter(3);
      if (satb) transfer(graph,tokens[1]);else if (javaWeak) exposeJava(graph,holder,compiled);else exposeJni(graph,compiled);
      check(rawSlot(graph,0)==tokens[2],"publication did not store exact target");
      check(satb?graph[1]==null:rawSlot(graph,1)==0,"temporary source edge still present");
      check(holder[0]==null,"weak holder still rooted");
      check(completed(INITIAL)==1&&completed(FINAL)==0&&completed(FULL)==0,"mutation completed outside active mark");
      long compiledAfter=compiledPrewriteCount();
      check(!compiled||compiledAfter>compiledBefore,"direct call did not reach compiled prewrite");
      recordGateSnapshot(graph,tokens[2],1);
      ConcurrentTiming.jitter(4);releaseScanGate();released=true;
      System.out.println("{\"event\":\"controlled_store_completed\",\"case\":\""+test+"\",\"mode\":\""+mode
          +"\",\"compiled_prewrites\":"+(compiledAfter-compiledBefore)+"}");
      deadline=System.nanoTime()+DEADLINE;
      while (completed(FINAL)==0) {
        check(completed(FULL)==0,"Full fallback instead of FinalMark");
        check(System.nanoTime()<deadline,"concurrent cycle did not finish");mutatorHeartbeat();sink=pressure(16*1024);
      }
      sink=null;
      int first=auditState(0),second=auditState(1),firstStatus=targetStatus(tokens[2]),secondStatus=targetStatus(tokens[3]);
      long destination=rawSlot(graph,0);
      System.out.println("{\"event\":\"mutation_final_endpoint\",\"case\":\""+test+"\",\"mode\":\""+mode
          +"\",\"first_state\":"+first+",\"second_state\":"+second+",\"first_status\":"+firstStatus
          +",\"second_status\":"+secondStatus+",\"destination\":"+destination
          +",\"target\":"+tokens[2]+",\"gate_state\":"+scanGateState()+",\"counts\":"+counts()+"}");
      check(first==1&&second==1&&(firstStatus&2)!=0&&(secondStatus&2)!=0,"premature reclamation of strongly published target");
      check(destination==tokens[2],"strong publication changed after FinalMark");
      check(completed(INITIAL)==1&&completed(FINAL)==1&&completed(FULL)==0,"unexpected extra tracing");
      check(unexposed.get()==null,"unexposed weak control survived FinalMark");
      // Dereference only after identity/allocation checks; it cannot rescue the target.
      Object[] target=(Object[])graph[0][0];check(((Object[])target[0])[0]==target,"surviving cycle contents corrupt");
      System.out.println("{\"event\":\"unexposed_weak_control\",\"cleared\":true}");
    } finally {
      if (!released) releaseScanGate();if (thread.isAlive()) thread.join(10000);releaseWeakGlobal();
      check(!thread.isAlive(),"allocation thread leaked");
    }
    Reference.reachabilityFence(graph);Reference.reachabilityFence(holder);
    Reference.reachabilityFence(unexposed);Reference.reachabilityFence(ballast);
  }
  public static void main(String[] args) throws Exception {
    check(args.length==5,"usage: JNI_LIBRARY CASE MODE SEED CODE_DIRECTORY");
    ConcurrentTiming.start(args[3]);ConcurrentTiming.jitter(1);
    java.util.concurrent.locks.LockSupport.parkNanos(1);System.load(args[0]);run(args[1],args[2],args[4]);ConcurrentTiming.end();
    System.out.println("{\"event\":\"fixture_result\",\"case\":\""+args[1]+"\",\"mode\":\""+args[2]+"\",\"status\":\"passed\"}");
  }
}
