"""The command as a judge would run it, in its own process with the read-only guard on."""
import hashlib
import json
import os
import subprocess
import sys

from tests.helpers import FolderCase
from tests import test_investigate


def fingerprint(folder):
    return {p.relative_to(folder).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(folder.rglob("*")) if p.is_file()}


class CliTest(FolderCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "faultline", *map(str, args)], capture_output=True, text=True, timeout=60,
                              encoding="utf-8")

    def test_it_writes_the_diagnosis_report_and_trace_and_changes_nothing(self):
        bundle = test_investigate.InvestigateTest.iam_incident(self)
        bundle["logs"][-1]["textPayload"] += " password=hunter2pass contact priya@corp.example"
        self.put("bundle.json", bundle)
        (self.root / "repo").mkdir()
        self.git("init", "-q")
        self.put("repo/a.txt", "x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "First")
        before = fingerprint(self.root)
        out = self.root.parent / "out"
        done = self.run_cli("investigate", self.root, "--out", out)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(fingerprint(self.root), before)
        folder = out / "incident"
        diagnosis = json.loads((folder / "diagnosis.json").read_text("utf-8"))
        self.assertEqual(diagnosis["root_cause"]["ref"], "SetIamPolicy")
        report = (folder / "report.md").read_text("utf-8")
        for eid in diagnosis["causal_chain"][0]["evidence"]:
            self.assertIn(eid, report)
        self.assertIn("No action has been taken", report)
        self.assertTrue((folder / "trace.jsonl").read_text("utf-8").strip())
        everything = "".join(p.read_text("utf-8") for p in folder.iterdir()) + done.stdout
        self.assertNotIn("hunter2pass", everything)
        self.assertNotIn("priya@corp.example", everything)

    def test_the_report_does_not_depend_on_pythons_random_ordering(self):
        """Python shuffles sets differently in every process, so this needs separate processes."""
        steps = ["fetch_rides", "clean_rides", "price_rides", "publish_rides"]
        lines = [f"2026-12-0{d}T03:0{i}:00Z INFO {s} finished rows=50{i}" for d in range(1, 6) for i, s in enumerate(steps)]
        lines += [f"2026-12-06T03:0{i}:00Z ERROR {s} failed: connection reset by peer" for i, s in enumerate(steps)]
        lines += [f"2026-12-06T03:1{i}:00Z INFO {s} finished rows=50{i}" for i, s in enumerate(steps)]
        self.put("jobs.log", "\n".join(lines))
        self.put("alert.json", {"alert": "rides pipeline failed", "job": "fetch_rides", "fired_at": "2026-12-06T03:05:00Z"})
        reports = set()
        for seed in "1234":
            out = self.root.parent / f"out{seed}"
            subprocess.run([sys.executable, "-m", "faultline", "investigate", str(self.root), "--out", str(out)], check=True,
                           capture_output=True, env={**os.environ, "PYTHONHASHSEED": seed})
            report = json.loads((out / self.root.name / "diagnosis.json").read_text("utf-8"))
            del report["usage"]["seconds"]
            reports.add(json.dumps(report))
        self.assertEqual(len(reports), 1)

    def test_it_refuses_to_write_inside_the_evidence(self):
        self.put("signal.json", {"alert": "x", "fired_at": "2026-12-06T04:00:00Z"})
        done = self.run_cli("investigate", self.root, "--out", self.root / "out")
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.root / "out").exists())

    def test_a_missing_folder_gives_a_plain_message(self):
        done = self.run_cli("investigate", self.root / "nope")
        self.assertEqual(done.returncode, 2)
        self.assertNotIn("Traceback", done.stderr)
