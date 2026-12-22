"""Train the bundled one-class metric model from normal Parcelflow traffic.

Run from the repository root with: python train_metric_model.py
The source API's default behavior is the normal baseline. This script never imports
scenario modules, answer keys, or incident labels.
"""
import importlib.util
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from faultline.metric_model import nonconformity, reference_values

START = date(2024, 1, 1)
DAYS = 730
SEEDS = 4
ALPHA = 0.01


def load_source():
    source_path = ROOT / "lab" / "source_api.py"
    spec = importlib.util.spec_from_file_location("faultline_parcelflow_source", source_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load simulator source at {source_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Source


def build_profile():
    Source = load_source()
    calibration = {"relative": [], "absolute": []}
    metric_names = ("scan_row_count", "revenue", "on_time_rate")
    for seed in range(SEEDS):
        source = Source(f"metric-profile-{seed}")
        series = {name: [] for name in metric_names}
        stamps = []
        for offset in range(DAYS):
            day = START + timedelta(days=offset)
            day_text = day.isoformat()
            rows = source.rows(day_text)
            if not rows:
                continue
            count = len(rows)
            revenue = sum(float(row["fee"]) for row in rows)
            on_time = sum(row["due_at"] is not None and row["scanned_at"] <= row["due_at"]
                          for row in rows) / count
            stamps.append(day)
            series["scan_row_count"].append(count)
            series["revenue"].append(revenue)
            series["on_time_rate"].append(on_time)
        for name, values in series.items():
            group = "absolute" if name.endswith("_rate") else "relative"
            points = list(zip(stamps, values))
            for index, (stamp, value) in enumerate(points):
                baseline = reference_values(points[:index], stamp)
                score = nonconformity(name, value, baseline)
                if score is not None:
                    calibration[group].append(score)
    normal_examples = {name: len(values) for name, values in calibration.items()}
    profiles = {}
    for name, values in calibration.items():
        values.sort()
        if len(values) < 100:
            raise RuntimeError("Not enough normal examples to train both metric groups")
        # Keep a deterministic quantile grid, rather than shipping every raw score.
        points = min(1024, len(values))
        indexes = [round(index * (len(values) - 1) / (points - 1)) for index in range(points)]
        profiles[name] = [values[index] for index in indexes]
    return {
        "format": "faultline-normal-empirical-v1",
        "alpha": ALPHA,
        "training_source": "FaultLine Parcelflow Source default behavior in lab/source_api.py; generated traffic, not production data",
        "training_setup": {
            "start_date": START.isoformat(),
            "calendar_days_per_seed": DAYS,
            "independent_seeds": SEEDS,
            "scenario_modules_or_incident_labels_used": False,
            "source_changes": "none: default volume, reshape, and outage behavior",
            "aggregates": ["scan_row_count", "revenue", "on_time_rate"],
            "normal_examples": normal_examples,
            "calibration_points": {name: len(values) for name, values in profiles.items()},
        },
        "calibration": profiles,
    }


def main():
    profile = build_profile()
    output = ROOT / "faultline" / "metric_model.json"
    output.write_text(json.dumps(profile, indent=2) + "\n", "utf-8", newline="\n")
    print(f"Wrote {output.relative_to(ROOT)}")
    print(f"Normal examples: {profile['training_setup']['normal_examples']}")
    for group, values in profile["calibration"].items():
        q99 = values[min(len(values) - 1, int(0.99 * len(values)))]
        print(f"{group} empirical 99th percentile: {q99:.6g}")


if __name__ == "__main__":
    main()
