"""Run the SQL models and publish the dashboard extract."""
import json

from .common import REPO
from .warehouse import connect


def run_sql(ctx, task_name):
    task = ctx.config["tasks"][task_name]
    script = (REPO / task["sql"]).read_text("utf-8")
    table = task["writes"][0]
    with connect(ctx) as db:
        for statement in script.split(";"):
            if statement.strip():
                db.execute(statement, {"run_date": ctx.run_date})
        rows = db.execute(f"SELECT COUNT(*) FROM {table} WHERE run_date = ?", (ctx.run_date,)).fetchone()[0]
    return f"built table={table} rows={rows} sql={task['sql']}"


def build_fact_shipments(ctx):
    return run_sql(ctx, "build_fact_shipments")


def build_mart_sla(ctx):
    return run_sql(ctx, "build_mart_sla")


def export_dashboard(ctx):
    task = ctx.config["tasks"]["export_dashboard"]
    with connect(ctx) as db:
        cur = db.execute("SELECT * FROM mart_sla_daily WHERE run_date = ? ORDER BY region", (ctx.run_date,))
        names = [c[0] for c in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
    payload = json.dumps({"run_date": ctx.run_date, "generated_at": ctx.clock.now.isoformat(), "rows": rows}, indent=1)
    size_kb = len(payload) / 1024
    if size_kb > task["max_file_kb"]:
        raise ValueError(f"dashboard extract is {size_kb:.1f} KB, limit max_file_kb={task['max_file_kb']}")
    out = ctx.ws / task["destination"] / "dashboard.json"
    if not out.parent.exists():
        raise FileNotFoundError(f"export destination does not exist: {task['destination']}")
    out.write_text(payload, "utf-8", newline="\n")
    return f"published {task['destination']}/dashboard.json regions={len(rows)}"
