// Proposed additions to ART's manually synchronized mmtk.h; audit build only.
// Caller must hold shared ART mutator access for target_status.
// All uintptr_t inputs are opaque addresses and are never retained as roots.
// For ordering-only weak exposure, pass source=0 and source_slot=0.
#include <stdbool.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
bool mmtk_headless_audit_arm_scan_gate(uintptr_t owner,
                                       uintptr_t source,
                                       uintptr_t target,
                                       uintptr_t source_slot,
                                       bool suppress_satb);
// Bits: armed=1, owner scanned=2, worker parked outside ART shared lock=4,
// source scanned=8, released=16, compiled SATB suppression packet emitted=32,
// one old value selected for mutation=64, compiled old value observed=256.
uint32_t mmtk_headless_audit_scan_gate_state(void);
void mmtk_headless_audit_release_scan_gate(void);
// Bits: concurrent mark active with mutators running=1,
// exact target VO identity allocated=2, target white=4.
uint32_t mmtk_headless_audit_target_status(uintptr_t target);
// True only for the exact armed target, including the ordering-only weak mode.
bool mmtk_headless_audit_is_stress_target(uintptr_t target);
// The restricted compiled array-store helper brackets its existing prewrite
// with this thread-local marker. It must leave on every normal return path.
void mmtk_headless_audit_enter_compiled_store(uintptr_t slot);
void mmtk_headless_audit_leave_compiled_store(void);
#ifdef __cplusplus
}
#endif
