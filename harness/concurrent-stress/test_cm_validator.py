"""Synthetic parser checks only; these are NOT collector execution evidence."""
import copy
import json
from pathlib import Path
import runner as r
from validate_cm_cycle import validate

D = r.O/'validator-selftest-v2'
D.mkdir()
stdout = [
    {'event': 'cycle_start', 'counts': [0, 0, 0, 0]},
    {'event': 'cycle_promoted', 'counts': [1, 0, 0, 0]},
    {'event': 'cycle_survived_rc', 'counts': [3, 0, 0, 0]},
    {'event': 'cycle_final_endpoint', 'counts': [3, 1, 1, 0], 'first_state': 3, 'second_state': 3},
    {'event': 'fixture_result', 'case': 'cycle', 'status': 'passed'}]
events = [('LXR_AUDIT ', {'event': 'watch_registered', 'pause': 0,
                        'watch': watch, 'address': 8192 + watch * 16}) for watch in (0, 1)]
for pause, kind in enumerate(['RefCount']*3 + ['InitialMark', 'FinalMark'], 1):
    events += [('LXR_AUDIT ', {'event': 'trigger', 'pause': pause,
                'reason': 'concurrent_closing_worker' if pause == 5 else 'allocation_policy_poll'}),
               ('LXR_AUDIT ', {'event': 'pause_selected', 'pause': pause,
                'kind': kind, 'user': False})]
    if pause == 5:
        events += [('LXR_AUDIT ', {'event': 'identity_retired', 'pause': 5,
                    'watch': watch, 'first_at_address': True}) for watch in (0, 1)]
    events += [('LXR_COLLECTION ', dict(zip(('RefCount', 'Initial', 'Final', 'Full'),
                (min(pause, 3), int(pause >= 4), int(pause == 5), 0))))]
    if pause == 1:
        events += [('LXR_AUDIT ', {'event': 'last_edge_dropped', 'pause': 1})]
    if pause == 4:
        # An empty/no-overlap packet is legitimate; another packet must prove overlap.
        for scope, scanned, finish in ((1, 0, 0), (2, 10, 5)):
            base = {'scope_id': scope, 'initial_completed': 1, 'final_completed': 0}
            events += [('LXR_CONCURRENT begin ', dict(base, mutator_progress=0)),
                       ('LXR_AUDIT ', {'event': 'concurrent_packet', 'pause': 4,
                        'packet': scope, 'mutators_running': True, 'scanned': scanned}),
                       ('LXR_CONCURRENT end ', dict(base, mutator_progress=finish))]

cases = [('valid_with_empty_packet', None, True), ('no_overlap', 'overlap', False),
         ('retired_in_rc', 'early_retirement', False), ('explicit_initial', 'user', False),
         ('unbalanced_scope', 'scope', False), ('no_rc_promotion', 'promotion', False)]
results = []
for name, mutation, expected in cases:
    out, trace = copy.deepcopy(stdout), copy.deepcopy(events)
    if mutation == 'overlap':
        for prefix, row in trace:
            if prefix == 'LXR_CONCURRENT end ': row['mutator_progress'] = 0
    elif mutation == 'early_retirement':
        for _, row in trace:
            if row.get('event') == 'identity_retired': row['pause'] = 2
    elif mutation == 'user':
        for _, row in trace:
            if row.get('event') == 'pause_selected' and row['kind'] == 'InitialMark': row['user'] = True
    elif mutation == 'scope':
        trace = [(prefix, row) for prefix, row in trace
                 if not (prefix == 'LXR_CONCURRENT end ' and row['scope_id'] == 1)]
    elif mutation == 'promotion': out[1]['counts'][0] = 0
    folder = D/name; folder.mkdir()
    (folder/'stdout.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in out))
    (folder/'stderr.log').write_text(''.join(prefix+json.dumps(row)+'\n' for prefix, row in trace))
    try:
        validate(folder); accepted, error = True, None
    except AssertionError as failure:
        accepted, error = False, str(failure)
    results.append({'case': name, 'accepted': accepted, 'expected_accept': expected, 'reason': error})
    if accepted != expected:
        r.failure('validator-selftest-v2-' + name, 'Synthetic validator outcome differs from expectation')
        raise AssertionError(name)
r.save(D/'results.json', {'synthetic_only': True, 'status': 'passed', 'cases': results})
print('6 SYNTHETIC VALIDATOR CHECKS PASSED; NOT GC EVIDENCE')
