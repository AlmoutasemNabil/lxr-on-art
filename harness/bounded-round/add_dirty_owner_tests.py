from pathlib import Path
P=Path(__file__).resolve().parent;S=P/'source-candidate';C=S/'core/src'
p=C/'util/test_util/mock_vm/vm.rs';s=p.read_text().replace('    const LXR_ALLOW_CONCURRENT_REFERENCES: bool = false;','    const LXR_ALLOW_CONCURRENT_REFERENCES: bool = false;\n    const LXR_NATIVE_REMEMBERED_SET: bool = false;\n    fn native_owner_kind(_tls: VMWorkerThread, _owner: ObjectReference) -> u32 { 1 }',1).replace('    const LXR_ALLOW_CONCURRENT_REFERENCES: bool = C::LXR_ALLOW_CONCURRENT_REFERENCES;','    const LXR_ALLOW_CONCURRENT_REFERENCES: bool = C::LXR_ALLOW_CONCURRENT_REFERENCES;\n    const LXR_NATIVE_REMEMBERED_SET: bool = C::LXR_NATIVE_REMEMBERED_SET;\n    fn native_owner_kind(tls: VMWorkerThread, owner: ObjectReference) -> u32 { C::native_owner_kind(tls, owner) }',1);p.write_text(s)
p=C/'plan/lxr/full_references.rs';p.write_text(p.read_text()+'\n#[cfg(all(test, feature = "mock_test"))]\n#[path = "native_remembered_tests.rs"]\nmod native_remembered_tests;\n')
(C/'plan/lxr/native_remembered_tests.rs').write_text('''//! Test the real remembered-set state transitions without a second selection implementation.
use super::*;
use crate::util::test_util::mock_vm::{MockVM, MockVMConfig};
use crate::util::{VMWorkerThread, VMThread, OpaquePointer};
use std::cell::RefCell;
#[derive(Clone)]
struct View { kind: u32, counted: Vec<ObjectReference>, strong: Vec<ObjectReference> }
thread_local! { static VIEWS: RefCell<HashMap<ObjectReference, View>> = RefCell::new(HashMap::new()); }
struct Config;
type VM = MockVM<Config>;
impl MockVMConfig for Config {
    type VMSlot = Address;
    type VMMemorySlice = std::ops::Range<Address>;
    type FinalizableType = ObjectReference;
    const LXR_NATIVE_REMEMBERED_SET: bool = true;
    fn native_owner_kind(_tls: VMWorkerThread, owner: ObjectReference) -> u32 {
        VIEWS.with(|v|v.borrow().get(&owner).map_or(0,|v|v.kind))
    }
    fn scan_native_object_values(_tls: VMWorkerThread, owner: ObjectReference, mut report: impl FnMut(ObjectReference)) {
        VIEWS.with(|v| {for o in &v.borrow()[&owner].counted {report(*o);}});
    }
    fn scan_native_strong_values(_tls: VMWorkerThread, owner: ObjectReference, mut report: impl FnMut(ObjectReference)) {
        VIEWS.with(|v| {for o in &v.borrow()[&owner].strong {report(*o);}});
    }
}
fn object(n: usize)->ObjectReference { ObjectReference::from_raw_address(unsafe{Address::from_usize(n)}).unwrap() }
fn tls()->VMWorkerThread { VMWorkerThread(VMThread(OpaquePointer::UNINITIALIZED)) }
fn view(owner:ObjectReference,kind:u32,counted:Vec<ObjectReference>,strong:Vec<ObjectReference>) {
    VIEWS.with(|v|{v.borrow_mut().insert(owner,View{kind,counted,strong});});
}
fn set(v:Vec<ObjectReference>)->HashSet<ObjectReference>{v.into_iter().collect()}
#[test]
fn dirty_selection_coalesces_tracked_ids_and_tracing_refreshes_all() {
    let state=FullReferences::<VM>::default();let a=object(0x10000);let b=object(0x20000);let child=object(0x30000);
    for owner in [a,b] {view(owner,1,vec![child],vec![child]);state.capture_new(tls(),owner,Pause::RefCount);}
    assert!(state.refresh_owners(Pause::RefCount).is_empty());
    state.native_dirty.lock().unwrap().extend([a,a,object(0x90000)]);
    assert_eq!(set(state.refresh_owners(Pause::RefCount)),set(vec![a]));
    assert!(state.refresh_owners(Pause::RefCount).is_empty(),"dirty epoch consumed exactly once");
    for pause in [Pause::InitialMark,Pause::FinalMark,Pause::Full] {
        assert_eq!(set(state.refresh_owners(pause)),set(vec![a,b]),"trace boundaries cannot skip clean owners");
    }
}
#[test]
fn young_dirty_is_drained_before_promotion_and_fresh_snapshot_covers_change() {
    let state=FullReferences::<VM>::default();let owner=object(0x11000);let child=object(0x31000);
    state.native_dirty.lock().unwrap().insert(owner);
    assert!(state.refresh_owners(Pause::RefCount).is_empty());
    assert!(state.native_dirty.lock().unwrap().is_empty(),"untracked identity cannot remain through reclamation");
    view(owner,1,vec![child],vec![child]);
    assert_eq!(state.capture_new(tls(),owner,Pause::RefCount),(vec![child],vec![child]));
    assert!(state.refresh_owners(Pause::RefCount).is_empty(),"promotion captured current native values without a lost notification");
}
#[test]
fn incapable_owner_never_creates_an_empty_snapshot() {
    let state=FullReferences::<VM>::default();let ordinary=object(0x12000);
    view(ordinary,0,vec![],vec![]);
    assert_eq!(state.capture_new(tls(),ordinary,Pause::RefCount),(vec![],vec![]));
    assert!(!state.has_native_snapshot(ordinary));
    assert!(state.refresh_owners(Pause::Full).is_empty());
}
#[test]
fn unchanged_reference_lease_is_selected_after_full_and_final_only_once() {
    let state=FullReferences::<VM>::default();let reference=object(0x13000);let strong=object(0x23000);let target=object(0x33000);
    view(reference,2,vec![],vec![]);view(strong,1,vec![target],vec![target]);
    state.capture_new(tls(),reference,Pause::Full);state.capture_new(tls(),strong,Pause::Full);
    for boundary in [Pause::Full,Pause::FinalMark] {
        assert_eq!(set(state.refresh_owners(boundary)),set(vec![reference,strong]));
        // The native Full/Final view removes synthetic weak ownership without a field store.
        state.native.lock().unwrap().insert(reference,NativeSnapshot::from_views(vec![],vec![],boundary));
        assert_eq!(set(state.refresh_owners(Pause::RefCount)),set(vec![reference]));
        view(reference,2,vec![target],vec![]);
        let restored=NativeSnapshot::capture::<VM>(tls(),reference,Pause::RefCount);
        assert_eq!(restored.counted_only(),vec![target]);assert!(restored.mark_strong().is_empty());
        state.native.lock().unwrap().insert(reference,restored);
        assert!(state.refresh_owners(Pause::RefCount).is_empty(),"no repeated lease restoration on unchanged RC");
    }
}
#[test]
fn retirement_clears_all_identities_before_address_reuse() {
    let state=FullReferences::<VM>::default();let owner=object(0x14000);let old=object(0x24000);let new=object(0x34000);
    view(owner,2,vec![old],vec![]);state.capture_new(tls(),owner,Pause::RefCount);state.native_dirty.lock().unwrap().insert(owner);
    assert_eq!(state.take_dead_views(owner),(vec![old],vec![]));
    assert!(!state.native_dirty.lock().unwrap().contains(&owner));assert!(!state.referent_owners.lock().unwrap().contains(&owner));
    assert_eq!(state.take_dead_views(owner),(vec![],vec![]),"old lease retired once");
    view(owner,1,vec![new,new],vec![new,new]);state.capture_new(tls(),owner,Pause::RefCount);
    assert!(state.refresh_owners(Pause::RefCount).is_empty(),"old weak-owner identity must not select reused native owner");
    assert_eq!(state.native_views(owner),(vec![new,new],vec![new,new]));
    assert_eq!(state.take_dead(owner),vec![new,new],"duplicate native leases survive retirement");
    assert!(state.take_dead(owner).is_empty());
}
''')
p=S/'binding/binding-src/headless_bridge.rs';s=p.read_text().replace('        assert_eq!(std::mem::offset_of!(crate::ArtUpcalls, scan_deferred_system_weak_values), 184);','        assert_eq!(std::mem::offset_of!(crate::ArtUpcalls, scan_deferred_system_weak_values), 184);\n        assert_eq!(std::mem::offset_of!(crate::ArtUpcalls, native_owner_kind), 192);');p.write_text(s)
