"""Small threshold-only diagnostic on generated seeds not used for training.

Run from the repository root with: python evaluate_metric_model.py
This is not a production benchmark and does not read scenario or answer files.
"""
import importlib.util
import re
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from faultline.metric_model import is_anomaly, reference_values

START = date(2026, 1, 1)
DAYS = 365
SEEDS = 2


def load_source():
    source_path = ROOT / "lab" / "source_api.py"
    spec = importlib.util.spec_from_file_location("faultline_parcelflow_eval_source", source_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load simulator source at {source_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Source


def legacy_decision(metric, value, baseline):
    middle = statistics.median(baseline)
    spread = 1.4826 * statistics.median(abs(item - middle) for item in baseline)
    gap = abs(value - middle)
    if gap < 6 * max(spread, 0.02 * abs(middle)):
        return False
    if re.search(r"rate|ratio|share|pct|percent|fraction", metric, re.I):
        return gap >= (0.05 if max(abs(value), abs(middle)) <= 1 else 5)
    return gap >= (0.2 * abs(middle) if middle else 1)


def run():
    Source = load_source()
    normal = {group: [0, 0] for group in ("relative", "absolute")}
    changes = {group: {method: [0, 0] for method in ("model", "legacy")}
               for group in ("relative", "absolute")}
    first_day = START
    for seed in range(SEEDS):
        source = Source(f"metric-eval-{seed}")
        history = {name: [] for name in ("scan_row_count", "revenue", "on_time_rate")}
        for offset in range(DAYS):
            day = first_day + timedelta(days=offset)
            rows = source.rows(day.isoformat())
            values = {
                "scan_row_count": float(len(rows)),
                "revenue": sum(float(row["fee"]) for row in rows),
                "on_time_rate": sum(row["due_at"] is not None and row["scanned_at"] <= row["due_at"]
                                     for row in rows) / len(rows),
            }
            for metric, value in values.items():
                group = "absolute" if metric.endswith("_rate") else "relative"
                points = history[metric]
                baseline = reference_values(points, day)
                if baseline:
                    normal[group][1] += 1
                    normal[group][0] += bool(is_anomaly(metric, value, baseline))
                    changed = value * 0.90 if group == "relative" else max(0.0, value - 0.04)
                    for method, decision in (
                        ("model", is_anomaly(metric, changed, baseline)),
                        ("legacy", legacy_decision(metric, changed, baseline)),
                    ):
                        changes[group][method][1] += 1
                        changes[group][method][0] += bool(decision)
                points.append((day, value))
    print("Normal holdout false flags (model):")
    for group, (false_flags, total) in normal.items():
        print(f"  {group}: {false_flags}/{total} ({100 * false_flags / total:.2f}%)")
    print("Injected decrease detection, same baseline supplied to both threshold rules:")
    print("  relative metrics: 10% decrease")
    print("  rate metrics: 4 percentage-point decrease")
    for group, methods in changes.items():
        print(f"  {group}:")
        for method, (detected, total) in methods.items():
            print(f"    {method}: {detected}/{total} ({100 * detected / total:.1f}%)")
    print("Diagnostic only: self-generated simulator data, not a production or blind-set result.")


if __name__ == "__main__":
    run()
