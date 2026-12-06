# Tracing-time retention of system weak values

At RC and Initial pauses, RefreshSystemWeaks temporarily counts system weak values. Final/Full replaces that snapshot with an empty set and defers its decrements until after reference closure. The original terminal SystemWeakVisitor preserved marked values without renewing their counts. Marked-only, weak-only floating values could therefore be retired by those decrements while a native weak table still published their addresses.

The v2 native patch extends the v1 Java referent correction. After all Java reference queues drain, an identity visitor walks Runtime::SweepSystemWeaks and ThreadList::SweepInterpreterCaches. It calls the existing late Retain callback only for nonnull, already-marked values; it returns every original value, including white values. This pass does not clear weak tables or mark white referents. One additional true reference-processing round allows the balanced current-epoch lease/accounting to drain. The following false round performs no retention or strong writes, preserving the Rust terminal-round contract. The existing terminal SweepWeaks then clears white values and cleans class loaders.

LateTracer deduplicates leases, accounts a real increment, and adds the corresponding current-root entry for the next epoch's decrement. Immix and RC-enabled LOS only enqueue a mark scan on an unmarked-to-marked transition. Therefore this already-marked pass does not discover new Java references after the Java queues are stable. Empty-queue assertions remain in the terminal phase.

No Rust ABI, collector binary, RC-time reference processor, or scheduling gate was changed. The implementation remains nonmoving and uses one GC worker. The extra tracing-time weak-table walk is a cost to disclose before any performance evaluation; these runs measure correctness only.

Artifacts: `retained-reference-fix-v2.patch` is cumulative against the accepted ART source; `native-fix-v2-receipt.json` identifies the new native binaries after build. Original v1 and accepted binaries and logs remain intact.
