"""Validate landed files against their contract and load them to staging."""
import csv
import json

from .common import REPO
from .warehouse import connect

TYPES = {"string": str, "number": (int, float)}


def validate(row, contract):
    for field, rule in contract["fields"].items():
        value = row.get(field)
        if value is None:
            if rule["required"]:
                return f"missing required field {field}"
            continue
        if not isinstance(value, TYPES[rule["type"]]):
            return f"field {field} expected {rule['type']} got {type(value).__name__}"
    return None


def load_staging(ctx):
    task = ctx.config["tasks"]["load_staging"]
    contract = json.loads((REPO / task["contract"]).read_text("utf-8"))
    rejected, seen, rows = {}, set(), []
    with open(ctx.ws / "landing/scans" / f"{ctx.run_date}.jsonl", encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            problem = validate(row, contract)
            if problem:
                rejected[problem] = rejected.get(problem, 0) + 1
                continue
            key = row["scan_id"]
            if key in seen:
                continue
            seen.add(key)
            rows.append((row["scan_id"], row["shipment_id"], row["facility_code"], row["scanned_at"],
                         row["due_at"], row.get("weight_kg"), row["fee"], ctx.run_date))
    for problem, count in sorted(rejected.items()):
        ctx.log("WARN", "load_staging", f"rejected rows={count} reason={problem}")
    with connect(ctx) as db:
        db.execute("DELETE FROM stg_scans WHERE load_date = ?", (ctx.run_date,))
        db.executemany("INSERT INTO stg_scans VALUES (?,?,?,?,?,?,?,?)", rows)
    return f"loaded table=stg_scans rows={len(rows)} rejected={sum(rejected.values())}"


def load_facilities(ctx):
    with open(ctx.ws / "reference/facilities.csv", encoding="utf-8", newline="") as fh:
        rows = [(r["facility_code"], r["region"]) for r in csv.DictReader(fh)]
    with connect(ctx) as db:
        db.execute("DELETE FROM dim_facility")
        db.executemany("INSERT INTO dim_facility VALUES (?,?)", rows)
    return f"loaded table=dim_facility rows={len(rows)}"
