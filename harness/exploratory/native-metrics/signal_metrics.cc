// Read-only measurement JNI. Compile separately against each ART source/layout.
#include <jni.h>
#include <sys/resource.h>
#include <time.h>
#include <stdio.h>
#include <unistd.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include "gc/heap-inl.h"
#include "mirror/object-inl.h"
#include "runtime.h"
#include "scoped_thread_state_change-inl.h"

namespace {
jlong Nanos(clockid_t clock) {
  timespec ts{};
  if (clock_gettime(clock, &ts) != 0) return -1;
  return static_cast<jlong>(ts.tv_sec) * 1000000000LL + ts.tv_nsec;
}
clockid_t ThreadClock(pid_t tid) {
  return static_cast<clockid_t>((~static_cast<uint32_t>(tid) << 3) | 6u);
}
pid_t FindWorker() {
  jlong before = Nanos(CLOCK_THREAD_CPUTIME_ID);
  jlong encoded = Nanos(ThreadClock(static_cast<pid_t>(syscall(SYS_gettid))));
  jlong after = Nanos(CLOCK_THREAD_CPUTIME_ID);
  if (encoded < before || encoded > after) return -1;
  DIR* tasks = opendir("/proc/self/task");
  if (tasks == nullptr) return -1;
  pid_t found = -1;
  while (dirent* entry = readdir(tasks)) {
    char* end = nullptr;
    long tid = strtol(entry->d_name, &end, 10);
    if (end == entry->d_name || *end != '\0' || tid <= 0) continue;
    char path[96];
    snprintf(path, sizeof(path), "/proc/self/task/%ld/comm", tid);
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) continue;
    char comm[64]{};
    ssize_t length = read(fd, comm, sizeof(comm) - 1);
    close(fd);
    if (length > 0 && comm[length - 1] == '\n') comm[length - 1] = '\0';
    if (strcmp(comm, "MMTk GC worker") == 0) {
      if (found != -1) { found = -1; break; }
      found = static_cast<pid_t>(tid);
    }
  }
  closedir(tasks);
  return found;
}
jlong WorkerCpu() {
  // Discover once during the caller's early untimed snapshot.
  static const pid_t worker = FindWorker();
  return worker > 0 ? Nanos(ThreadClock(worker)) : -1;
}

}
namespace {
void ReadValues(jlong values[7]) {
  values[0] = Nanos(CLOCK_MONOTONIC);
  values[1] = Nanos(CLOCK_PROCESS_CPUTIME_ID);
  rusage usage{};
  values[2] = getrusage(RUSAGE_SELF, &usage) == 0 ? usage.ru_maxrss : -1;
  auto* heap = art::Runtime::Current()->GetHeap();
  values[3] = static_cast<jlong>(heap->GetTotalGcCpuTime());
  values[4] = static_cast<jlong>(heap->GetGcCount());
  values[5] = static_cast<jlong>(heap->GetBytesAllocated());
  values[6] = WorkerCpu();
}
}
extern "C" JNIEXPORT void JNICALL Java_SignalMetrics_capture(
    JNIEnv* env, jclass, jlongArray destination, jint stage) {
  if (destination == nullptr || env->GetArrayLength(destination) < 7) {
    return;  // Contract requires a preallocated array with seven entries.
  }
  jlong values[7];
  ReadValues(values);
  env->SetLongArrayRegion(destination, 0, 7, values);
  if (stage == 1 || stage == 2) {
    char marker[256];
    int length = snprintf(marker, sizeof(marker),
        "SIGNAL_WINDOW stage=%d wall_ns=%lld process_cpu_ns=%lld gc_cpu_ns=%lld gc_count=%lld\n",
        stage, static_cast<long long>(values[0]), static_cast<long long>(values[1]),
        static_cast<long long>(values[3]), static_cast<long long>(values[4]));
    if (length > 0 && length < static_cast<int>(sizeof(marker))) {
      (void)write(STDERR_FILENO, marker, static_cast<size_t>(length));
    }
  }
}
extern "C" JNIEXPORT jlongArray JNICALL Java_SignalMetrics_snapshot(JNIEnv* env, jclass) {
  jlong values[7];
  ReadValues(values);
  jlongArray result = env->NewLongArray(7);
  if (result != nullptr) env->SetLongArrayRegion(result, 0, 7, values);
  return result;
}
extern "C" JNIEXPORT jlong JNICALL Java_SignalMetrics_sizeOf(JNIEnv* env, jclass, jobject object) {
  if (object == nullptr) return 0;
  art::ScopedObjectAccess soa(env);
  return static_cast<jlong>(soa.Decode<art::mirror::Object>(object)->SizeOf());
}
