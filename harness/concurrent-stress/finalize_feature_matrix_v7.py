"""Publish a feature-matrix snapshot after the combined correctness audit."""
from pathlib import Path
import json

O = Path(__file__).resolve().parent
D = O / 'feature-matrix-stress-final.json'
assert not D.exists()
audit = json.loads((O / 'campaign-combined-audit-v3/summary.json').read_text())
assert audit['status'] == 'passed_with_documented_validator_correction'
assert audit['records'] == 48000 and audit['clean_passes'] == 26000 and audit['detected_omissions'] == 22000
assert audit['original_harness_failures'] == 2 and audit['collector_correctness_failures'] == 0
assert len(audit['groups']) == 48
assert all(g['completed'] == g['validated_outcomes'] == 1000 for g in audit['groups'].values())
integrity = json.loads((O / 'integrity-v7-final.json').read_text())
assert integrity['status'] == 'passed' and integrity['harness'] == 'harness-candidate-v7'
d = json.loads((O / 'feature-matrix-stress-draft.json').read_text())
d['status'] = 'scoped_phase1_correctness_checkpoint_complete_with_open_semantic_gap'
d['scope'] = 'Phase 1 declared fixture and mutation-control correctness; GAP-REF-001 open; no performance evaluation or production-readiness claim.'
d['artifacts']['seeded_remainder'] = 'seed-remainder-v7-v5-native/summary.json (failed_partial, 8513 runs; second original validator failure retained)'
d['artifacts']['seeded_tail'] = 'seed-tail-v7-v6-native/summary.json (complete, 14107 unused original seeds)'
d['artifacts']['combined_audit'] = 'campaign-combined-audit-v3/summary.json (48000 unique seeds revalidated, two documented validator corrections)'
d['artifacts']['final_integrity'] = 'integrity-v7-final.json'
for x in d['features']:
    name = x['feature']
    if name == 'Bulk seeded stress':
        x['status'] = 'COMPLETE under corrected validator: 48000 unique runs, 1000 per group'
        x['evidence'] += ['campaign-combined-audit-v3/summary.json', 'campaign-combined-audit-v3/records.jsonl']
        x['details'] = ('The first segment stopped at 25380 on a validator log-order false positive; the second stopped at 8513 on an unsupported Java-endpoint quiescence assumption. '
            'Both failed_partial summaries and failed runs remain intact. All 33893 saved outcomes were revalidated under v6, then only the 14107 unused seeds ran. '
            'The offline combined audit confirms 26000 clean passes and 22000 detected omissions across 48 groups, 1000 per group. '
            'No collector correctness failure was observed in these runs; two original harness failures are reported. '
            'This is restricted fixture evidence, not arbitrary concurrent-interleaving coverage.')
    elif name == 'Compiled SATB and Java/JNI weak exposure':
        x['status'] = 'Controlled native tests and 1000 seeds per declared case/mode/profile/omission group validated'
        x['evidence'] += ['campaign-combined-audit-v3/summary.json']
        x['details'] = ('Clean cases retained the exposed target; omission controls showed premature retirement of the exact strongly published target. '
            'All three compiled SATB modes and Java/JNI weak exposure publication modes are included. The marked gate constrains the schedule; '
            'Reference.get itself remains interpreted. One unsupported validator log-order assertion was corrected and disclosed.')
    elif name == 'Nonempty native MMTk sanity traversal':
        x['status'] = 'Validated after every completed Final/Full cycle in the declared clean stress runs'
        x['evidence'] += ['campaign-combined-audit-v3/summary.json', 'campaign-combined-audit-v3/records.jsonl']
        x['details'] = ('Offline replay requires nonempty native-root and object-graph traversal after each completed Final/Full in every clean test. '
            'Intentional omissions may abort inside Final, so selected collection counts are kept separate from completed counts. '
            'Earlier empty-root sanity checks remain recorded as invalidated evidence in the failure ledger.')
    elif name == 'Concurrent tracing backup':
        x['status'] = 'Enabled; cycle/reference groups each validated at1000 seeds per debug/release profile'
        x['evidence'] += ['campaign-combined-audit-v3/summary.json']
        x['details'] = 'Cyclic garbage survives RC-only pauses and its exact watched identities retire in a completed Final without Full. Every completed Final has nonempty sanity evidence. Java endpoint counter reads can precede a later cycle completion; v6 validates their program-order observations against the full native completion timeline.'
    elif name == 'Audit gate scheduling':
        x['evidence'] += ['gate-order-investigation-v1.json', 'validator-v5-order-selfcheck/summary.json']
        x['details'] = ('The worker gate controls the mutation-sensitive sequence. Atomic gate snapshots establish post-unlock parked state; '
            'the parked log can appear after those snapshots because flag publication precedes logging. V5 enforces causal ordering and retains '
            'all required gate, active-mark, white-target, publication, mutation-selection and retirement checks. It does not establish arbitrary interleavings.')
d['not_claimed'] = ['GAP-REF-001 remains open; this does not establish correct RC-only Java reference/finalizer semantics.',
    'No arbitrary-interleaving, full upstream ART/MMTk suite, Android application or production-readiness claim.',
    'No evacuation, parallel-GC-worker, ARM64, bare-metal, CMC comparison or performance result.',
    'Both original native segments remain failed_partial; two original harness failures are reported separately from collector outcomes.',
    'Phase 2 has not started.']
D.write_text(json.dumps(d, indent=2) + '\n')
print(D.name, 'written')
