# JIT native-root owner lifecycle additions

Implemented only in cloned runtime/jit/jit_code_cache.cc/.h. Patch: jit-native-root-owner-lifecycle.patch. Combined five-file coverage patch: native-coverage-combined.patch. No build or runtime executed.

Publication resolves the actual holding Class before acquiring either JIT lock. Ordinary methods use their declaring Class; copied methods require ClassLinker::GetHoldingClassOfCopiedMethod, which scans class tables and must not run under JIT locks. A temporary compilation stack handle protects that owner until successful publication. Persistent owner identity is stored only as a nonmoving raw Class pointer in a MMTk-only map protected by jit_mutator_lock; the map is not visited as roots and adds no persistent strong GC roots. MethodType native-root installation now dirties the actual holding owner rather than assuming declaring Class equals holder.

Removal paths notify while owner/method metadata is valid and before freeing or erasing the associated root-table records:

- RemoveMethodsIn: class-loader-unload path, notify before reverse-map erase; cache entry erased alongside it. The preexisting code contract requires method metadata removal before Class reclamation.
- RemoveMethodLocked: notify/cache erase before root-table/code memory is freed; then remove all method/reverse entries.
- RemoveUnmarkedCode: notify before removing each code pointer from the reverse-map vector; retain the cached owner while any root-table code remains; erase cache when the last reverse entry disappears.

A removal with a reverse-map root table but no cached owner CHECK-fails. No class-linker lookup occurs in these removal paths, avoiding their existing class-linker/JIT lock inversion risk. Notifications require no CurrentMutator; root's dirty-owner implementation must accept collector-native cleanup under exclusive mutator access as well as ordinary mutator shared access, as agreed. Removal during Final can be reconciled on next RC if the owner survives.

Lifecycle exclusions/cleanup:

- Commit's recoverable return-false paths all precede cache publication, so no failure entry is left behind. Publication follows successful code/data commitment and dependency validation; no recoverable failure remains after insertion.
- MoveObsoleteMethod is fail-closed for an active MMTk heap before moving any metadata keys. Public redefine/retransform is already rejected; stock paths remain unchanged.
- PostForkChildAction is fail-closed for an active MMTk heap before task mutation/region-reset. This enforces the experiment's existing unsupported managed-fork/zygote scope and prevents an owner cache from silently surviving region reset. Stock paths have no populated MMTk cache and retain their behavior.
- There is no other live reverse-map clear or region-reset path in this pinned file. At shutdown JitCodeCache and its owner-map members are destroyed after JIT/thread quiescence and before class-linker/heap destruction (runtime.cc shutdown ordering). Raw pointer values are discarded without dereferencing owners or invoking a collector during teardown.

Static source checks confirm all three reverse-map erasures have notifications/cache cleanup, holder lookup precedes JIT locks, and all recoverable publication failures precede cache insertion. These checks do not replace compilation or native correctness tests. Recompile all affected header dependents through Soong, not only jit_code_cache.cc, because jit_code_cache.h has a MMTk-only layout addition. Also compile the modified JVMTI modules with the headless define, as noted in JVMTI-RESTRICTION-AND-PUBLICATION.md.
