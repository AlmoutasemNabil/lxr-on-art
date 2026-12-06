# Concurrent diagnostic logging correction

The first release pilot with the allocator fix ran for the requested duration and printed fixture_result=passed, but its run is FAILED: the raw log is malformed. At stderr line3839, a new eprintln diagnostic was interrupted mid-line by LXR_CONCURRENT output. The unchanged checker correctly rejected it with JSONDecodeError. This run does not establish complete cycle/sanity evidence.

Core reuse v2 changes only emission of the temporary stale-range diagnostic to the existing fixed-buffer Line.emit path, which emits one complete record with one write. The allocator correction and set_vo_bit assertion are unchanged; the checker is unchanged. Both collector profiles will be rebuilt and the pilots rerun. No failed log will be repaired or reclassified as a clean run.
