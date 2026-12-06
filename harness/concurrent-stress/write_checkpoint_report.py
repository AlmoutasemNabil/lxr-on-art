"""Render the checkpoint from frozen evidence, copying log lines verbatim."""
import json
from pathlib import Path

O = Path(__file__).resolve().parent
Q = O.parent/'lxr-rc-audit-k7z4z8bi'

def raw(relative, keep=None, root=O):
    lines = (root/relative).read_text().splitlines()
    if keep is not None:
        lines = [line for line in lines if keep(line)]
    return '```text\n'+'\n'.join(lines)+'\n```\n'

text = '''# LXR Phase 1: RC audit and concurrent tracing checkpoint

The four requested RC audits were completed and reported before enabling concurrent tracing. The restricted concurrent profile now passes the declared suite in actual ART debug and release processes. This is a correctness checkpoint with open gaps, not a performance result or a claim of production readiness. Phase 2 has not started.

The environment is the approved Linux x86_64 container on the Mac: nonmoving LXR, one GC worker, audit instrumentation enabled. The hypothesis and falsifiers were written before execution in [protocol.json](protocol.json). The successful cases support the narrow hypothesis that this profile can run RC plus InitialMark/concurrent work/FinalMark and reclaim a promoted unreachable cycle without Full. They do not establish correctness across arbitrary programs or show a throughput/pause/memory benefit.

## Four requested audits

The immutable [prerequisite audit report](../lxr-rc-audit-k7z4z8bi/REPORT.md) contains the full pause-by-pause logs, mutation failures, restoration hashes and per-test collection counts. Its source/evidence export is [lxr-rc-audit](../../experimental/lxr-rc-audit/README.md). The excerpts below are copied from those logs.

### 1. Deliberately broken barrier and root scan

| Mutation | Failing tests | Controls |
|---|---|---|
| Skip prewrite emission only for a constant-null compiled array store; retain the actual null store | All six RC variants: debug/release × conservative/optimized/inline. Assertion: `cleared target remains allocated`. All stopped at 6 RC, 0 Initial, 0 Final, 0 Full. | All six Full variants passed despite the mutation. Other checkpoint cases passed. |
| Omit GC-mask roots only for the compiled `$noinline$publish` frame; preserve other frames, declaring class, JNI and interpreter roots | All twelve compiled RC/Full variants: debug/release × conservative/optimized/inline × RC/Full. Assertion: `compiled local failed to survive collection or publish exact target`. | Stock controls and other checkpoint cases passed. |

These tests detect the two requested omissions. This is not exhaustive mutation coverage. The complete test names and collection counts are retained in `review-null-mutation.json` and `review-root-mutation.json` in the prerequisite audit. After restoration, all 14 compiled controls passed; all seven native binaries and the ART tree matched the clean pre-mutation checkpoint byte for byte.

Raw prewrite-mutant stderr (selected lines, original order):
'''
text += raw('audit-null-matrix-debug-rc-conservative/stderr.log',
            lambda x: x.startswith('LXR_COLLECTION {"RefCount":6') or 'AssertionError:' in x, Q)
text += '\nRaw root-mutant stderr (selected lines, original order):\n'
text += raw('audit-root-matrix-debug-rc-conservative/stderr.log',
            lambda x: x.startswith('LXR_COLLECTION {"RefCount":38') or 'AssertionError:' in x, Q)
text += '''
### 2. Why five RC pauses were originally used

Five was the old fixture's schedule: two promotion pauses and three drain pauses before checking. It was not a measured reclamation delay. Repeating the original two-pause promotion shows the last edge dropped after pause 2, both decrements processed in pause 3, and both identities retired in pause 3. The later two drain pauses were unnecessary for this pair.

Raw stderr, with unrelated startup lines removed:
'''
text += raw('audit-v2-debug-trace_original_schedule/stderr.log',lambda x: x.startswith(('LXR_AUDIT ','LXR_COLLECTION ')),Q)
text += '''
The demonstrated minimum is one post-drop RC pause. A young acyclic pair can die in its first-ever pause, before any old counted edge exists to decrement. A mature pair in the reduced fixture needs one rooted promotion pause, then one post-drop pause. Coalescing defers accounting until the pause; destruction is not immediate at the store. This is a fixture result, not a universal delay bound.

Identity retirement means the valid-object bit was cleared. For small objects this does not measure exact line reuse, whole-block release or RSS reduction. The separate large-object pair records actual page-allocator release in the first post-drop pause:
'''
text += raw('audit-v2-debug-trace_los/stderr.log',lambda x: 'last_edge_dropped' in x or '"event":"dec_result"' in x or '"event":"allocator_release"' in x,Q)
text += '''
The 36,864-byte releases are allocator releases, not evidence of pages returned to the OS.

### 3. What triggered the pauses

All ten prerequisite diagnostics log the winning trigger as `allocation_policy_poll`, selected kind `RefCount`, `user=false`, and no Initial/Final/Full. Their pressure helper allocates until a counter changes; it does not call a collection API. The trigger rows in the pause log above are raw evidence. The earlier checkpoint did not log trigger reasons; these reruns establish them. Explicit Full controls instead log `explicit_user_request` with `user=true`.

The current concurrent build also passed all ten diagnostics. [final-test-collection-counts.json](final-test-collection-counts.json) retains the trigger and selected-kind rows for every declared final-suite log. Stock controls and early rejection tests with no LXR collection log are explicitly labeled as such.

### 4. References/finalizers with RC and no tracing

`GAP-REF-001` remains OPEN. Surviving reference holders conservatively count their referents during RC-only execution. Weak/soft referents can remain accessible indefinitely under that policy. Phantom.get remains null by API even while its referent is retained. RC does not newly clear/enqueue these references or discover unreachable finalizable objects. The registered FinalizerReference list roots its holders. Explicit clear/enqueue, death of ordinary unrooted holders and delivery of previously queued items can still occur.

Raw current-build stdout, after six RC pauses and no Initial/Final/Full:
'''
text += raw('cm-diagnostic-v5-debug-reference_gap/stdout.jsonl',lambda x:'open_reference_gap' in x or 'reference-gap-observed' in x)
text += '''
This test's passing status means it reproduced the documented gap. It is not a passing reference-semantics test. The plan is a zero-count retention fixpoint with ART's soft → weak → finalizer → phantom ordering, late retention before freeing and recursive decrements. Required coverage includes soft memory pressure, explicit clearing, unrooted holders, resurrection/exactly-once finalization, phantom ordering, queues, JNI weak references and cycles. FinalMark processing added below does not close the RC-only gap.

## Concurrent tracing result

The cycle fixture first promotes a rooted cycle, drops its last root, verifies survival through two RC pauses, then allocates until normal policy selects InitialMark and FinalMark. Primitive audit addresses do not keep the cycle rooted. A sticky first-identity retirement bit prevents address reuse from creating a false result; the endpoint also checks the exact valid-object bits.

Debug stdout, copied in full:
'''
text += raw('cm-cycle-debug-v5-native/stdout.jsonl')
text += '''
Counts are `[RefCount, Initial, Final, Full]`. The release fixture produced the same counts and reclamation result. All six winning triggers in each cycle run are allocation-policy polls, with user=false. No Full collection ran.

This is actual concurrent progress, not just selection of a concurrent phase: a nonempty trace packet executes while the mutator heartbeat increases inside the same worker shared-heap scope. Debug stderr contains 11 such nonempty overlaps. One raw contiguous example:
'''
text += raw('cm-cycle-debug-v5-native/stderr.log',lambda x:'"scope_id":1,' in x or '"packet":1,' in x)
text += '\nRaw FinalMark retirement and completed counts (selected stderr lines):\n'
text += raw('cm-cycle-debug-v5-native/stderr.log',lambda x:'"kind":"FinalMark"' in x or 'identity_retired' in x or x=='LXR_COLLECTION {"RefCount":4,"Initial":1,"Final":1,"Full":0}')
text += '''
The cycle/reference fixtures run interpreted. The existing restricted compiled RC/Full controls pass with these binaries, but this is not a targeted proof of compiled stores overlapping concurrent tracing.

## Reference processing at tracing completion

Debug and release reference fixtures pass. In each run, a natural, nonemergency FinalMark clears/enqueues a weak and ordinary phantom reference while retaining the soft reference. Later explicit Full controls verify finalization and the phantom reference to the finalizable object. The finalizer runs exactly once and reads its child's constructor-assigned guard; the field load is checked in bytecode, not a constant folded assertion.

Raw debug stdout:
'''
text += raw('cm-reference-debug-v2-native/stdout.jsonl')
text += '''
Queue bits are 1=weak, 2=ordinary phantom, 4=phantom to the finalizable target, 8=soft. `child_seen=20903` is the expected guard. Two Full controls were observed; this does not establish a minimum of two collections because asynchronous queue delivery can cause an extra control. No Full preceded the first-Final endpoint.

The reference run labels are `*-v2-native`, but they use immutable **fixture artifact v3** through `run_cm_references_v3.py`, with `validate_reference_v2.py`. This naming distinction is retained in the receipts.

## Implemented changes and scope

Native snapshots now distinguish true strong edges from temporarily counted reference/system-weak edges, preventing the latter from becoming tracing roots. Snapshot publication and owner death feed the correct concurrent or stopped work queue; late FinalMark strong work participates in closure. Permanent-image roots use the same distinction.

The ART collector worker enters shared heap access for each concurrent packet and leaves it before requesting a stop. Reference slots use atomic access. Java weak reads and JNI weak decoding route mutator exposure through LXR keepalive; collector bookkeeping reads are separately restricted to the actual stopped GC worker under ART's exclusive lock. FinalMark invokes reference processing and discovers live marked reference holders, including ones born during marking.

The targeted native test that exposes a weak target into an already scanned owner during concurrent tracing is **not implemented**. `CM-DESIGN-002` remains open as coverage debt despite the hooks and ordinary reference fixtures. [weak-exposure-test-design.json](weak-exposure-test-design.json) specifies ordering proof, Java/JNI variants and separate hook-bypass mutations. App images, custom weak holders and JIT weak literals are outside this validated profile.

## Validation and failures

Final candidate: 38 existing positive native processes; 7 expected rejection processes; 4 new native concurrent processes (cycle and references × debug/release); 10 diagnostics, of which 2 reproduce the known gap. Separately, the final core selected-test runs execute 12 tests; Rust runs 20 contract tests, 55 concurrent binding tests and 1 stopped-profile gate test. These are counts of declared executions, not a claim that all upstream ART/MMTk tests ran. [compatibility-cm-v5.json](compatibility-cm-v5.json) and [final-source-integrity.json](final-source-integrity.json) verify the exact final candidate and all seven unchanged native artifacts.

The append-only [failure ledger](failures.jsonl) retains all failures and scoped resolution entries. [failure-resolution-final.json](failure-resolution-final.json) classifies every earlier row by index, including the duplicated historical ID aliases. The detailed ledger includes early compile/type errors, mock lifecycle races and command/harness errors; they are not silently replaced by passing reruns.

Material native failures and fixes:

| Attempt | Observed failure | Resolution and evidence |
|---|---|---|
| Cycle debug v1 | Startup image gate still required stopped-only configuration; ART aborted before Java | Restricted nonmoving concurrent image gate plus startup/image-cycle tests; final v5 native cases pass |
| Cycle debug v2 | After real concurrent packets, binding accepted only Full for reference processing and aborted at FinalMark | FinalMark allowed only in concurrent profile; stopped profile rejection retained; 55 binding + 1 stopped gate tests |
| Cycle debug v3 | Collector's weak JNI bookkeeping incorrectly required a mutator object | Separate guarded stopped-GC-worker path; mutator keepalive path preserved; final native cycle/reference cases pass |
| Cycle debug v4 and its diagnostic | Reclamation observer did not record mature-cycle retirement; Java assertion failed | Diagnostic showed both valid-object bits already false. Core v15 adds the missing audit event after actual retirement; original strict validator passes, no collector decision changed |
| Reference debug v1 | Preflight found validator bytes changed after its manifest; ART did not start | Original mismatch retained; new immutable fixture v3 hashes actual validator and input bytes |
| Reference artifact v2 | Exact DEX match failed after using a different D8 version | Original D8 rebuilt artifact v3 with matching class/DEX hashes; failed v2 retained; no runtime pass claimed from it |

An earlier `core-cm-atomic-v3` exit-zero selected **zero tests**; that pass claim was retracted. The final atomic test runs in its actual stopped feature profile and selects one test. The final core total of 12 excludes the zero-selection attempt. Interrupted jobs and the expected Ninja help exit are also explicitly classified.

## Features still disabled or constrained

'''
text += '| Feature | State / reason |\n|---|---|\n'
for row in json.loads((O/'feature-matrix-concurrent.json').read_text())['features']:
    text += '| '+row['feature']+' | '+row['status']+' |\n'
text += '''
Evacuation and parallel workers are **required before performance evaluation**, or any result must explicitly describe handicapped LXR. FinalMark currently scans all allocated Immix/LOS/permanent-image objects to discover reference holders: this is additional O(all allocated objects) stopped work and must be optimized or disclosed. No timings here can answer whether LXR beats production ART CMC.

## Provenance and next boundary

The frozen ART tree is `8869db5bd8f4aa16a97cc0be1b993cc663e44372`; core is v15, Rust receipt v7 and native manifest v4. The Rust archive SHA-256 is `e4a940600e2b867de6a3ede2795591fb4949f4a5cd6467b0947387b71ee4ae86`. [build-receipt-cm-v5.json](build-receipt-cm-v5.json) records all seven binary hashes. Source manifests were verified after the suite, and preserved native binaries remain at the locations in `preserved-cm-v5.json`.

The local export contains source, fixtures, raw logs, scripts, receipts and manifests; native binaries and large Cargo caches stay on their existing volumes. It is a delta over the prerequisite audit/AOSP checkout, not a self-contained Android distribution. Nothing has been uploaded or proposed upstream. Work stops here for the requested Phase 1 report; CMC, bare-metal execution, ARM64, realistic compiled allocation workloads and performance evaluation remain future phases.
'''
(O/'REPORT.md').write_text(text)
print('Wrote REPORT.md:', len(text.encode()), 'bytes')
