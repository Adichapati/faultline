"""The command as a judge would run it, in its own process with the read-only guard on."""
import hashlib
import json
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

    def test_it_refuses_to_write_inside_the_evidence(self):
        self.put("signal.json", {"alert": "x", "fired_at": "2026-12-06T04:00:00Z"})
        done = self.run_cli("investigate", self.root, "--out", self.root / "out")
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.root / "out").exists())

    def test_a_missing_folder_gives_a_plain_message(self):
        done = self.run_cli("investigate", self.root / "nope")
        self.assertEqual(done.returncode, 2)
        self.assertNotIn("Traceback", done.stderr)
