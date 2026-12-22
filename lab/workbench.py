"""Runs the real pipeline day by day and lets a scenario break it."""
import csv
import json
import os
import random
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from .source_api import FACILITIES, Source, serve

HERE = Path(__file__).resolve().parent
PEOPLE = {"asha": "Asha R <asha@parcelflow.example>", "ben": "Ben K <ben@parcelflow.example>",
          "chitra": "Chitra M <chitra@parcelflow.example>", "dev": "Dev P <dev@parcelflow.example>"}
FIRST_DAY = date(2026, 11, 3)


class Workbench:
    def __init__(self, root, name, seed):
        self.dir, self.private = Path(root) / name, Path(root) / ".private" / name
        for path in (self.dir, self.private):
            if path.exists():
                shutil.rmtree(path, onexc=_force_remove)
            path.mkdir(parents=True)
        self.repo, self.rng = self.dir / "repo", random.Random(seed)
        shutil.copytree(HERE / "platform_src", self.repo, ignore=shutil.ignore_patterns("__pycache__"))
        (self.dir / "exports").mkdir()
        self.source = Source(seed)
        self.secrets = {"source_token": {str(v): self._token() for v in (1, 2, 3)}}
        self.source.tokens = {self.secrets["source_token"]["3"]}
        self._save_secrets()
        self.write_facilities()
        self.server = serve(self.source)
        self._git("init", "-q", "-b", "main")
        self.commit("2026-10-19T09:12:00", "asha", "Import parcelflow pipeline")

    def _token(self):
        return "pcl_" + "".join(self.rng.choices("abcdefghijkmnpqrstuvwxyz23456789", k=32))

    def _save_secrets(self):
        (self.private / "secrets.json").write_text(json.dumps(self.secrets), "utf-8")

    def _git(self, *args, env=None):
        return subprocess.run(
            ["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=", *args],
            cwd=self.repo, env={**os.environ, **(env or {})}, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, when, who, message, edits=None, files=None):
        """Edit files by exact replacement (or write them whole), then commit at the given time."""
        for path, (old, new) in (edits or {}).items():
            target = self.repo / path
            text = target.read_text("utf-8")
            if text.count(old) != 1:
                raise ValueError(f"{path}: expected exactly one match for {old!r}")
            target.write_text(text.replace(old, new), "utf-8", newline="\n")
        for path, text in (files or {}).items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text, "utf-8", newline="\n")
        name, mail = PEOPLE[who][:-1].split(" <")
        env = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
               for key, value in (("NAME", name), ("EMAIL", mail), ("DATE", when + "+00:00"))}
        self._git("add", "-A")
        self._git("commit", "-q", "-m", message, env=env)
        return self._git("rev-parse", "HEAD")

    def write_facilities(self, rows=None):
        regions = {"MAA": "SOUTH", "BLR": "SOUTH", "HYD": "SOUTH", "DEL": "NORTH", "BOM": "WEST"}
        path = self.dir / "reference/facilities.csv"
        path.parent.mkdir(exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(["facility_code", "region"])
            writer.writerows(rows or [(code, regions[code[:3]]) for code in FACILITIES])

    def rotate_secret(self, when, actor, keep_old=False):
        """The secret store issues a new version; the partner stops accepting the old one."""
        versions = self.secrets["source_token"]
        old, new = max(versions, key=int), str(int(max(versions, key=int)) + 1)
        versions[new] = self._token()
        self.source.tokens = {versions[new]} | ({versions[old]} if keep_old else set())
        self._save_secrets()
        self.audit("secret_store_audit", {"time": when + "Z", "actor": actor, "action": "RotateSecret",
                                          "resource": "source_token", "new_version": int(new),
                                          "previous_version": int(old),
                                          "previous_version_state": "ENABLED" if keep_old else "REVOKED"})

    def audit(self, stream, record):
        path = self.dir / "logs" / f"{stream}.jsonl"
        path.parent.mkdir(exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record) + "\n")

    def ticket(self, name, text):
        path = self.dir / "tickets" / f"{name}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text.strip() + "\n", "utf-8", newline="\n")

    def run(self, day, at="02:00:00"):
        """Run the committed pipeline code in its own process, as the scheduler would."""
        day = day if isinstance(day, str) else day.isoformat()
        now = (date.fromisoformat(day) + timedelta(days=1)).isoformat() + "T" + at
        env = {**os.environ, "PARCELFLOW_SECRETS": str(self.private / "secrets.json"), "PYTHONDONTWRITEBYTECODE": "1",
               "PARCELFLOW_SOURCE_URL": f"http://127.0.0.1:{self.server.server_port}"}
        done = subprocess.run([sys.executable, "-m", "parcelflow.run", "--workspace", str(self.dir),
                               "--date", day, "--now", now], cwd=self.repo, env=env, capture_output=True, text=True)
        if done.returncode not in (0, 1) or done.stderr:
            raise RuntimeError(f"pipeline process broke: {done.stderr[-800:]}")
        return done.returncode

    def run_days(self, first, count):
        first = date.fromisoformat(first) if isinstance(first, str) else first
        for i in range(count):
            self.run(first + timedelta(days=i))
        return first + timedelta(days=count)

    def alerts(self):
        path = self.dir / "alerts/alerts.jsonl"
        return [json.loads(line) for line in path.read_text("utf-8").splitlines()] if path.exists() else []

    def finish(self, rule, truth):
        """Hand over one alert as the signal and keep the answer key out of the incident folder."""
        fired = [a for a in self.alerts() if a["rule"] == rule]
        self.server.shutdown()
        if not fired:
            raise RuntimeError(f"{self.dir.name}: {rule} never fired; alerts={[a['rule'] for a in self.alerts()]}")
        (self.dir / "signal.json").write_text(json.dumps(fired[-1], indent=2) + "\n", "utf-8", newline="\n")
        (self.private.parent / f"{self.dir.name}.truth.json").write_text(json.dumps(truth, indent=2), "utf-8")


class PlainFolder:
    """A folder for incidents written by hand rather than produced by the pipeline."""

    def __init__(self, root, name, seed=None):
        self.dir, self.private = Path(root) / name, Path(root) / ".private"
        if self.dir.exists():
            shutil.rmtree(self.dir, onexc=_force_remove)
        self.dir.mkdir(parents=True)
        self.private.mkdir(exist_ok=True)

    def put(self, path, content):
        target = self.dir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content if isinstance(content, str) else json.dumps(content, indent=2), "utf-8", newline="\n")

    def truth(self, answer):
        (self.private / f"{self.dir.name}.truth.json").write_text(json.dumps(answer, indent=2), "utf-8")


def _force_remove(func, path, _exc):
    os.chmod(path, 0o700)
    func(path)
