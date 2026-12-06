"""Correlate diagnostic failure records without parsing a managed stack trace."""
import argparse
import json
from pathlib import Path


def records(text):
    for number, line in enumerate(text.splitlines(), 1):
        start = line.find("LXR_OOM_")
        if start < 0:
            continue
        parts = line[start:].split()
        fields = dict(item.split("=", 1) for item in parts[1:] if "=" in item)
        yield dict(fields, event=parts[0], log_line=number)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = list(records(args.log.read_text(errors="replace")))
    requests = [r for r in rows if r["event"] == "LXR_OOM_REQUEST" and r.get("depth") == "1"]
    assert requests, "No original pre-throw OOM request evidence"
    results = []
    for request in requests:
        seq = request["seq"]
        matched = [r for r in rows if r.get("seq") == seq]
        native = [r for r in matched if r["event"] == "LXR_OOM_NATIVE_CLASS"]
        descriptors = [r for r in matched if r["event"] == "LXR_OOM_NATIVE_DESCRIPTOR"]
        heap = [r for r in matched if r["event"] == "LXR_OOM_HEAP"]
        spaces = [r for r in matched if r["event"] == "LXR_OOM_SPACE"]
        if native:
            assert native[0]["tid"] == request["tid"], "TID correlation mismatch"
            # HostHeap rounds the original native byte_count to 8-byte alignment.
            aligned = (int(native[0]["bytes"]) + 7) & ~7
            assert aligned == int(request["bytes"]), "Allocation size correlation mismatch"
        results.append({
            "request": request,
            "native_class": native,
            "native_descriptor": descriptors,
            "heap": heap,
            "spaces": spaces,
            "native_pcs": [r for r in matched if r["event"] == "LXR_OOM_NATIVE_PCS"],
            "exact_class_available": bool(descriptors),
            "heap_snapshot_available": bool(heap and spaces),
            "metadata_counters_add_up": all(int(r["data_reserved_pages"]) + int(r["metadata_charged_pages"]) == int(r["total_charged_pages"]) for r in spaces),
            "counter_caveat": "Best-effort snapshot; concurrent page-accounting changes may affect equality. Last GC live report can lag and is not exact current object liveness.",
        })
    args.output.write_text(json.dumps({"source_log": str(args.log), "original_failures": results,
                                       "live_capture_records": [r for r in rows if r["event"] == "LXR_OOM_LIVE_CAPTURE"]}, indent=2) + "\n")
    assert results[0]["exact_class_available"], "Original failure has no correlated exact native Class descriptor"
    assert results[0]["heap_snapshot_available"], "Original failure has no pre-throw heap/space snapshot"
    print(json.dumps({"original_requests": len(results), "first_sequence": results[0]["request"]["seq"],
                      "first_descriptor": results[0]["native_descriptor"][0]["descriptor"]}))


if __name__ == "__main__":
    main()
