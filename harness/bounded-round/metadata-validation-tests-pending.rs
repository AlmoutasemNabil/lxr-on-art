// Pending: include as a child of immixspace.rs only in an approved disposable
// post-metadata test snapshot. The proposal is NOT applied by this file.
use super::*;
use crate::util::metadata::side_metadata::SideMetadataContext;
use crate::util::test_util::mock_vm::{MockVM, MockVMConfig};
use crate::vm::*;
struct Layout;
type VM = MockVM<Layout>;
impl MockVMConfig for Layout {
    type VMSlot = Address;
    type VMMemorySlice = std::ops::Range<Address>;
    type FinalizableType = ObjectReference;
    const GLOBAL_FIELD_UNLOG_BIT_SPEC: VMGlobalFieldUnlogBitSpec = VMGlobalFieldUnlogBitSpec::side_first_compressed();
    const GLOBAL_LOG_BIT_SPEC: VMGlobalLogBitSpec = VMGlobalLogBitSpec::side_after(Self::GLOBAL_FIELD_UNLOG_BIT_SPEC.as_spec());
    const LOCAL_LOS_MARK_NURSERY_SPEC: VMLocalLOSMarkNurserySpec = VMLocalLOSMarkNurserySpec::side_first();
    const LOCAL_MARK_BIT_SPEC: VMLocalMarkBitSpec = VMLocalMarkBitSpec::side_after(Self::LOCAL_LOS_MARK_NURSERY_SPEC.as_spec());
    const LOCAL_PINNING_BIT_SPEC: VMLocalPinningBitSpec = VMLocalPinningBitSpec::side_after(Self::LOCAL_MARK_BIT_SPEC.as_spec());
    const LOCAL_FORWARDING_BITS_SPEC: VMLocalForwardingBitsSpec = VMLocalForwardingBitsSpec::side_after(Self::LOCAL_PINNING_BIT_SPEC.as_spec());
    const LOCAL_FORWARDING_POINTER_SPEC: VMLocalForwardingPointerSpec = VMLocalForwardingPointerSpec::side_after(Self::LOCAL_FORWARDING_BITS_SPEC.as_spec());
}
fn pointer()->SideMetadataSpec {
    match *<<VM as VMBinding>::VMObjectModel as ObjectModel<VM>>::LOCAL_FORWARDING_POINTER_SPEC {MetadataSpec::OnSide(s)=>s,_=>panic!("side layout required")}
}
fn bits()->SideMetadataSpec {
    match *<<VM as VMBinding>::VMObjectModel as ObjectModel<VM>>::LOCAL_FORWARDING_BITS_SPEC {MetadataSpec::OnSide(s)=>s,_=>panic!("side layout required")}
}
#[test]
fn omission_removes_only_pointer_and_keeps_forwarding_bits_and_offsets() {
    let before=ImmixSpace::<VM>::side_metadata_specs(true,false);
    let after=ImmixSpace::<VM>::side_metadata_specs(true,true);
    assert!(before.contains(&pointer()));assert!(!after.contains(&pointer()));
    assert!(after.contains(&bits()),"RC forwarding-state reads must remain mapped");
    let expected:Vec<_>=before.iter().copied().filter(|s|*s!=pointer()).collect();
    assert_eq!(after,expected,"no other metadata, names or offsets may change");
    assert_eq!(before,ImmixSpace::<VM>::side_metadata_specs(true,false),"declared VM layout remains stable");
}
#[test]
fn side_forwarding_pointer_charge_is_exactly_one_data_page_per_data_page() {
    let before=SideMetadataContext{global:vec![],local:ImmixSpace::<VM>::side_metadata_specs(true,false)};
    let after=SideMetadataContext{global:vec![],local:ImmixSpace::<VM>::side_metadata_specs(true,true)};
    // A word-sized pointer per word-sized object region has a 1:1 byte charge.
    assert_eq!(pointer().log_num_of_bits,crate::util::constants::LOG_BITS_IN_WORD);
    assert_eq!(pointer().log_bytes_in_region,crate::util::constants::LOG_MIN_OBJECT_SIZE as usize);
    for pages in [0,1,7,63,1024,2048] {
        assert_eq!(before.calculate_reserved_pages(pages)-after.calculate_reserved_pages(pages),pages);
    }
}
#[test]
fn unrelated_non_rc_immix_keeps_its_original_metadata_vector() {
    let before=ImmixSpace::<VM>::side_metadata_specs(false,false);
    assert!(before.contains(&pointer()));
    assert_eq!(ImmixSpace::<VM>::side_metadata_specs(false,true),before,"the optimization is RC-only");
}
