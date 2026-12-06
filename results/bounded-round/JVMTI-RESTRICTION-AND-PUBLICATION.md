# Native-owner publication coverage and explicit JVMTI restriction

Only the cloned ART tree <AOSP_ROOT>/out/lxr-bounded-round-20261123/art was edited. Patch: native-publication-jvmti-restriction.patch. No build or runtime was started. Root owns dirty-set/barrier/upcall/header implementation; those files were not edited here.

Implemented coverage:

- ClassLinker::AddImageSpace now calls WriteBarrier::ForEveryFieldWrite(class_loader.Get()) after bulk OAT-root and class-set publication. The call is restricted to MMTK_ART_HEADLESS_HOST_TRIAL builds with mmtk::HasHostHeap() and a nonnull ClassLoader. Boot-loader null-owner root scanning remains unchanged. Stock collector execution remains unchanged.
- ClassLinker::LinkClass temporary-class retirement clears the old method/field pointers. It now notifies the old Class owner immediately after both clears, before checking CopyOf allocation failure. FixupTemporaryDeclaringClass already marks the replacement owner; that alone did not remove the old snapshot. This closes stale outgoing-edge retention on ordinary live class-linking paths, including failure paths; the omission was not a demonstrated premature-reclamation bug.

Unsupported feature, enforced before mutation:

The restricted MMTk host trial rejects JVMTI class redefinition and retransformation, including ART structural redefinition. Redefiner::RedefineClassesGeneric (both normal/structural entry paths), Redefiner::RedefineClassesDirect (internal direct path), and Transformer::RetransformClasses return ERR(NOT_AVAILABLE), the standard JVMTI_ERROR_NOT_AVAILABLE, when MMTK_ART_HEADLESS_HOST_TRIAL is compiled and mmtk::HasHostHeap() is true. Guards precede class-definition buffers, load hooks, redefinition setup, obsolete metadata mutation and replacement. Non-MMTk builds and stock collectors retain the original paths. This does not reject ordinary initial class loading, unrelated JVMTI operations, JIT compilation, or the restricted compiled Phase 1 controls.

Rationale: Class::VisitNativeRoots reaches ClassExt obsolete-method pointers and their ArtMethod/ArtField roots. ClassExt field changes, primitive PointerArray updates, and post-replacement declaring-class restoration do not reliably dirty the actual owning Class. Rejecting the unsupported transformation paths is explicit and fail-closed rather than silently assuming ordinary object prewrites cover those aliases.

Build review requirement: compile the modified libopenjdkjvmti/libopenjdkjvmtid modules as well as libart/libartd, and verify MMTK_ART_HEADLESS_HOST_TRIAL is present in the candidate JVMTI compilation flags. These guards intentionally use the existing headless compile/runtime guards. No compile/link/runtime claim has been made yet.

Remaining bounded review findings:

- Normal ClassLinker class insertion/update/strong-root insertion and quick BSS-root stores already notify their ClassLoader. Method-array updates and temporary declaring-root fixup already mark the owning Class. DexCache public String/Type/MethodType/CallSite installation paths mark DexCache. These are covered through the root-owned whole-object adapter.
- Raw setters remain low-level APIs: ArtMethod/ArtField declaring roots, ArtMethod::CopyFrom, Class pointer-array setters. Their ordinary class-linking callers publish under enclosing owner barriers; transformation aliases are rejected above. Future callers must preserve that owner-publication contract.
- JIT MethodType-root owner publication/removal coverage was subsequently implemented in cloned jit_code_cache.cc/.h; see JIT-NATIVE-ROOT-LIFECYCLE.md and its targeted patch. No conservative Class rescan fallback is used.
- DexCache AOT-only clear helpers and runtime-image-copy ResetNativeArrays are not demonstrated ordinary live headless mutation gaps.
- Root-owned initialization, Reference referent dirty marking, post-Final/Full Reference lease restoration, tracing-boundary refresh, and image/system-root scanning remain necessary. This patch does not replace those phase obligations.

Static source checks confirm early guards precede mutation setup and the old-owner notification precedes the allocation-failure return. Root reviews the full diff before build. No additional validator layer was introduced.
