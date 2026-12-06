#!/usr/bin/env python3
"""Index failure journal rows without inferring outcomes or resolutions."""
import hashlib
import json
from collections import OrderedDict
from pathlib import Path

OUT = Path(__file__).resolve().parent
SOURCES = [OUT / "failures.jsonl", OUT.parent / "lxr-concurrent-7wfxhngl" / "failures.jsonl"]


def read_ledger(path):
    raw = path.read_bytes()
    rows = []
    for line_no, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        rows.append((line_no, row))
    return raw, rows


def main():
    all_rows = []
    ledgers = []
    for path in SOURCES:
        if not path.exists():
            if path == SOURCES[0]:
                raise FileNotFoundError(path)
            ledgers.append({"path": str(path), "present": False, "sha256": None, "row_count": 0, "groups": []})
            continue
        raw, rows = read_ledger(path)
        groups = OrderedDict()
        for line_no, row in rows:
            ident = str(row.get("id", "<missing-id>"))
            entry = {"line": line_no, "status": row.get("status"), "category": row.get("category")}
            if "run" in row:
                entry["run"] = row["run"]
            if "seed" in row:
                entry["seed"] = row["seed"]
            if "summary" in row:
                entry["summary"] = row["summary"]
            groups.setdefault(ident, []).append(entry)
            all_rows.append((path, line_no, row))
        packed = []
        for ident, history in groups.items():
            latest_status = next((x["status"] for x in reversed(history) if x.get("status") is not None), None)
            latest_category = next((x["category"] for x in reversed(history) if x.get("category") is not None), None)
            refs = [{k: x[k] for k in ("line", "run", "seed") if k in x} for x in history if "run" in x or "seed" in x]
            packed.append({"id": ident, "history_count": len(history), "latest_recorded_status": latest_status, "latest_recorded_category": latest_category, "run_seed_links": refs, "history": history})
        ledgers.append({"path": str(path), "present": True, "sha256": hashlib.sha256(raw).hexdigest(), "row_count": len(rows), "groups": packed})

    native_rows = []
    seen_runs = OrderedDict()
    for path, line_no, row in all_rows:
        ident = str(row.get("id", ""))
        category = str(row.get("category", ""))
        if (ident.startswith("NATIVE-") or ident.startswith("SANITY-NATIVE")) and "correctness" in category and row.get("run"):
            run = str(row["run"])
            native_rows.append({"source": str(path), "line": line_no, "id": ident, "run": run, "seed": row.get("seed"), "recorded_status": row.get("status")})
            seen_runs.setdefault(run, []).append({"source": str(path), "line": line_no, "id": ident, "seed": row.get("seed"), "recorded_status": row.get("status")})

    result = {
        "schema_version": 1,
        "sources": ledgers,
        "journal_entry_count": sum(x["row_count"] for x in ledgers),
        "unique_failed_native_run_references": {
            "count": len(seen_runs),
            "selection_rule": "Distinct run strings on NATIVE-/SANITY-NATIVE correctness journal rows; historical references only, not a current-blocker or test-result count.",
            "runs": [{"run": run, "journal_occurrences": occ} for run, occ in seen_runs.items()],
            "source_rows": native_rows
        },
        "interpretation_note": "Statuses are the latest explicitly recorded non-null status/category for each raw ID within each source ledger. They can describe retained historical failures, not necessarily current blockers. No resolution, test outcome, or performance result is inferred."
    }
    out = OUT / "failure-index-stress-draft.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Required consistency checks before successful exit.
    assert sum(g["history_count"] for s in ledgers for g in s["groups"]) == result["journal_entry_count"]
    check = json.loads(out.read_text(encoding="utf-8"))
    assert check["journal_entry_count"] == result["journal_entry_count"]
    assert sum(g["history_count"] for s in check["sources"] for g in s["groups"]) == check["journal_entry_count"]
    print(json.dumps({"output": str(out), "source_rows": [s["row_count"] for s in ledgers], "journal_entries": result["journal_entry_count"], "unique_native_run_references": len(seen_runs), "json_valid": True, "group_history_sum_valid": True}))


if __name__ == "__main__":
    main()
