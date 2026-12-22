"""Run the whole pipeline once: python -m parcelflow.run --workspace W --date D --now T"""
import argparse
import traceback

from . import ingest, load, transform
from .common import Context
from .monitor import run_monitor

TASKS = {
    "ingest_scans": ingest.ingest_scans,
    "load_staging": load.load_staging,
    "load_facilities": load.load_facilities,
    "build_fact_shipments": transform.build_fact_shipments,
    "build_mart_sla": transform.build_mart_sla,
    "export_dashboard": transform.export_dashboard,
}


def main():
    parser = argparse.ArgumentParser()
    for name in ("workspace", "date", "now"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    ctx = Context(args.workspace, args.date, args.now)
    failed = set()
    ctx.log("INFO", "scheduler", "run started")
    for name, task in TASKS.items():
        blocked = [d for d in ctx.config["tasks"][name].get("depends_on", []) if d in failed]
        if blocked:
            failed.add(name)
            ctx.log("WARN", name, f"skipped because upstream failed: {', '.join(blocked)}")
            continue
        ctx.log("INFO", name, "task started")
        try:
            ctx.log("INFO", name, f"task succeeded: {task(ctx)}")
        except Exception as exc:  # the scheduler records any task failure and carries on
            failed.add(name)
            trace = traceback.format_exc().strip().replace(str(ctx.ws), "<workspace>")
            ctx.log("ERROR", name, f"task failed: {type(exc).__name__}: {exc}")
            ctx.log("ERROR", name, "traceback: " + trace.replace("\n", " | "))
    run_monitor(ctx)
    ctx.log("INFO", "scheduler", f"run finished failed_tasks={len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
