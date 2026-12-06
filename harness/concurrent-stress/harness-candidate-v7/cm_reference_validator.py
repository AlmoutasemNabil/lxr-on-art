"""Validate one real FinalMark reference cycle using native order and Java counts.

Usage: python3 validate_reference_v2.py STDOUT_JSONL STDERR_LOG
This deliberately does not order independent stdout/stderr streams by timestamps.
"""
import json
import sys
from pathlib import Path

KINDS = ("RefCount", "Initial", "Final", "Full")
JAVA_KINDS = ("rc", "initial", "final", "full")


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


def vector(row, keys):
    result = tuple(row[key] for key in keys)
    require(all(type(value) is int and value >= 0 for value in result), "invalid count vector")
    return result


def validate(stdout_path, stderr_path):
    output = [json.loads(line) for line in Path(stdout_path).read_text().splitlines()
              if line.startswith("{")]
    raw = []
    for line_no, line in enumerate(Path(stderr_path).read_text().splitlines()):
        for prefix in ("LXR_AUDIT ", "LXR_COLLECTION ", "LXR_CONCURRENT "):
            if line.startswith(prefix):
                suffix = line[len(prefix):]
                if prefix == "LXR_CONCURRENT ":
                    phase, suffix = suffix.split(" ", 1)
                    require(phase in ("begin", "end"), "unknown scope phase")
                else:
                    phase = None
                raw.append((line_no, prefix.strip(), phase, json.loads(suffix)))
                break

    def one_event(name):
        matches = [row for row in output if row.get("event") == name]
        require(len(matches) == 1, "missing or duplicate Java event: " + name)
        return matches[0]

    start = one_event("references_startup")
    first = one_event("references_first_final")
    full = one_event("references_full_control")
    require(one_event("fixture_result") == {"event": "fixture_result", "case": "references",
                                             "status": "passed"}, "fixture did not pass")
    start_counts, first_counts, full_counts = (
        vector(row, JAVA_KINDS) for row in (start, first, full))
    require(start_counts == (0, 0, 0, 0), "collection before holder setup")
    require(first_counts[1:] == (1, 1, 0), "first endpoint lacks one Initial/Final pair")
    require(full_counts[0] >= first_counts[0] and full_counts[1:3] == first_counts[1:3]
            and full_counts[3] >= 1,
            "Full control endpoint count mismatch")
    require(first["queue_bits"] == 3 and first["soft_present"] is True,
            "first Final weak/phantom/soft result mismatch")
    require(full["queue_bits"] & 4 and full["finalized"] == 1
            and full["child_seen"] == 0x51a7,
            "finalizer or later phantom control failed")

    selections = [(line, row) for line, kind, _, row in raw
                  if kind == "LXR_AUDIT" and row.get("event") == "pause_selected"]
    triggers = [(line, row) for line, kind, _, row in raw
                if kind == "LXR_AUDIT" and row.get("event") == "trigger"]
    collections = [(line, vector(row, KINDS)) for line, kind, _, row in raw
                   if kind == "LXR_COLLECTION"]
    require(triggers and selections and collections,
            "missing native trigger, selection, or completion logs")
    require(all(all(b >= a for a, b in zip(previous[1], current[1]))
                for previous, current in zip(collections, collections[1:])),
            "native completed counts decreased")
    first_final = next(((line, counts) for line, counts in collections
                        if counts[2] == 1 and counts[3] == 0), None)
    require(first_final is not None and first_final[1][1:] == (1, 1, 0),
            "first Final completion count mismatch")
    first_match = next(((line, counts) for line, counts in collections
                        if counts == first_counts and line >= first_final[0]), None)
    require(first_match is not None, "first Java endpoint lacks native completed-count match")
    initial_done = next(((line, counts) for line, counts in collections
                         if counts[1] == 1 and counts[2] == 0 and counts[3] == 0), None)
    require(initial_done is not None and initial_done[0] < first_final[0],
            "Initial did not complete before first Final")
    final_selected = [(line, row) for line, row in selections
                      if row["kind"] == "FinalMark" and line < first_final[0]]
    require(len(final_selected) == 1 and initial_done[0] < final_selected[0][0],
            "first Final selection not after Initial completion")
    require(final_selected[0][1]["emergency"] is False
            and final_selected[0][1]["user"] is False,
            "first Final was emergency or explicitly requested")
    require(not any(row["kind"] == "Full" for line, row in selections
                    if line < first_final[0]), "Full selected before first Final completion")
    require(not any(counts[3] for line, counts in collections if line < first_final[0]),
            "Full completed before first Final")
    require(all(line > first_final[0] and row["user"] is True
                for line, row in selections if row["kind"] == "Full"),
            "Full selection was not a later explicit control")
    first_full_selection = next((line for line, row in selections if row["kind"] == "Full"), None)
    require(first_full_selection is not None and first_match[0] < first_full_selection,
            "first Java endpoint count was not reached before explicit Full")
    require(any(counts == full_counts and line > first_final[0]
                for line, counts in collections),
            "Full Java endpoint lacks later native completed-count match")

    # Native stderr is a single ordered stream. Every selected pause in the
    # completed prefix has one winning trigger and one exact count increment.
    last_full_match = next(line for line, counts in collections if counts == full_counts)
    done = [(line, counts) for line, counts in collections if line <= last_full_match]
    chosen = [(line, row) for line, row in selections if line <= last_full_match]
    requested = [(line, row) for line, row in triggers if line <= last_full_match]
    require(len(done) == len(chosen) == len(requested) == sum(full_counts),
            "pause trigger/selection/completion counts disagree")
    previous = (0, 0, 0, 0)
    kind_index = {"RefCount": 0, "InitialMark": 1, "FinalMark": 2, "Full": 3}
    for index, ((trigger_line, trigger), (select_line, select), (done_line, counts)) in enumerate(
            zip(requested, chosen, done), 1):
        require(trigger["pause"] == select["pause"] == index
                and trigger_line < select_line < done_line, "pause id or native event order mismatch")
        require(select["kind"] in kind_index, "unknown selected pause kind")
        expected = list(previous)
        expected[kind_index[select["kind"]]] += 1
        require(counts == tuple(expected), "completed count did not match selected kind")
        reason = trigger["reason"]
        if select["kind"] in ("RefCount", "InitialMark"):
            require(select["user"] is False and reason == "allocation_policy_poll",
                    "RC/Initial did not come from allocation policy")
        elif select["kind"] == "FinalMark":
            require(select["user"] is False and reason in
                    ("allocation_policy_poll", "concurrent_closing_worker"),
                    "Final had unexpected winning trigger")
        else:
            require(select["user"] is True and reason == "explicit_user_request",
                    "Full was not explicit user control")
        previous = counts

    scopes = {}
    for line, kind, phase, row in raw:
        if kind != "LXR_CONCURRENT":
            continue
        scope = scopes.setdefault(row["scope_id"], {})
        require(phase not in scope, "duplicate scope phase")
        scope[phase] = (line, row)
    require(scopes, "no concurrent heap-access scopes")
    overlaps = []
    packet_ids = set()
    for scope_id, pair in scopes.items():
        require(set(pair) == {"begin", "end"}, "unbalanced concurrent scope")
        begin_line, begin = pair["begin"]
        end_line, end = pair["end"]
        require(begin_line < end_line, "reversed concurrent scope")
        require(end["mutator_progress"] >= begin["mutator_progress"],
                "mutator heartbeat counter decreased")
        nested = [row for line, kind, _, row in raw
                  if begin_line < line < end_line and kind == "LXR_AUDIT"
                  and row.get("event") == "concurrent_packet"]
        require(len(nested) == 1, "scope must contain exactly one trace packet")
        packet = nested[0]
        require(packet["packet"] not in packet_ids, "duplicate packet sequence")
        packet_ids.add(packet["packet"])
        if (initial_done[0] < begin_line < end_line < final_selected[0][0]
                and begin["initial_completed"] == end["initial_completed"] == 1
                and begin["final_completed"] == end["final_completed"] == 0
                and packet["mutators_running"] is True and packet["scanned"] > 0
                and end["mutator_progress"] > begin["mutator_progress"]):
            overlaps.append({"scope_id": scope_id, "packet": packet["packet"],
                             "scanned": packet["scanned"],
                             "heartbeat_delta": end["mutator_progress"] - begin["mutator_progress"]})
    require(overlaps, "no real trace packet overlaps ordinary mutator progress")
    return {"status": "passed", "first_counts": first_counts,
            "full_counts": full_counts, "final_emergency": False,
            "concurrent_overlaps": overlaps}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: validate_reference_v2.py STDOUT_JSONL STDERR_LOG")
    print(json.dumps(validate(sys.argv[1], sys.argv[2]), sort_keys=True))
