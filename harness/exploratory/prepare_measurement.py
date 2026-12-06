from pathlib import Path
P=Path(__file__).resolve().parent; B=P/'measurement-src/binding/binding-src'
p=B/'lib.rs';p.write_text(p.read_text().replace('pub mod collection;','pub mod collection;\nmod measurement_metrics;'))
p=B/'collection.rs';s=p.read_text().replace('        // SAFETY: Assumes upcalls is valid\n        unsafe { ((*UPCALLS).suspend_mutators)(tls) }','        crate::measurement_metrics::pause_start();\n        // SAFETY: Assumes upcalls is valid\n        unsafe { ((*UPCALLS).suspend_mutators)(tls) }').replace('        unsafe { ((*UPCALLS).resume_mutators)(tls) }','        unsafe { ((*UPCALLS).resume_mutators)(tls) }\n        crate::measurement_metrics::pause_end();');p.write_text(s)
p=B/'api.rs';s=p.read_text().replace('    mmtk::memory_manager::start_worker::<Art>(&SINGLETON, tls, worker);','    crate::measurement_metrics::worker_start();\n    mmtk::memory_manager::start_worker::<Art>(&SINGLETON, tls, worker);\n    crate::measurement_metrics::worker_end();');p.write_text(s)
p=B/'headless_requests.rs';p.write_text(p.read_text()+'''
// ABI-only inert stubs for native diagnostics in a measurement collector.
// Gates stay disabled: diagnostic validators must never accept these values.
#[cfg(not(feature = "headless_audit"))]
#[no_mangle]
pub extern "C" fn mmtk_headless_audit_watch(_first: usize, _second: usize) {}
#[cfg(not(feature = "headless_audit"))]
#[no_mangle]
pub extern "C" fn mmtk_headless_audit_note_drop() {}
#[cfg(not(feature = "headless_audit"))]
#[no_mangle]
pub extern "C" fn mmtk_headless_audit_state(_index: usize) -> usize { 0 }
''')
(B/'measurement_metrics.rs').write_text('''//! Opt-in endpoint measurements. No audit hooks or object tracking.
use std::cell::Cell;
use std::sync::{OnceLock, atomic::{AtomicU64, Ordering}};
static ENABLED: OnceLock<bool> = OnceLock::new();
static PAUSE_ID: AtomicU64 = AtomicU64::new(0);
thread_local! { static PAUSE: Cell<Option<(u64,u64,u64,u32)>> = const { Cell::new(None) }; }
fn enabled() -> bool { *ENABLED.get_or_init(|| std::env::var("LXR_MEASUREMENT_METRICS").as_deref() == Ok("1")) }
fn clock(id: libc::clockid_t) -> u64 {
    let mut t = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    assert_eq!(unsafe { libc::clock_gettime(id, &mut t) }, 0);
    t.tv_sec as u64 * 1_000_000_000 + t.tv_nsec as u64
}
fn tid() -> i64 { unsafe { libc::syscall(libc::SYS_gettid) as i64 } }
pub fn worker_start() {
    if enabled() { eprintln!("LXR_MEAS_WORKER event=start tid={} wall_ns={} cpu_ns={}", tid(), clock(libc::CLOCK_MONOTONIC), clock(libc::CLOCK_THREAD_CPUTIME_ID)); }
}
pub fn worker_end() {
    if enabled() { eprintln!("LXR_MEAS_WORKER event=end tid={} wall_ns={} cpu_ns={}", tid(), clock(libc::CLOCK_MONOTONIC), clock(libc::CLOCK_THREAD_CPUTIME_ID)); }
}
pub fn pause_start() {
    if !enabled() { return; }
    let kind = crate::headless_requests::mmtk_headless_current_pause_kind();
    let id = PAUSE_ID.fetch_add(1, Ordering::Relaxed) + 1;
    let cpu = clock(libc::CLOCK_THREAD_CPUTIME_ID);
    let wall = clock(libc::CLOCK_MONOTONIC);
    PAUSE.with(|p| { assert!(p.get().is_none()); p.set(Some((id,wall,cpu,kind))); });
}
pub fn pause_end() {
    if !enabled() { return; }
    let wall = clock(libc::CLOCK_MONOTONIC);
    let cpu = clock(libc::CLOCK_THREAD_CPUTIME_ID);
    PAUSE.with(|p| {
        let (id,start_wall,start_cpu,kind) = p.take().expect("matching pause start");
        eprintln!("LXR_MEAS_PAUSE id={} kind={} tid={} start_wall_ns={} end_wall_ns={} wall_ns={} start_cpu_ns={} end_cpu_ns={} cpu_ns={}", id,kind,tid(),start_wall,wall,wall-start_wall,start_cpu,cpu,cpu-start_cpu);
    });
}
''')
