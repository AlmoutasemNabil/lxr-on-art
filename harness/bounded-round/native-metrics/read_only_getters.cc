// Exact read-only Heap getter definitions from each matching ART heap.cc.
// They are hidden in libart, so provide local hidden definitions for this DSO.
#include "gc/heap.h"
#include "base/timing_logger.h"
#include "base/mutex.h"
#include "thread-current-inl.h"
#include "gc/collector/garbage_collector.h"
#if defined(MMTK_ART_HEADLESS_HOST_TRIAL)
#include "mmtk/host_collection.h"
#endif
namespace art {
size_t CumulativeLogger::GetIterations() const {
  MutexLock mu(Thread::Current(), *GetLock());
  return iterations_;
}
namespace gc {
uint64_t Heap::GetTotalGcCpuTime() {
  uint64_t sum = 0;
  for (auto* collector : garbage_collectors_) {
    sum += collector->GetTotalCpuTime();
  }
  return sum;
}
uint64_t Heap::GetGcCount() const {
#if defined(MMTK_ART_HEADLESS_HOST_TRIAL)
  if (mmtk_host_heap_ != nullptr) return mmtk::CompletedCollections();
#endif
  uint64_t gc_count = 0U;
  for (auto* collector : garbage_collectors_) {
    gc_count += collector->GetCumulativeTimings().GetIterations();
  }
  return gc_count;
}
}
}
