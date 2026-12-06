"""Validate real cycle retirement and overlapping worker/mutator progress."""
import json
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


def validate(directory, require_sanity=True):
    directory = Path(directory)
    output = [json.loads(line) for line in (directory / 'stdout.jsonl').read_text().splitlines()
              if line.strip()]
    audit, collections, scopes = [], [], {}
    for line_no, line in enumerate((directory / 'stderr.log').read_text().splitlines()):
        if line.startswith('LXR_AUDIT '):
            audit.append((line_no, json.loads(line[len('LXR_AUDIT '):])))
        elif line.startswith('LXR_COLLECTION '):
            collections.append((line_no, json.loads(line[len('LXR_COLLECTION '):])))
        elif line.startswith('LXR_CONCURRENT '):
            phase, payload = line[len('LXR_CONCURRENT '):].split(' ', 1)
            row = json.loads(payload)
            require(phase in ('begin', 'end'), 'unknown concurrent scope event')
            pair = scopes.setdefault(row['scope_id'], {})
            require(phase not in pair, 'duplicate scope event')
            pair[phase] = (line_no, row)

    def event(name):
        found = [row for row in output if row.get('event') == name]
        require(len(found) == 1, 'missing or repeated fixture event: ' + name)
        return found[0]

    require(event('fixture_result') == {'event': 'fixture_result', 'case': 'cycle',
                                      'status': 'passed'}, 'fixture did not pass')
    start = event('cycle_start')['counts']
    promoted = event('cycle_promoted')['counts']
    survived = event('cycle_survived_rc')['counts']
    diagnostic = event('cycle_final_diagnostic')['counts']
    endpoint = event('cycle_final_endpoint')
    end = endpoint['counts']
    require(start == [0, 0, 0, 0], 'collection before fresh-process setup')
    require(promoted[0] >= 1 and promoted[1:] == [0, 0, 0], 'no rooted RC promotion')
    require(survived[0] >= promoted[0] + 2 and survived[1:] == [0, 0, 0],
            'unreachable mature cycle did not survive two RC-only pauses')
    require(end[0] >= survived[0] and end[1] >= 1 and end[2] >= 1 and end[3] == 0,
            'Java endpoint lacks a completed tracing cycle or observed Full')
    require(endpoint['first_state'] & 3 == 3 and endpoint['second_state'] & 3 == 3,
            'watched first identities were not retired')
    require(collections, 'no completed-kind log')
    kinds = ('RefCount', 'Initial', 'Final', 'Full')
    native_timeline = [(0, 0, 0, 0)]
    triggers = [(line, row) for line, row in audit if row.get('event') == 'trigger']
    selections = [(line, row) for line, row in audit if row.get('event') == 'pause_selected']
    require(len(triggers) == len(selections) == len(collections),
            'trigger/selection/completion count mismatch')
    selected = {}
    trigger_by_pause = {}
    completed_by_pause = {}
    kind_index = {'RefCount': 0, 'InitialMark': 1, 'FinalMark': 2}
    previous_done_line = -1
    for pause, ((trigger_line, trigger), (select_line, selection),
                (done_line, completed)) in enumerate(zip(triggers, selections, collections), 1):
        require(trigger['pause'] == selection['pause'] == pause and
                previous_done_line < trigger_line < select_line < done_line,
                'missing/duplicate pause id or overlapping native pause order')
        kind = selection['kind']
        require(kind in kind_index and selection['user'] is False and
                selection['emergency'] is False, 'explicit, emergency or Full pause')
        reasons = ('allocation_policy_poll', 'concurrent_closing_worker') if kind == 'FinalMark' \
            else ('allocation_policy_poll',)
        require(trigger['reason'] in reasons, 'unexpected winning trigger')
        previous = native_timeline[-1]
        expected = list(previous)
        expected[kind_index[kind]] += 1
        current = tuple(completed[name] for name in kinds)
        require(all(type(value) is int and value >= 0 for value in current) and
                current == tuple(expected), 'selected pause lacks exact completion increment')
        require(0 <= current[1] - current[2] <= 1,
                'native tracing cycles are incomplete or out of order')
        native_timeline.append(current)
        trigger_by_pause[pause] = trigger
        selected[pause] = selection
        completed_by_pause[pause] = done_line
        previous_done_line = done_line
    terminal = native_timeline[-1]
    require(terminal[1] == terminal[2] >= 1 and terminal[3] == 0,
            'native tracing did not end with balanced completed cycles and no Full')

    # counts() concatenates a String from four independent JNI Acquire counter
    # reads in RC, Initial, Final, Full order. Java events are ordered with one
    # another, but stdout has no total order with native stderr. Greedily embed
    # each component read in the monotone native completion timeline.
    cursor = 0
    witnesses = {}
    for name, vector in (('cycle_start', start), ('cycle_promoted', promoted),
                         ('cycle_survived_rc', survived),
                         ('cycle_final_diagnostic', diagnostic),
                         ('cycle_final_endpoint', end)):
        require(len(vector) == 4 and all(type(value) is int and value >= 0 for value in vector),
                'invalid Java completed-counter vector')
        places = []
        for component, value in enumerate(vector):
            while cursor < len(native_timeline) and native_timeline[cursor][component] != value:
                cursor += 1
            require(cursor < len(native_timeline),
                    'Java ordered counter reads cannot match native completion timeline')
            places.append(cursor)
        witnesses[name] = places

    if require_sanity:
        for pause, selection in selected.items():
            if selection['kind'] != 'FinalMark':
                continue
            select_line = selections[pause - 1][0]
            done_line = completed_by_pause[pause]
            sanity = [(line, row) for line, row in audit
                      if row.get('pause') == pause and
                      row.get('event', '').startswith('sanity_traversal_')]
            require([row['event'] for _, row in sanity] ==
                    ['sanity_traversal_begin', 'sanity_traversal_scanned',
                     'sanity_traversal_completed'] and
                    select_line < sanity[0][0] < sanity[1][0] < sanity[2][0] < done_line,
                    'missing genuine completed Final sanity traversal')
            metrics = sanity[1][1]
            require(all(type(metrics.get(name)) is int and metrics[name] >= 0
                        for name in ('root_slots', 'root_nodes', 'visited_objects', 'native_edges'))
                    and metrics['root_slots'] + metrics['root_nodes'] > 0
                    and metrics['visited_objects'] > 0,
                    'empty Final sanity traversal')

    drops = [(line, row) for line, row in audit if row.get('event') == 'last_edge_dropped']
    watched = [row for _, row in audit if row.get('event') == 'watch_registered']
    require(len(watched) == 2 and {row['watch'] for row in watched} == {0, 1}
            and len({row['address'] for row in watched}) == 2
            and all(row['pause'] == 0 and row['address'] > 0 for row in watched),
            'missing or invalid fresh-process watch registration')
    watched_address = {row['watch']: row['address'] for row in watched}
    require(len(drops) == 1 and drops[0][1]['pause'] == promoted[0],
            'last edge was not dropped after rooted promotion')
    retired = [(line, row) for line, row in audit
               if row.get('event') in ('identity_retired', 'identity_bulk_cleared')
               and row.get('first_at_address') is True]
    require(len(retired) == 2 and {row['watch'] for _, row in retired} == {0, 1},
            'missing or duplicate first retirement for watched cycle')
    for line, row in retired:
        pause = row['pause']
        require(row['address'] == watched_address[row['watch']] and
                line > drops[0][0] and pause > survived[0] and
                pause in selected and selected[pause]['kind'] == 'FinalMark' and
                selections[pause - 1][0] < line < completed_by_pause[pause] and
                native_timeline[pause][2] <= end[2],
                'watched cyclic identity retired before FinalMark')

    overlaps = []
    packet_ids = set()
    for scope_id, pair in scopes.items():
        require(set(pair) == {'begin', 'end'}, 'unbalanced native shared-lock scope')
        begin_line, begin = pair['begin']
        end_line, finish = pair['end']
        require(begin_line < end_line, 'reversed native scope')
        require(finish['mutator_progress'] >= begin['mutator_progress'], 'heartbeat went backwards')
        nested = [row for line, row in audit if begin_line < line < end_line
                  and row.get('event') == 'concurrent_packet']
        require(len(nested) == 1, 'scope does not bracket exactly one core trace packet')
        packet = nested[0]
        require(packet['packet'] not in packet_ids, 'repeated packet sequence')
        packet_ids.add(packet['packet'])
        if (packet['mutators_running'] and packet['scanned'] > 0
                and finish['mutator_progress'] > begin['mutator_progress']
                and begin['initial_completed'] == finish['initial_completed']
                and begin['final_completed'] == finish['final_completed']
                and begin['initial_completed'] == begin['final_completed'] + 1):
            overlaps.append({'scope_id': scope_id, 'begin': begin, 'packet': packet, 'end': finish})
    require(overlaps, 'no real scanning packet overlapped mutator progress')
    result = {'status': 'passed', 'collection_counts': end, 'promotion': promoted,
            'rc_only_survival': survived, 'first_retirements': [row for _, row in retired],
            'winning_triggers': list(trigger_by_pause.values()), 'concurrent_overlaps': overlaps}
    if tuple(end) != terminal:
        result['endpoint_timeline'] = {'java_endpoint': end, 'native_terminal': list(terminal),
                                       'ordered_read_positions': witnesses}
    return result
