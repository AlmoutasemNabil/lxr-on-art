"""Validate real cycle retirement and overlapping worker/mutator progress."""
import json
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


def validate(directory):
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
    endpoint = event('cycle_final_endpoint')
    end = endpoint['counts']
    require(start == [0, 0, 0, 0], 'collection before fresh-process setup')
    require(promoted[0] >= 1 and promoted[1:] == [0, 0, 0], 'no rooted RC promotion')
    require(survived[0] >= promoted[0] + 2 and survived[1:] == [0, 0, 0],
            'unreachable mature cycle did not survive two RC-only pauses')
    require(end[0] >= survived[0] and end[1] >= 1 and end[2] == end[1] and end[3] == 0,
            'missing completed Initial/Final pair or Full fallback')
    require(endpoint['first_state'] & 3 == 3 and endpoint['second_state'] & 3 == 3,
            'watched first identities were not retired')
    require(collections, 'no completed-kind log')
    require([collections[-1][1][kind] for kind in ('RefCount', 'Initial', 'Final', 'Full')] == end,
            'native and Java final collection counts differ')
    require(all(row['Full'] == 0 for _, row in collections), 'Full appeared in native log')

    triggers = {row['pause']: row for _, row in audit if row.get('event') == 'trigger'}
    selected = {row['pause']: row for _, row in audit if row.get('event') == 'pause_selected'}
    require(len(triggers) == len(selected) == sum(end), 'trigger/selection/completion count mismatch')
    require(set(triggers) == set(selected) == set(range(1, sum(end) + 1)), 'missing pause id')
    for pause, selection in selected.items():
        require(selection['user'] is False and selection['kind'] != 'Full',
                'explicit request or Full fallback')
        expected = ('allocation_policy_poll',) if selection['kind'] in ('RefCount', 'InitialMark') \
            else ('allocation_policy_poll', 'concurrent_closing_worker')
        require(triggers[pause]['reason'] in expected, 'unexpected winning trigger')

    drops = [(line, row) for line, row in audit if row.get('event') == 'last_edge_dropped']
    watched = [row for _, row in audit if row.get('event') == 'watch_registered']
    require(len(watched) == 2 and {row['watch'] for row in watched} == {0, 1}
            and len({row['address'] for row in watched}) == 2
            and all(row['pause'] == 0 and row['address'] > 0 for row in watched),
            'missing or invalid fresh-process watch registration')
    require(len(drops) == 1 and drops[0][1]['pause'] == promoted[0],
            'last edge was not dropped after rooted promotion')
    retired = [(line, row) for line, row in audit
               if row.get('event') in ('identity_retired', 'identity_bulk_cleared')
               and row.get('first_at_address') is True]
    require({row['watch'] for _, row in retired} == {0, 1}, 'missing retirement for watched cycle')
    for line, row in retired:
        require(line > drops[0][0] and selected[row['pause']]['kind'] == 'FinalMark',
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
    return {'status': 'passed', 'collection_counts': end, 'promotion': promoted,
            'rc_only_survival': survived, 'first_retirements': [row for _, row in retired],
            'winning_triggers': list(triggers.values()), 'concurrent_overlaps': overlaps}
