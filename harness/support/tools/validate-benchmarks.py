#!/usr/bin/env python3
"""Validate ArcBench results against independent arithmetic and timing checks."""
import argparse
import json
import math
from pathlib import Path

WORKLOADS = (
    "acyclic", "cycles", "overwrite", "volatile-overwrite", "arraycopy",
    "chain-drop", "primitive-control",
)
MASK = (1 << 64) - 1


def expected_checksum(workload, batches, size):
    """Compute observable results without constructing the Java object graph."""
    checksum = 0
    for batch in range(batches):
        sequence = batch * size
        if workload == "acyclic":
            value = size * sequence + size * (size - 1)
        elif workload == "cycles":
            value = size * (sequence - 1)
        elif workload in ("overwrite", "volatile-overwrite"):
            full, tail = divmod(size, 128)
            value = full * sum(range(128)) + sum(
                (sequence + i + 1) % 128 for i in range(tail))
        elif workload == "arraycopy":
            full, tail = divmod(size, 128)
            value = full * sum(range(127)) + sum(max(0, i - 1) for i in range(tail))
        elif workload == "chain-drop":
            value = sequence + size - 1
        elif workload == "primitive-control":
            x = sequence | 1
            value = 0
            for _ in range(size):
                x ^= (x << 13) & MASK
                x ^= x >> 7
                x ^= (x << 17) & MASK
                value = (value + x) & MASK
        else:
            raise ValueError(f"Unknown workload: {workload}")
        checksum ^= value & MASK
    return checksum if checksum < (1 << 63) else checksum - (1 << 64)


def validate(record, workload, warmup, samples, size, checksum):
    expected = {
        "schema": 1, "workload": workload, "vm": "Dalvik",
        "warmup_batches": warmup, "samples": samples, "batch_size": size,
        "max_heap_bytes": 64 * 1024 * 1024, "checksum": checksum,
    }
    for key, value in expected.items():
        if type(record.get(key)) is not type(value) or record[key] != value:
            raise ValueError(f"{key}: expected {value!r}, got {record.get(key)!r}")
    durations = record.get("batch_ns")
    if (not isinstance(durations, list) or len(durations) != samples or
            any(type(x) is not int or x < 0 for x in durations)):
        raise ValueError("Invalid raw batch durations")
    ordered = sorted(durations)
    timing = {"total_batch_ns": sum(durations), "max_batch_ns": ordered[-1]}
    timing.update({f"p{p}_batch_ns": ordered[math.ceil(samples * p / 100) - 1]
                   for p in (50, 95, 99)})
    for key, value in timing.items():
        if type(record.get(key)) is not int or record[key] != value:
            raise ValueError(f"{key}: expected {value}, got {record.get(key)!r}")
    return {key: record[key] for key in (
        "workload", "total_batch_ns", "p50_batch_ns", "p95_batch_ns",
        "p99_batch_ns", "max_batch_ns", "checksum",
    )}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--repeats", type=int, required=True)
    parser.add_argument("--warmup", type=int, required=True)
    parser.add_argument("--samples", type=int, required=True)
    parser.add_argument("--size", type=int, required=True)
    args = parser.parse_args()
    if min(args.repeats, args.samples, args.size) < 1 or args.warmup < 0:
        parser.error("Positive repeats/samples/size and nonnegative warmup required")
    expected = {w: expected_checksum(w, args.warmup + args.samples, args.size)
                for w in WORKLOADS}
    measurements = []
    for repeat in range(1, args.repeats + 1):
        for workload in WORKLOADS:
            path = args.directory / f"{workload}-{repeat}.json"
            try:
                record = json.loads(path.read_text())
                row = validate(record, workload, args.warmup, args.samples,
                               args.size, expected[workload])
            except (ValueError, KeyError, TypeError) as exc:
                raise SystemExit(f"Invalid benchmark {path}: {exc}") from exc
            measurements.append({"file": path.name, **row})
    summary = {
        "runs": len(measurements), "samples_per_run": args.samples,
        "total_measured_batches": len(measurements) * args.samples,
        "validated": ["workload identity", "ART VM name", "64 MiB heap limit",
                      "batch dimensions", "independent checksum oracle",
                      "raw timing sum", "nearest-rank percentiles", "maximum"],
        "measurements": measurements,
        "interpretation": "Whole-batch times; not GC pause times or an ARC speedup claim",
    }
    (args.directory / "arithmetic-validation-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n")
    print(f"Validated {len(measurements)} runs against arithmetic checksum oracle")


if __name__ == "__main__":
    main()
