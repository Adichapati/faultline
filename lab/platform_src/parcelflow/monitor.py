"""Measure every run and raise alerts from config/monitoring.toml."""
import json
from datetime import datetime

from .warehouse import connect

QUERIES = {
    ("stg_scans", "row_count"): "SELECT COUNT(*) FROM stg_scans WHERE load_date = ?",
    ("stg_scans", "weight_kg_null_rate"): "SELECT AVG(weight_kg IS NULL) FROM stg_scans WHERE load_date = ?",
    ("fact_shipments", "row_count"): "SELECT COUNT(*) FROM fact_shipments WHERE run_date = ?",
    ("mart_sla_daily", "revenue"): "SELECT SUM(revenue) FROM mart_sla_daily WHERE run_date = ?",
    ("mart_sla_daily", "on_time_rate"):
        "SELECT SUM(on_time_rate * shipments) / SUM(shipments) FROM mart_sla_daily WHERE run_date = ?",
}


def measure(ctx, db, check):
    if check["metric"] == "hours_since_success":
        path = ctx.ws / "exports/dashboard.json"
        if not path.exists():
            return None
        made = datetime.fromisoformat(json.loads(path.read_text("utf-8"))["generated_at"])
        return round((ctx.clock.now - made).total_seconds() / 3600, 3)
    value = db.execute(QUERIES[(check["entity"], check["metric"])], (ctx.run_date,)).fetchone()[0]
    return None if value is None else round(value, 4)


def run_monitor(ctx):
    metrics, alerts = ctx.ws / "metrics/metrics.csv", ctx.ws / "alerts/alerts.jsonl"
    for path in (metrics, alerts):
        path.parent.mkdir(parents=True, exist_ok=True)
    if not metrics.exists():
        metrics.write_text("time,run_date,entity,metric,value\n", "utf-8", newline="\n")
    with connect(ctx) as db:
        for check in ctx.monitoring["checks"]:
            value = measure(ctx, db, check)
            stamp = ctx.clock.tick().strftime("%Y-%m-%dT%H:%M:%SZ")
            if value is None:
                continue
            with open(metrics, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(f"{stamp},{ctx.run_date},{check['entity']},{check['metric']},{value}\n")
            low, high = check.get("min"), check.get("max")
            if (low is not None and value < low) or (high is not None and value > high):
                limit = low if low is not None and value < low else high
                word = "below" if limit is low else "above"
                alert = {"alert_id": f"{check['name']}-{ctx.run_date}", "fired_at": stamp, "rule": check["name"],
                         "entity": check["entity"], "metric": check["metric"], "observed": value, "threshold": limit,
                         "severity": check["severity"], "run_date": ctx.run_date,
                         "message": f"{check['entity']} {check['metric']} is {value}, {word} the limit of {limit}"}
                with open(alerts, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write(json.dumps(alert) + "\n")
                ctx.log("WARN", "monitor", f"alert fired rule={check['name']} observed={value} limit={limit}")
