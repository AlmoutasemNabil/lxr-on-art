#!/usr/bin/env python3
"""Reject incomplete/inconsistent native ART diagnostic output (Python 3.10+)."""

import argparse
import json
from pathlib import Path


def verify(path, workload=None, samples=None):
    records = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    expected_records = 1 if workload is None else 2
    if len(records) != expected_records or any(not isinstance(item, dict) for item in records):
        raise ValueError(f"Expected {expected_records} JSON object records")
    if workload is not None:
        bench = records[0]
        if bench.get("vm") != "Dalvik" or bench.get("workload") != workload:
            raise ValueError("Workload did not execute on the expected ART VM")
        if bench.get("samples") != samples or len(bench.get("batch_ns", [])) != samples:
            raise ValueError("Workload sample count does not match")
    census = records[-1]
    expected = {
        "schema": 1,
        "record": "art_rc_heap_census",
        "complete": True,
        "collector_changed": False,
        "forced_gc": False,
        "referent_policy": "all_java_lang_ref_referents_conservatively_strong",
        "root_policy": "runtime_image_roots_plus_pinned_boot_image_and_zygote_objects",
        "classification_scope": "captured_graph_only_not_java_gc_semantics",
    }
    for name, value in expected.items():
        if type(census.get(name)) is not type(value) or census[name] != value:
            raise ValueError(f"Unexpected census field {name}")
    counters = (
        "nodes", "strong_edges", "root_entries", "native_reference_edges",
        "conservative_referent_edges", "pinned_image_zygote_objects", "duplicate_object_visits",
        "total_shallow_bytes", "reachable_nodes", "reachable_shallow_bytes",
        "zero_count_reclaimable_nodes", "zero_count_reclaimable_shallow_bytes",
        "cycle_retained_nodes", "cycle_retained_shallow_bytes", "reserved_raw_buffer_payload_bytes",
        "capture_wall_ns", "exclusive_capture_ns", "conversion_and_analysis_ns",
    )
    for name in counters:
        if type(census.get(name)) is not int or census[name] < 0:
            raise ValueError(f"Missing or invalid census counter {name}")
    if min(census["nodes"], census["root_entries"], census["total_shallow_bytes"],
           census["reserved_raw_buffer_payload_bytes"]) == 0:
        raise ValueError("An initialized ART runtime must yield objects, roots and storage")
    for total, suffix in (("nodes", "nodes"), ("total_shallow_bytes", "shallow_bytes")):
        actual = sum(census[prefix + suffix] for prefix in
                     ("reachable_", "zero_count_reclaimable_", "cycle_retained_"))
        if census[total] != actual:
            raise ValueError(f"Census classification does not partition {total}")
    if census["capture_wall_ns"] < census["exclusive_capture_ns"]:
        raise ValueError("Exclusive capture time exceeds overall capture time")
    if census["native_reference_edges"] + census["conservative_referent_edges"] > census["strong_edges"]:
        raise ValueError("Categorized edge counts exceed total strong edges")
    if census["pinned_image_zygote_objects"] > min(census["nodes"], census["root_entries"]):
        raise ValueError("Pinned-object count exceeds node<ROOT_HOME> counts")
    return census


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workload")
    parser.add_argument("--samples", type=int)
    args = parser.parse_args()
    if (args.workload is None) != (args.samples is None) or (args.samples is not None and args.samples <= 0):
        parser.error("--workload and a positive --samples must be provided together")
    try:
        result = verify(args.output, args.workload, args.samples)
    except (OSError, ValueError, TypeError) as error:
        raise SystemExit(f"Invalid ART census: {error}") from error
    print(f"Verified ART census: {result['nodes']} nodes, {result['strong_edges']} strong edges; diagnostic only")
