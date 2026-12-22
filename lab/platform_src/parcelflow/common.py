"""Clock, logging and settings shared by every task."""
import os
import random
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class Clock:
    """Scheduler clock. Starts at the run's scheduled time and moves with the work."""

    def __init__(self, start, seed):
        self.now = datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
        self.rng = random.Random(seed)

    def tick(self, low=0.05, high=0.8):
        self.now += timedelta(seconds=self.rng.uniform(low, high))
        return self.now

    def sleep(self, seconds):
        self.now += timedelta(seconds=seconds)


class Context:
    def __init__(self, workspace, run_date, now):
        self.ws = Path(workspace)
        self.run_date = run_date
        self.clock = Clock(now, f"{run_date}|{now}")
        self.config = tomllib.loads((REPO / "config/pipeline.toml").read_text("utf-8"))
        self.monitoring = tomllib.loads((REPO / "config/monitoring.toml").read_text("utf-8"))
        self.secrets_file = os.environ.get("PARCELFLOW_SECRETS", "")
        self.source_url = os.environ.get("PARCELFLOW_SOURCE_URL", "")
        (self.ws / "logs").mkdir(parents=True, exist_ok=True)

    def log(self, level, component, message):
        stamp = self.clock.tick().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        with open(self.ws / "logs/parcelflow.log", "a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"{stamp} {level:<5} {component} [run={self.run_date}] {message}\n")
