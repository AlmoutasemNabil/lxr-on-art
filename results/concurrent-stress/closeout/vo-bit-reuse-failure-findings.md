# VO-bit reuse panic: focused source review

## Observation

`free-debug-fix-v2-pilot-native/stderr.log:3491-3492` records a panic in the concurrent-mark interval after Initial 26 completed and before Final 26: `0x2428070: VO bit already set`. The stack reports `mmtk_post_alloc` / `HostHeap::PostAllocate` for a newly allocated `Node`. MMTk's post-allocation hook calls the selected space's `initialize_object_metadata` (`core-cm-staging/src/plan/mutator_context.rs:257-263`); Immix sets that object's VO bit (`policy/immix/immixspace.rs:211-214`). The assertion is at `util/metadata/vo_bit/mod.rs:77-80`.

## Most likely cause: stale metadata in a recycled RC hole

The staged RC line allocator selects a hole where `RCArray::is_dead` is true (`policy/immix/immixspace.rs:1200-1235`). Once selected, `acquire_recyclable_lines` zeroes the line payload before using it, but does not clear the VO side metadata (`util/alloc/immix_allocator.rs:238-258`). Later `PostAllocate` attempts to set a VO bit that remained from an earlier object at the same address.

There is a matching gap in the current bulk-clear lifecycle. `Block::rc_sweep_mature` clears VO bits on dead lines only when it newly transitions the block into `Reusable` (`policy/immix/block.rs:596-634`). If the block is already `Reusable` or `Reusing`, the `add_as_reusable` transition fails, so newly dead lines receive no bulk clear. `SweepDeadCycles::process_block` skips RC-array addresses with count 0 (`plan/lxr/gc_work/mature_sweeping.rs:64-90`), so never-promoted nursery objects in such a line do not get individual `process_dead_object` clears either. A later allocation can select the now-RC-dead line from the existing reusable block. This chain explains the stale bit without requiring two live objects to have been allocated at the same address.

## Alternative and limit

A duplicate live allocation or a second post-allocation callback is not indicated by the panic alone: it only proves that the address VO bit was already set when `initialize_object_metadata` ran. The log has no earlier per-address allocation/retirement record for `0x2428070`, so it cannot distinguish a stale bit from an overlapping live identity conclusively. The current RC hole selector has conservative handling for straddling/object-reference boundaries (`rc_get_next_available_lines`, lines 1222-1225 and following end adjustment), which reduces but does not independently prove the absence of a live-object overlap.

## Candidate correction point

Clear VO metadata for the exact RC-dead `[start_line, end_line)` returned by `get_next_available_lines` inside `acquire_recyclable_lines`, after the reusable block is exclusively claimed and before payload zeroing/allocation. This is narrower than clearing a whole block and covers holes that became dead after the block's initial `Reusable` transition. It is safe only if the RC-dead range contract excludes live object references, including straddling objects; preserve the selector's conservative boundary rules and do not clear metadata outside that selected range. This is a candidate for validation, not a proven fix. No source was changed and no build/test was run for this review.
