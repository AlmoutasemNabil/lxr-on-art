# Recycled-hole VO metadata fix (staged core v1)

When RC Immix allocation obtains `[start_line, end_line)` from the RC-dead hole selector, this patch clears VO side metadata for exactly that range before zeroing and overwriting payload. It applies only when the selected space is RC-enabled and the `vo_bit` feature is enabled.

The range is returned by `get_next_available_lines` after the allocator has the reusable block and after the selector has applied its conservative straddling/object-reference boundary rules. Reusable-block state prevents another allocator from claiming the same block range. Rechecking every min-object-size granule under `lxr_audit` asserts that any VO-set object start in the chosen range has RC count zero. This guards against silently clearing a live counted identity; a violation aborts before clearing.

For at most the first eight nonempty ranges, the temporary diagnostic emits one concise `LXR_AUDIT` JSON line with range bounds, block start, number of stale VO-set starts, and first address. The VO assertion in `set_vo_bit` is unchanged. No build or runtime test was run.
