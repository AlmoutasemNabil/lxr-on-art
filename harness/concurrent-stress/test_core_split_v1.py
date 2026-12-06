import runner as r
O=r.O
env=['env','PATH=/work/experimental/lxr-art/toolchain/rust-1.92.0/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin','CARGO_HOME=/work/experimental/lxr-art/cargo-home','CARGO_TARGET_DIR=/record/core-target','CARGO_NET_OFFLINE=true','CC=/usr/bin/cc','CXX=/usr/bin/c++','GIT_DIR=/work/experimental/lxr-art/upstream/mmtk-core/.git/worktrees/mmtk-core-lxr-atomic-log','GIT_WORK_TREE=/record/core']
base=env+['cargo','test','--manifest-path','/record/core/Cargo.toml','-p','mmtk','--lib','--no-default-features','--features','side_metadata_32bit,mock_test,vo_bit,vm_space,non_moving_root,object_pinning,single_worker,lxr_stw,lxr_no_evac,immix_non_moving,set_unlog_bits_vm_space','--locked','--offline','--jobs','2']
tests=[
('core-split-snapshot-v1',[], 'plan::lxr::full_references::native_snapshot_tests',3,False),
('core-split-rc-v1',[], 'plan::lxr::mock_test_lxr_rc_checkpoint::mock_test_lxr_rc_acyclic_cycle_native_and_deferred_referent',1,True),
('core-split-full-v1',[], 'plan::lxr::mock_test_lxr_full_references::mock_test_lxr_full_reference_retention_and_native_owners',1,True),
('core-split-image-rc-v1',['ART_IMAGE_TEST_PAUSE=rc'],'plan::lxr::mock_test_lxr_image_roots::mock_test_lxr_image_root_accounting',1,True),
('core-split-image-full-v1',['ART_IMAGE_TEST_PAUSE=full'],'plan::lxr::mock_test_lxr_image_roots::mock_test_lxr_image_root_accounting',1,True),
('core-split-atomic-v1',[],'plan::lxr::barrier::atomic_log_tests::mock_test_lxr_atomic_log_contention_and_adjacent_rearm',1,True)]
for name,extra,test,count,exact in tests:
 command=base[:1]+extra+base[1:]+[test,'--']+(['--exact'] if exact else [])+['--test-threads=1','--nocapture']
 r.run(name,command,seconds=600,rust=True)
 if f'{count} passed; 0 failed' not in (O/(name+'.log')).read_text():
  r.failure(name+'-validation','Expected exact test count');raise RuntimeError('test selection')
r.save(O/'core-tests-split-v1.json',{'status':'passed','tests':tests})
