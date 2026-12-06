#!/usr/bin/env python3
"""Strict receipt parsing; receipt success is not a substitute for process exit 0."""
import json
from pathlib import Path
import sys

CASES = ["activation", "strong-overwrite-null", "weak-large-object", "soft-retain-explicit-clear",
         "finalizer-resurrection-phantom", "unreachable-cycle", "native-classloader-dexcache"]

def validate(text, expected_mode=None):
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if len(rows) != len(CASES) + 1: raise ValueError("expected exactly seven cases and one summary")
    mode = rows[-1].get("collector")
    if mode not in ("headless", "stock") or expected_mode not in (None, mode):
        raise ValueError("unexpected collector mode")
    previous_collections = previous_allocations = -1
    for name, row in zip(CASES, rows):
        if any(row.get(k) != v for k, v in {"schema": 2, "event": "case", "name": name,
                                           "status": "passed", "collector": mode}.items()):
            raise ValueError(f"missing or reordered passing case: {name}")
        c, a = row.get("collections"), row.get("allocated_bytes")
        if type(c) is not int or c <= previous_collections: raise ValueError("case GC counter did not advance")
        if mode == "headless":
            if type(a) is not int or a <= previous_allocations: raise ValueError("allocation counter did not advance")
            previous_allocations = a
        elif a is not None:
            raise ValueError("stock private allocation metric must be null/unavailable")
        previous_collections = c
    summary = rows[-1]
    for key, expected in {"schema": 2, "event": "summary", "suite": "headless-reference-smoke",
                          "status": "passed", "cases": 7, "finalizations": 1,
                          "headless_private_metrics": "measured" if mode == "headless" else "unavailable_stock"}.items():
        if summary.get(key) != expected: raise ValueError(f"invalid summary {key}")
    for key in ("collections", "allocated_bytes", "pause_ns"):
        before, after = summary.get(key + "_before"), summary.get(key + "_after")
        if mode == "stock" and key != "collections":
            if before is not None or after is not None: raise ValueError("stock private metric must be unavailable")
            continue
        if type(before) is not int or type(after) is not int or not 0 <= before < after:
            raise ValueError(f"actual {key} did not increase")
    requests = summary.get("native_gc_requests")
    if type(requests) is not int or requests < len(CASES): raise ValueError("missing native GC requests")
    if summary["collections_after"] - summary["collections_before"] < requests:
        raise ValueError("fewer actual collections than synchronous native requests")
    if summary["collections_after"] < previous_collections or (mode == "headless" and summary["allocated_bytes_after"] < previous_allocations):
        raise ValueError("summary counters precede final case")
    return summary

if __name__ == "__main__":
    print(json.dumps(validate(Path(sys.argv[1]).read_text()), indent=2))
