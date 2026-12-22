"""When is a change to blame? General rules, on examples that are not in the lab."""
import json
import subprocess
import sys

from faultline.agent import investigate
from faultline.evidence import load
from tests.helpers import FolderCase


class BlameTest(FolderCase):
    def history(self, failure, days=6, component="loader"):
        lines = []
        for d in range(1, days):
            lines += [f"2026-10-{d:02d}T04:00:01Z INFO {component} - task started",
                      f"2026-10-{d:02d}T04:00:09Z INFO {component} - task succeeded rows=50{d}"]
        lines += [f"2026-10-{days:02d}T04:00:01Z INFO {component} - task started", f"2026-10-{days:02d}T04:00:05Z ERROR {component} - {failure}"]
        self.put("app.log", "\n".join(lines) + "\n")
        self.put("signal.json", {"alert": f"{component} failed", "fired_at": f"2026-10-{days:02d}T04:10:00Z", "component": component})

    def change(self, ref, path, minus, plus, when="2026-10-05T12:00:00Z", message="Small tidy", hunk="@@ -40 +40 @@"):
        return {"commit": ref, "timestamp": when, "message": message, "files": [path],
                "diff": f"--- a/{path}\n+++ b/{path}\n{hunk}\n-{minus}\n+{plus}"}

    def cause(self):
        self.report = investigate(self.root)[0]
        return self.report["root_cause"] or {}

    def test_a_reworded_message_is_not_blamed_for_an_outside_failure(self):
        self.history("warehouse returned: storage quota exceeded for project")
        self.put("commits.json", [self.change("aaa1111", "loader/main.py", "    log('rows stored', n)", "    log('rows saved', n)")])
        self.assertEqual(self.cause()["type"], "condition")
        self.assertIn("quota exceeded", self.report["root_cause"]["statement"])

    def test_a_change_that_bears_on_the_outside_failure_is_blamed(self):
        self.history("container killed: OOMKilled exit code 137")
        self.put("commits.json", [self.change("bbb2222", "loader/deploy.yaml", "    memory: 8Gi", "    memory: 1Gi"),
                                  self.change("ccc3333", "loader/main.py", "    log('a')", "    log('b')")])
        self.assertEqual(self.cause()["ref"], "bbb2222")

    def test_same_file_as_the_stack_trace_is_not_enough(self):
        trace = 'crashed\nTraceback (most recent call last):\n  File "/srv/loader/main.py", line 212, in parse\n    v = int(raw)\nValueError: bad'
        self.history(trace)
        self.put("commits.json", [self.change("ddd4444", "loader/main.py", "TITLE = 'x'", "TITLE = 'y'", hunk="@@ -3 +3 @@")])
        self.cause()
        tests = {t["name"]: t for t in self.report["hypotheses"][0]["tests"]} if self.report["hypotheses"][0]["ref"] == "ddd4444" else {
            t["name"]: t for h in self.report["hypotheses"] if h["ref"] == "ddd4444" for t in h["tests"]}
        self.assertEqual(tests["stack trace"]["points"], 0)

    def test_a_trace_on_the_changed_line_finds_an_old_change(self):
        trace = 'crashed\nTraceback (most recent call last):\n  File "/srv/loader/main.py", line 41, in parse\n    v = int(raw_code)\nValueError: bad'
        self.history(trace)
        self.put("commits.json", [self.change("eee5555", "loader/main.py", "    v = raw_code", "    v = int(raw_code)", when="2026-10-02T12:00:00Z"),
                                  self.change("fff6666", "loader/notes.py", "A = 1", "A = 2")])
        self.assertEqual(self.cause()["ref"], "eee5555")

    def big_change(self, ref, path, lines, when):
        body = "\n".join("+" + l for l in lines)
        return {"commit": ref, "timestamp": when, "message": "Add the service", "files": [path],
                "diff": f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}"}

    def test_the_change_that_wrote_everything_does_not_beat_the_one_that_broke_it(self):
        trace = ('task failed: FileNotFoundError: destination does not exist: out_new\nTraceback (most recent call last):\n'
                 '  File "/srv/loader/main.py", line 50, in publish\n    raise FileNotFoundError(destination)\nFileNotFoundError: out_new')
        self.history(trace)
        code = [f"value_{i} = compute(step_{i}, destination)" for i in range(300)]
        code[49] = "    raise FileNotFoundError(destination)"
        self.put("commits.json", [self.big_change("aaa0001", "loader/main.py", code, "2026-09-20T12:00:00Z"),
                                  self.change("bbb0002", "loader/settings.yaml", "destination: out", "destination: out_new")])
        self.assertEqual(self.cause()["ref"], "bbb0002")

    def test_code_that_calls_a_service_is_not_blamed_when_the_service_fails(self):
        trace = ('warehouse returned HTTP 503 service unavailable\nTraceback (most recent call last):\n'
                 '  File "/srv/loader/main.py", line 41, in send\n    reply = client.post(rows, retries=3)\nHTTPError: 503')
        self.history(trace)
        self.put("commits.json", [self.change("ccc0003", "loader/main.py", "    reply = client.post(rows)",
                                              "    reply = client.post(rows, retries=3)", when="2026-10-02T12:00:00Z")])
        self.assertEqual(self.cause()["type"], "condition")

    def test_a_data_change_does_not_count_itself_as_agreement(self):
        self.test_a_feed_delivered_twice_is_a_cause()
        shared = next(t for t in self.report["hypotheses"][0]["tests"] if t["name"] == "shared details")
        self.assertEqual(shared["points"], 0)

    def test_a_feed_delivered_twice_is_a_cause(self):
        for d in range(1, 8):
            rows = [{"event": f"e{d}{i:03d}", "order": f"o{d}{i:03d}", "qty": 2} for i in range(60)]
            rows += [{**r, "event": "x" + r["event"]} for r in rows] if d == 7 else []
            self.put(f"inbox/2026-10-{d:02d}.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
        self.put("signal.json", {"alert": "too many orders", "fired_at": "2026-10-08T01:00:00Z"})
        self.assertEqual(self.cause().get("type"), "source_change")
        self.assertIn("duplicate_rate", self.report["root_cause"]["statement"])
        self.assertEqual(self.report["failure_domain"], "data_quality")

    def test_an_alert_that_the_old_limit_would_not_raise_is_blamed_on_the_new_limit(self):
        rows = [f"2026-10-{d:02d}T04:00:00Z,orders,row_count,{700 + d}" for d in range(1, 12)]
        self.put("m.csv", "time,entity,metric,value\n" + "\n".join(rows) + "\n")
        self.put("rules.yaml", "rules:\n  - name: orders_low\n    entity: orders\n    minimum: 710\n")
        self.put("signal.json", {"rule": "orders_low", "entity": "orders", "metric": "row_count", "observed": 709, "threshold": 710,
                                 "fired_at": "2026-10-11T04:05:00Z"})
        self.put("commits.json", [self.change("abc7777", "rules.yaml", "    minimum: 300", "    minimum: 710", when="2026-10-04T12:00:00Z")])
        self.assertEqual(self.cause()["ref"], "abc7777")
        self.assertEqual(self.report["root_cause"]["level"], "high")

    def test_airflow_style_timestamps(self):
        self.put("s.log", "[2026-10-09, 01:02:17 UTC] {pod.py:31} ERROR - boom task_id=load_x\n")
        r = load(self.root).of("log")[0]
        self.assertEqual((r.time.hour, r.level, r.component), (1, "ERROR", "load_x"))

    def test_a_cloud_job_is_known_by_its_own_name(self):
        self.put("l.json", [{"timestamp": "2026-10-09T01:00:00Z", "severity": "ERROR", "textPayload": "boom",
                             "resource": {"type": "cloud_run_job", "labels": {"job_name": "load_x"}}}])
        self.assertEqual(load(self.root).of("log")[0].component, "load_x")

    def test_one_broken_incident_does_not_stop_the_next(self):
        self.history("boom")
        code = ("import sys, faultline.__main__ as m\nreal, calls = m.investigate, []\n"
                "def flaky(*a):\n    calls.append(1)\n    if len(calls) == 1: raise IndexError('x')\n    return real(*a)\n"
                "m.investigate = flaky\nsys.exit(m.main(sys.argv[1:]))")
        other = self.root.parent / "second"
        other.mkdir()
        (other / "signal.json").write_text('{"alert": "x", "fired_at": "2026-10-08T01:00:00Z"}')
        out = self.root.parent / "out"
        done = subprocess.run([sys.executable, "-c", code, "investigate", str(self.root), str(other), "--out", str(out)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertTrue((out / "second" / "diagnosis.json").exists())
        first = json.loads((out / "incident" / "diagnosis.json").read_text("utf-8"))
        self.assertEqual(first["verdict"]["decision"], "inconclusive")
        self.assertIn("IndexError", first["missing_evidence"][0])
