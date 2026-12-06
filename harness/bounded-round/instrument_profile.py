from pathlib import Path
P=Path(__file__).resolve().parent;S=P/'source-profile';C=S/'core/src';B=S/'binding/binding-src'
p=S/'binding/Cargo.toml';p.write_text(p.read_text().replace('/measurement/attribution-src-v5/core','/round/source-profile/core'))
p=C/'util/mod.rs';p.write_text(p.read_text().replace('pub mod measurement_detail;','pub mod measurement_detail;\n/// Isolated per-pause exclusive profiler.\npub mod pause_profiler;'))
(C/'util/pause_profiler.rs').write_text(r'''//! Diagnostic-only current-worker attribution. No GC references are retained.
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::sync::OnceLock;
static ENABLED: OnceLock<bool> = OnceLock::new();
/// Explicitly arm the profiler in this isolated source variant.
pub fn enabled() -> bool { *ENABLED.get_or_init(|| std::env::var("LXR_PAUSE_PROFILE").as_deref() == Ok("1")) }
fn clock(id: libc::clockid_t) -> u64 {
    let mut t = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    assert_eq!(unsafe { libc::clock_gettime(id, &mut t) }, 0);
    t.tv_sec as u64 * 1_000_000_000 + t.tv_nsec as u64
}
fn now() -> (u64,u64) { (clock(libc::CLOCK_MONOTONIC),clock(libc::CLOCK_THREAD_CPUTIME_ID)) }
#[derive(Default)]
struct Row { cpu: u64, wall: u64, calls: u64, units: u64 }
#[derive(Default)]
struct State { stack: Vec<&'static str>, active: bool, id: u64, kind: u32, last_wall: u64, last_cpu: u64, rows: BTreeMap<&'static str,Row>, pending: Option<(u64,u32,BTreeMap<&'static str,Row>)> }
impl State {
    fn charge(&mut self, wall: u64, cpu: u64) {
        if self.active {
            let name = self.stack.last().copied().unwrap_or("scheduler_or_unscoped");
            let row = self.rows.entry(name).or_default();
            row.cpu += cpu.checked_sub(self.last_cpu).expect("CPU clock monotonic");
            row.wall += wall.checked_sub(self.last_wall).expect("wall clock monotonic");
        }
        self.last_wall=wall; self.last_cpu=cpu;
    }
}
thread_local! { static STATE: RefCell<State> = RefCell::new(State::default()); }
/// A nested work scope. Exclusive time belongs to the innermost active scope.
pub struct Guard { depth: usize, live: bool }
impl Guard {
    /// Start a diagnostic scope without producing per-packet log records.
    pub fn begin(name: &'static str) -> Option<Self> {
        if !enabled() { return None; }
        let (wall,cpu)=now();
        Some(STATE.with(|s| { let mut s=s.borrow_mut();s.charge(wall,cpu);if s.active {s.rows.entry(name).or_default().calls+=1;}s.stack.push(name);Self {depth:s.stack.len(),live:true} }))
    }
    /// Finish with an optional aggregate work-unit count (never a CPU estimate).
    pub fn finish(mut self, units: usize) { self.end(units); }
    fn end(&mut self, units: usize) {
        if !self.live { return; }
        let (wall,cpu)=now();
        STATE.with(|s| {let mut s=s.borrow_mut();assert_eq!(s.stack.len(),self.depth,"profile stack LIFO");s.charge(wall,cpu);let name=s.stack.pop().unwrap();if s.active {s.rows.entry(name).or_default().units+=units as u64;}});
        self.live=false;
    }
}
impl Drop for Guard { fn drop(&mut self) {self.end(0);} }
/// Use precisely the pre-suspend measurement clock samples as pause origin.
pub fn pause_begin(id: u64, kind: u32, wall: u64, cpu: u64) {
    if !enabled() { return; }
    STATE.with(|s| {let mut s=s.borrow_mut();assert!(!s.active);assert!(s.pending.is_none());s.active=true;s.id=id;s.kind=kind;s.last_wall=wall;s.last_cpu=cpu;s.rows.clear();let carried=s.stack.clone();for name in carried {s.rows.entry(name).or_default().calls+=1;}});
}
/// Stop attribution at precisely the saved pre-resume endpoint, then defer logs.
pub fn pause_end(wall: u64, cpu: u64) {
    if !enabled() { return; }
    STATE.with(|s| {let mut s=s.borrow_mut();assert!(s.active);s.charge(wall,cpu);s.active=false;let rows=std::mem::take(&mut s.rows);s.pending=Some((s.id,s.kind,rows));});
}
/// Emit one aggregate row per contributing scope after mutators resume.
pub fn emit_pending(id: u64) {
    if !enabled() { return; }
    let pending=STATE.with(|s|s.borrow_mut().pending.take()).expect("profile pause pending");assert_eq!(id,pending.0);
    let tid=unsafe {libc::syscall(libc::SYS_gettid)};
    for (name,row) in pending.2 {
        let line=format!("LXR_PROFILE {{\"pause\":{},\"kind\":{},\"tid\":{},\"scope\":{:?},\"exclusive_cpu_ns\":{},\"exclusive_wall_ns\":{},\"calls\":{},\"units\":{}}}\n",id,pending.1,tid,name,row.cpu,row.wall,row.calls,row.units);
        let b=line.as_bytes();let n=unsafe {libc::write(libc::STDERR_FILENO,b.as_ptr().cast(),b.len())};if n<0 || n as usize!=b.len(){std::process::abort();}
    }
}
''')
p=C/'scheduler/work.rs';s=p.read_text().replace('        // Do the actual work\n        self.do_work(worker, mmtk);','        let profile = crate::util::pause_profiler::Guard::begin(self.get_type_name());\n        // Do the actual work\n        self.do_work(worker, mmtk);\n        if let Some(profile) = profile { profile.finish(0); }');p.write_text(s)
p=C/'util/measurement_detail.rs';s=p.read_text().replace('kind: u32, wall: u64, cpu: u64 }','kind: u32, wall: u64, cpu: u64, profile: Option<crate::util::pause_profiler::Guard> }').replace('Some(Self { name, unit, kind, cpu:', 'let profile = crate::util::pause_profiler::Guard::begin(name);\n        Some(Self { name, unit, kind, profile, cpu:').replace('        let tid = unsafe { libc::syscall(libc::SYS_gettid) };\n        let line = format!("LXR_MEAS_DETAIL scope={}', '        if let Some(profile) = self.profile { profile.finish(count); }\n        let tid = unsafe { libc::syscall(libc::SYS_gettid) };\n        let line = format!("LXR_MEAS_DETAIL scope={}',1);p.write_text(s)
p=B/'measurement_metrics.rs';s=p.read_text().replace('    PAUSE.with(|p| { assert!(p.get().is_none()); p.set(Some((id,wall,cpu,kind))); });','    mmtk::util::pause_profiler::pause_begin(id,kind,wall,cpu);\n    PAUSE.with(|p| { assert!(p.get().is_none()); p.set(Some((id,wall,cpu,kind))); });').replace('    let cpu = clock(libc::CLOCK_THREAD_CPUTIME_ID);\n    PAUSE.with(|p| {','    let cpu = clock(libc::CLOCK_THREAD_CPUTIME_ID);\n    mmtk::util::pause_profiler::pause_end(wall,cpu);\n    PAUSE.with(|p| {').replace('        barrier_snapshot(r.id, r.kind);','        mmtk::util::pause_profiler::emit_pending(r.id);\n        barrier_snapshot(r.id, r.kind);');p.write_text(s)
p=B/'collection.rs';s=p.read_text().replace('        unsafe { ((*UPCALLS).suspend_mutators)(tls) }','        let profile = mmtk::util::pause_profiler::Guard::begin("native_suspend_mutators");\n        unsafe { ((*UPCALLS).suspend_mutators)(tls) }\n        if let Some(profile) = profile { profile.finish(1); }').replace('        // Flush remembered sets','        let profile = mmtk::util::pause_profiler::Guard::begin("flush_mutators");\n        // Flush remembered sets').replace('''        }
    }

    fn resume_mutators''','''        }
        if let Some(profile) = profile { profile.finish(1); }
    }

    fn resume_mutators''',1);p.write_text(s)
