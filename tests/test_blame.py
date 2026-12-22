"""When is a change to blame? General rules, on examples that are not in the lab."""
import json
import subprocess
import sys

from faultline.agent import investigate
from faultline.evidence import load
from tests.helpers import FolderCase


class Bench(FolderCase):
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


class BlameTest(Bench):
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


class TellTaleTest(Bench):
    """Causes that are not simply 'the last change before the failure'."""

    def test_a_slow_climb_starts_where_it_starts(self):
        rows = [f"2026-10-{d:02d}T00:00:00Z,store-1,memory_used_percent,{v}" for d, v in enumerate([40, 41, 40, 42, 41, 40, 52, 66, 81, 96], 1)]
        self.put("m.csv", "time,host,metric,value\n" + "\n".join(rows) + "\n")
        self.put("store-1/server.log", "\n".join(f"2026-10-{d:02d}T00:01:00Z INFO snapshot finished" for d in range(1, 11))
                 + "\n2026-10-10T09:00:00Z ERROR process killed: out of memory\n")
        self.put("signal.json", {"alert": "store-1 is down", "host": "store-1", "fired_at": "2026-10-10T09:01:00Z"})
        self.put("commits.json", [self.change("aaa0010", "store-1/cache.yaml", "memory_ttl_hours: 1", "memory_ttl_hours: 900", when="2026-10-06T12:00:00Z"),
                                  self.change("bbb0011", "store-1/notes.yaml", "owner: a", "owner: b", when="2026-10-09T12:00:00Z")])
        self.assertEqual(self.cause()["ref"], "aaa0010")

    def test_a_library_upgrade_is_blamed_for_a_failure_inside_that_library(self):
        self.history('crashed\nTraceback (most recent call last):\n  File "/srv/loader/main.py", line 9, in go\n    x = arrowlib.open_table(p)\n'
                     '  File "/usr/lib/python3/site-packages/arrowlib/api.py", line 70, in __getattr__\n    raise AttributeError(name)\nAttributeError: open_table')
        self.put("commits.json", [self.change("aaa0020", "loader/requirements.txt", "arrowlib==4.1.0", "arrowlib==5.0.0"),
                                  self.change("bbb0021", "loader/names.py", "def km(a):", "def distance(a):")])
        self.assertEqual(self.cause()["ref"], "aaa0020")

    def test_a_shared_network_setting_links_a_change_to_the_job(self):
        self.history("could not connect: connection timed out (10.9.0.4:6379)")
        self.put("infra/loader.yaml", "name: loader\nnetwork: blue-net\ncache: 10.9.0.4:6379\n")
        self.put("infra/rules.yaml", "rules: []\n")
        self.put("commits.json", [{"commit": "aaa0030", "timestamp": "2026-10-05T12:00:00Z", "message": "Tidy", "files": ["infra/firewall.yaml"],
                                   "diff": "--- a/infra/firewall.yaml\n+++ b/infra/firewall.yaml\n@@ -1,3 +0,0 @@\n-network: blue-net\n-allow_ports: 6379\n-from: jobs"},
                                  self.change("bbb0031", "site/page.html", "<p>a</p>", "<p>b</p>")])
        self.assertEqual(self.cause()["ref"], "aaa0030")

    def test_a_moved_upstream_schedule_is_blamed_for_a_wait_that_times_out(self):
        self.history("sensor timed out waiting for /drop/prices", component="wait_prices")
        self.put("flows/prices.yaml", "pipeline: price_feed\nschedule: '0 9 * * *'\ntasks:\n  put_prices:\n    writes: /drop/prices\n")
        self.put("flows/report.yaml", "pipeline: report\nschedule: '0 4 * * *'\ntasks:\n  wait_prices:\n    reads: /drop/prices\n")
        self.put("commits.json", [self.change("aaa0040", "flows/prices.yaml", "schedule: '0 1 * * *'", "schedule: '0 9 * * *'", hunk="@@ -2 +2 @@"),
                                  self.change("bbb0041", "site/page.html", "<p>a</p>", "<p>b</p>")])
        self.assertEqual(self.cause()["ref"], "aaa0040")

    def test_a_second_run_wakes_an_older_change_that_allowed_duplicates(self):
        lines = []
        for d in range(1, 11):
            for hour in ("04", "07") if d == 10 else ("04",):
                lines += [f"2026-10-{d:02d}T{hour}:00:01Z INFO loader - started", f"2026-10-{d:02d}T{hour}:00:09Z INFO loader - finished table=sales"]
        self.put("app.log", "\n".join(lines) + "\n")
        rows = [f"2026-10-{d:02d}T08:00:00Z,sales,duplicate_rate,{0.5 if d == 10 else 0}\n2026-10-{d:02d}T08:00:00Z,sales,row_count,{800 if d == 10 else 400 + d}" for d in range(1, 11)]
        self.put("m.csv", "time,table,metric,value\n" + "\n".join(rows) + "\n")
        self.put("jobs.yaml", "jobs:\n  loader:\n    writes: sales\n    sql: loader/sales.sql\n")
        self.put("signal.json", {"alert": "sales too high", "table": "sales", "metric": "row_count", "observed": 800, "threshold": 600, "fired_at": "2026-10-10T08:05:00Z"})
        self.put("commits.json", [{"commit": "aaa0050", "timestamp": "2026-10-06T12:00:00Z", "message": "Tidy", "files": ["loader/sales.sql"],
                                   "diff": "--- a/loader/sales.sql\n+++ b/loader/sales.sql\n@@ -1 +0,0 @@\n-DELETE FROM sales WHERE day = :day;"}])
        self.assertEqual(self.cause()["ref"], "aaa0050")

    def test_a_new_kind_of_value_in_the_data_is_named(self):
        for d in range(1, 8):
            rows = [{"id": f"i{d}{i:03d}", "unit": "lb" if d == 7 and i % 4 == 0 else "kg", "weight": 50 + (i * 7 + d) % 9} for i in range(60)]
            self.put(f"inbox/2026-10-{d:02d}.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
        self.put("signal.json", {"alert": "weights look wrong", "fired_at": "2026-10-08T01:00:00Z"})
        self.assertIn("unit share where lb", self.cause()["statement"])


class FalseAlarmTest(Bench):
    def test_a_broken_monitor_is_not_a_broken_table(self):
        log = [f"2026-10-{d:02d}T01:07:00Z INFO loader finished table=sales rows=40{d}" for d in range(1, 9)]
        self.put("loader.log", "\n".join(log) + "\n")
        probe = [f"2026-10-{d:02d}T02:00:00Z INFO checker sales age ok" for d in range(1, 8)] + [
            "2026-10-08T02:00:00Z ERROR checker cannot read sales: login failed for role sales_reader"]
        self.put("checker.log", "\n".join(probe) + "\n")
        self.put("jobs.yaml", "jobs:\n  - name: loader\n    writes: sales\n  - name: checker\n    reads: sales\n")
        self.put("audit.json", [{"timestamp": "2026-10-07T20:00:00Z", "actor": "dba", "action": "DisableRole", "resource": "sales_reader"}])
        self.put("signal.json", {"alert": "sales is stale", "table": "sales", "fired_at": "2026-10-08T02:00:01Z"})
        self.assertEqual(self.cause().get("ref"), "DisableRole")
        self.assertEqual(self.report["verdict"]["decision"], "false_alarm")

    def test_a_failure_that_healed_before_anyone_acted(self):
        self.history("api returned HTTP 502 bad gateway")
        with open(self.root / "app.log", "a", encoding="utf-8") as fh:
            fh.write("2026-10-06T05:30:09Z INFO loader - task succeeded rows=506\n")
        rows = [f"2026-10-{d:02d}T04:10:00Z,loader,hours_since_success,{24 if d == 6 else 0.1}" for d in range(1, 7)] + ["2026-10-06T05:31:00Z,loader,hours_since_success,0.1"]
        self.put("m.csv", "time,component,metric,value\n" + "\n".join(rows) + "\n")
        self.put("signal.json", {"alert": "loader is late", "component": "loader", "metric": "hours_since_success", "observed": 24, "threshold": 20, "fired_at": "2026-10-06T04:10:00Z"})
        self.cause()
        self.assertEqual((self.report["verdict"]["decision"], self.report["verdict"]["kind"]), ("false_alarm", "transient"))


class NamedThingTest(Bench):
    def test_the_change_that_edits_the_very_thing_the_error_names_is_blamed(self):
        self.history("cannot find function parseWaybill in module codes")
        self.put("commits.json", [self.change("aaa0060", "shared/codes.js", "function parseWaybill(x) {", "function readWaybill(x) {"),
                                  self.change("bbb0061", "shared/colours.js", "const RED = 1", "const RED = 2", when="2026-10-05T13:00:00Z")])
        self.assertEqual(self.cause()["ref"], "aaa0060")
        self.assertGreaterEqual(self.report["root_cause"]["confidence"], 0.55)

    def test_a_release_note_can_name_the_failing_field(self):
        self.history("insert failed: unknown property palletCount")
        self.put("releases.json", {"releases": [{"service": "scanner", "version": "7.2", "released_at": "2026-10-06T03:00:00Z", "notes": "Send palletCount with each scan"},
                                                {"service": "portal", "version": "3.3", "released_at": "2026-10-06T03:10:00Z", "notes": "New font"}]})
        self.assertEqual(self.cause()["ref"], "7.2")

    def test_ddl_history_is_a_list_of_changes(self):
        rows = [f"2026-10-{d:02d}T08:00:00Z,orders_archive,row_count,{90000 + d if d < 10 else 700}" for d in range(1, 11)]
        self.put("m.csv", "time,table,metric,value\n" + "\n".join(rows) + "\n")
        self.put("sql_history.jsonl", "\n".join(json.dumps(x) for x in [
            {"ts": "2026-10-09T12:00:00Z", "user": "a", "statement": "ALTER TABLE dw.orders_archive SET (retention_days = 7)"},
            {"ts": "2026-10-09T13:00:00Z", "user": "b", "statement": "CREATE VIEW dw.pets AS SELECT 1"}]))
        self.put("signal.json", {"alert": "orders_archive shrank", "table": "orders_archive", "metric": "row_count", "observed": 700, "threshold": 80000, "fired_at": "2026-10-10T08:05:00Z"})
        self.assertIn("retention_days", self.cause()["statement"])

    def test_an_announced_shutdown_is_a_cause(self):
        self.history("GET https://geo.example/v1/lookup 410 Gone")
        self.put("mail/notice.md", "From: Geo support\nDate: 2026-09-01\n\nVersion 1 of the lookup service will be switched off on 2026-10-06.\n")
        self.assertIn("switched off", self.cause()["statement"])

    def test_somebody_elses_unusual_job_can_be_the_cause(self):
        self.history("query gave up after 600 s waiting for slots, 0 of 50 slots free in pool-main", component="nightly_sum")
        with open(self.root / "app.log", "a", encoding="utf-8") as fh:
            fh.write("2026-10-06T03:40:00Z INFO adhoc_991 - query started by research with 900 slots in pool-main\n")
        self.assertIn("adhoc_991", self.cause()["statement"] + self.report["root_cause"]["ref"])

    def test_a_flat_settings_file_belongs_to_the_job_it_is_named_after(self):
        rows = [f"2026-10-{d:02d}T03:00:00Z,route_model,duration_minutes,{30 + d % 3 if d < 10 else 150}" for d in range(1, 11)]
        self.put("m.csv", "time,job,metric,value\n" + "\n".join(rows) + "\n")
        self.put("jobs/route_model.properties", "engine.exec.workers=2\nengine.exec.retries=3\n")
        self.put("commits.json", [{**self.change("aaa0070", "jobs/route_model.properties", "engine.exec.workers=40", "engine.exec.workers=2", when="2026-10-09T12:00:00Z"), "subject": "Tidy"}])
        self.put("signal.json", {"alert": "route_model is slow", "job": "route_model", "metric": "duration_minutes", "observed": 150, "threshold": 60, "fired_at": "2026-10-10T03:10:00Z"})
        self.assertEqual(self.cause()["ref"], "aaa0070")
        self.assertEqual(self.report["failure_domain"], "configuration_change")


class IncomingDataTest(Bench):
    def test_an_empty_delivery_is_a_cause(self):
        for d in range(1, 8):
            self.put(f"inbox/2026-10-{d:02d}.jsonl", "" if d == 7 else "".join(json.dumps({"id": f"i{d}{i:03d}", "qty": 2}) + "\n" for i in range(50)))
        self.put("signal.json", {"alert": "no orders today", "fired_at": "2026-10-08T01:00:00Z"})
        self.assertIn("rows went from a usual 50 to 0", self.cause()["statement"])

    def test_a_value_the_code_does_not_know_is_traced_to_the_data(self):
        self.history("crashed\nTraceback (most recent call last):\n  File \"/srv/loader/run.py\", line 33, in go\n    x = NAMES[row['kind']]\nKeyError: 'DRONE_DROP'")
        for d in range(1, 7):
            self.put(f"inbox/2026-10-{d:02d}.json", [{"id": f"i{d}{i:03d}", "kind": "DRONE_DROP" if d == 6 and i % 8 == 0 else "VAN" if i % 2 else "BIKE"} for i in range(80)])
        self.put("jobs.yaml", "jobs:\n  - name: loader\n    reads: inbox\n")
        self.put("commits.json", [self.change("aaa0080", "loader/run.py", "    log('a')", "    log('b')", hunk="@@ -4 +4 @@")])
        self.assertIn("DRONE_DROP", self.cause()["statement"])
        self.assertEqual(self.report["root_cause"]["type"], "source_change")


class WhatChangedTest(Bench):
    def numbers(self, *tables, days=10):
        rows = ["time,table,metric,value"]
        for name, usual, last in tables:
            rows += [f"2026-10-{d:02d}T05:00:00Z,{name},row_count,{(last if d == days else usual) + d % 3}" for d in range(1, days + 1)]
        self.put("counts.csv", "\n".join(rows) + "\n")
        name, _, last = tables[-1]
        self.put("signal.json", {"alert": f"{name} looks wrong", "table": name, "metric": "row_count", "observed": last, "threshold": 700,
                                 "fired_at": f"2026-10-{days:02d}T05:10:00Z"})

    def test_an_added_sql_comment_changes_nothing(self):
        from faultline.reasoning import changed_lines
        self.assertEqual(changed_lines("--- a/x.sql\n+++ b/x.sql\n@@ -1 +1,2 @@\n+-- owner: the parcel desk\n--- old remark\n select 1"),
                         ["+-- owner: the parcel desk", "--- old remark"])

    def test_a_normal_step_in_between_clears_a_change_further_up(self):
        self.numbers(("raw_scans", 1000, 1000), ("clean_scans", 900, 300))
        self.put("lineage.json", {"edges": [{"from": "raw_scans", "to": "clean_scans"}]})
        self.put("commits.json", [self.change("aaa0100", "models/raw_scans.sql", "select a, b", "select b, a", when="2026-10-09T14:00:00Z"),
                                  self.change("bbb0101", "models/clean_scans.sql", "select x limit 5000", "select x limit 300", when="2026-10-09T12:00:00Z")])
        self.assertEqual(self.cause()["ref"], "bbb0101")

    def test_an_outside_error_that_used_to_be_survived_is_not_the_whole_story(self):
        lines = []
        for d in range(1, 8):
            lines += [f"2026-10-{d:02d}T04:00:02Z WARN puller - partner answered HTTP 502, trying again"]
            lines += [f"2026-10-{d:02d}T04:00:09Z INFO puller - finished rows=9{d}"] if d < 7 else ["2026-10-07T04:00:03Z ERROR puller - giving up after 1 attempts: HTTP 502"]
        self.put("app.log", "\n".join(lines) + "\n")
        self.put("signal.json", {"alert": "puller failed", "component": "puller", "fired_at": "2026-10-07T04:10:00Z"})
        self.put("commits.json", [self.change("aaa0110", "puller/settings.yaml", "attempts: 5", "attempts: 1", when="2026-10-06T12:00:00Z")])
        self.assertEqual(self.cause()["ref"], "aaa0110")

    def test_a_limit_named_in_the_failure_and_lowered_the_day_before(self):
        self.history("export refused: quota exceeded for MaxDailyExports")
        self.put("console.csv", "when,who,what,old,new\n2026-10-05T15:00:00Z,ana,MaxDailyExports,500,50\n2026-10-05T16:00:00Z,raj,LogoColour,red,blue\n")
        self.assertIn("MaxDailyExports went from 500 to 50", self.cause()["statement"])
        self.assertGreaterEqual(self.report["root_cause"]["confidence"], 0.55)

    def test_a_policy_block_is_traced_to_the_policy_change(self):
        self.history("403 blocked by security policy")
        self.put("audit.json", [
            {"time": "2026-10-05T10:00:00Z", "eventName": "UpdateAccessPolicies", "principal": "sec", "resourceName": "org/77/guard"},
            {"time": "2026-10-05T11:00:00Z", "eventName": "UpdateDashboard", "principal": "ops", "resourceName": "boards/9"}])
        self.assertEqual(self.cause().get("ref"), "UpdateAccessPolicies")
        self.assertEqual(self.report["failure_domain"], "auth_connectivity")

    def test_redelivery_and_acknowledgement_belong_together(self):
        from faultline.reasoning import mechanisms
        self.assertTrue(mechanisms("message_redelivery_rate went up") & mechanisms("ackDeadlineSeconds: 5"))

    def test_a_file_that_declares_one_job_belongs_to_that_job(self):
        self.history("crashed: java.lang.NoSuchMethodError: scala.Foo", component="route-job")
        self.put("infra/batch.yaml", "pool: batch\nruntime: '3.1'\njobs:\n  - name: route-job\n    writes: routes\n")
        self.put("commits.json", [self.change("aaa0120", "infra/batch.yaml", "runtime: '2.9'", "runtime: '3.1'")])
        self.cause()
        location = next(t for t in self.report["hypotheses"][0]["tests"] if t["name"] == "location")
        self.assertGreater(location["points"], 0)

    def test_failure_classes_are_read_from_everyday_wording(self):
        for message, wanted in (("could not translate host name db.internal to address", "auth_connectivity"),
                                ("password authentication failed for user reader", "auth_connectivity"),
                                ("insert rejected: no such field: palletCount", "schema_contract")):
            self.history(message)
            self.cause()
            self.assertEqual(self.report["failure_domain"], wanted, message)

    def test_a_flag_that_was_switched_is_a_configuration_change(self):
        self.numbers(("fee_lines", 1000, 200))
        self.put("switches.json", {"changes": [{"time": "2026-10-09T12:00:00Z", "flag": "fee_lines.merge-small", "old": "off", "new": "on", "changed_by": "x"}]})
        self.assertIn("fee_lines.merge-small went from off to on", self.cause()["statement"])
        self.assertEqual(self.report["failure_domain"], "configuration_change")


class RhythmTest(Bench):
    def test_the_first_of_the_month_is_compared_with_other_firsts(self):
        from datetime import date, timedelta
        day, rows = date(2026, 6, 20), ["time,table,metric,value"]
        while day <= date(2026, 10, 1):
            rows.append(f"{day}T05:00:00Z,rent_runs,row_count,{900 if day.day == 1 else 100 + day.day % 4}")
            day += timedelta(days=1)
        self.put("m.csv", "\n".join(rows) + "\n")
        self.put("signal.json", {"alert": "rent_runs high", "table": "rent_runs", "metric": "row_count", "observed": 900, "threshold": 300, "fired_at": "2026-10-01T05:05:00Z"})
        self.cause()
        self.assertEqual(self.report["verdict"]["decision"], "false_alarm")
        self.assertIn("month", json.dumps(self.report["verdict"]))

    def test_work_that_came_late_is_measured_against_its_usual_time(self):
        lines = []
        for d in range(1, 9):
            hour = 9 if d == 8 else 5
            lines += [f"2026-10-{d:02d}T{hour:02d}:0{d % 4}:00Z INFO inbox - received rates_{d}.csv", f"2026-10-{d:02d}T{hour:02d}:2{d % 4}:00Z INFO rate-load - loaded rates rows=9{d}"]
        self.put("app.log", "\n".join(lines) + "\n")
        self.put("flow.yaml", "steps:\n  - name: inbox\n    writes: rate-files\n  - name: rate-load\n    reads: rate-files\n    writes: rates\n")
        self.put("signal.json", {"alert": "rates not ready by 07:00", "table": "rates", "fired_at": "2026-10-08T07:00:00Z"})
        said = self.cause().get("statement", "")
        self.assertEqual(self.report["verdict"]["decision"], "real_incident")
        self.assertIn("inbox", said)
        self.assertIn("09:00", said)

    def test_a_date_written_another_way_is_a_data_change(self):
        for d in range(1, 8):
            when = lambda i: f"0{d}.10.2026 {i % 24:02d}:{i % 60:02d}" if d == 7 else f"2026-10-0{d}T{i % 24:02d}:{i % 60:02d}:00Z"
            self.put(f"inbox/2026-10-0{d}.json", [{"id": f"i{d}{i:03d}", "picked": when(i), "qty": 2} for i in range(60)])
        self.put("signal.json", {"alert": "pick times look wrong", "fired_at": "2026-10-08T01:00:00Z"})
        self.assertIn("picked", self.cause().get("statement", ""))
        self.assertEqual(self.report["root_cause"]["type"], "source_change")
