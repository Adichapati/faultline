import sqlite3
import unittest
from datetime import datetime, timezone

from faultline.evidence import load
from tests.helpers import FolderCase


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


class LoadTest(FolderCase):
    def one(self, kind):
        found = [r for r in load(self.root).records if r.kind == kind]
        self.assertEqual(len(found), 1, [(r.kind, r.text[:60]) for r in load(self.root).records])
        return found[0]

    def test_plain_log_line(self):
        self.put("app.log", "2026-11-16 07:30:00,250 +0530 ERROR loader - cannot open file\n")
        r = self.one("log")
        self.assertEqual((r.time, r.level, r.component), (utc(2026, 11, 16, 2, 0, 0, 250000), "ERROR", "loader"))
        self.assertEqual((r.source, r.locator), ("app.log", "L1"))

    def test_multi_line_traceback_stays_with_its_log_line(self):
        self.put("app.log", "2026-11-16T02:00:00Z ERROR loader failed\nTraceback (most recent call last):\n"
                            "KeyError: 'weight'\n2026-11-16T02:00:01Z INFO loader done\n")
        first = [r for r in load(self.root).records if r.kind == "log"][0]
        self.assertIn("KeyError: 'weight'", first.text)
        self.assertEqual(first.locator, "L1-L3")

    def test_cloud_logging_export(self):
        self.put("export.json", [{"timestamp": "2026-11-16T02:00:00Z", "severity": "ERROR", "resource": {
            "type": "bigquery_resource", "labels": {"project_id": "acme"}}, "textPayload": "Access Denied: Table t"}])
        r = self.one("log")
        self.assertEqual((r.level, r.component, r.locator), ("ERROR", "bigquery_resource", "#/0"))
        self.assertIn("Access Denied", r.text)

    def test_everything_in_one_json_file(self):
        self.put("incident.json", {
            "alert": {"name": "freshness", "triggered_at": "2026-11-16T02:10:00Z", "threshold": 2, "value": 9},
            "logs": ["2026-11-16T02:00:00Z ERROR loader boom"],
            "commits": [{"sha": "abc1234", "timestamp": "2026-11-15T10:00:00Z", "message": "Change loader",
                         "diff": "-timeout: 30\n+timeout: 3"}],
            "config": {"loader": {"timeout": 3}},
            "past_incidents": [{"id": "INC-1", "root_cause": "bad cert", "resolution": "renewed"}]})
        kinds = sorted(r.kind for r in load(self.root).records)
        self.assertEqual(kinds, ["alert", "change", "config", "log", "ticket"])

    def test_audit_entry_that_changes_something_is_a_change(self):
        self.put("audit.jsonl", '{"time": "2026-11-16T01:00:00Z", "actor": "ops", "action": "RotateSecret", "resource": "tok"}\n'
                                '{"time": "2026-11-16T01:05:00Z", "actor": "ops", "action": "GetSecret", "resource": "tok"}\n')
        self.assertIn("RotateSecret", self.one("change").text)

    def test_config_leaves_know_their_line(self):
        self.put("a.yaml", "jobs:\n  load:\n    depends_on:\n      - pull\n    retries: 3  # attempts\n")
        leaves = {r.fields["key"]: (r.fields["value"], r.locator) for r in load(self.root).records if r.kind == "config"}
        self.assertEqual(leaves["jobs.load.retries"], ("3", "L5"))
        self.assertEqual(leaves["jobs.load.depends_on[0]"], ("pull", "L4"))

    def test_dated_entries_without_a_message_are_not_log_events(self):
        self.put("calendar.toml", '[[events]]\ndate = "2026-11-17"\nname = "Holiday"\n\n[[events]]\ndate = "2026-12-25"\nname = "Xmas"\n')
        self.assertEqual({r.kind for r in load(self.root).records}, {"config"})

    def test_an_audit_entry_reads_as_action_and_resource(self):
        self.put("audit.jsonl", '{"time": "2026-11-16T01:00:00Z", "actor": "ops-bot", "action": "RotateSecret", "resource": "tok"}\n' * 2)
        self.assertEqual(load(self.root).of("change")[0].fields["message"], "RotateSecret on tok by ops-bot")

    def test_metric_rows(self):
        self.put("m.csv", "time,entity,metric,value\n2026-11-16T02:00:00Z,orders,row_count,42\n")
        r = self.one("metric")
        self.assertEqual((r.fields["series"], r.fields["value"], r.locator), ("orders row_count", 42.0, "L2"))

    def test_data_files_are_profiled_not_expanded(self):
        self.put("in/2026-11-16.jsonl", '{"id": 1, "kg": 2}\n{"id": 2, "kg": null}\n')
        store = load(self.root)
        self.assertEqual(store.records, [])
        table = store.datasets[0]
        self.assertEqual((table.rows, table.columns["kg"].nulls), (2, 1))

    def test_git_history_gives_changes_with_their_diff(self):
        (self.root / "repo").mkdir()
        self.git("init", "-q")
        self.put("repo/a.sql", "SELECT 1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "First")
        self.put("repo/a.sql", "SELECT 2\n")
        self.git("commit", "-qam", "Second", when="2026-11-02T10:00:00+00:00")
        sha = self.git("rev-parse", "HEAD")
        change = max((r for r in load(self.root).records if r.kind == "change"), key=lambda r: r.time)
        self.assertEqual(change.time, utc(2026, 11, 2, 10))
        self.assertIn("+SELECT 2", change.text)
        self.assertEqual(change.fields["files"], ["a.sql"])
        self.assertEqual(change.locator, f"@{sha}")
        self.assertNotIn("Meera", change.text)

    def test_hostile_repository_config_does_not_run_programs(self):
        (self.root / "repo").mkdir()
        self.git("init", "-q")
        self.put("repo/a.txt", "x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "First")
        marker = self.root.parent / "pwned"
        evil = f"sh -c 'echo x > \"{marker.as_posix()}\"'"
        for key in ("core.fsmonitor", "diff.external", "core.pager", "log.showSignature", "gpg.program"):
            self.git("config", key, "true" if key == "log.showSignature" else evil)
        load(self.root)
        self.assertFalse(marker.exists())

    def test_database_tables_are_profiled_by_day(self):
        db = sqlite3.connect(self.root / "w.db")
        db.execute("CREATE TABLE t (run_date TEXT, kg REAL)")
        db.executemany("INSERT INTO t VALUES (?,?)", [("2026-11-15", 1), ("2026-11-15", 2), ("2026-11-16", None)])
        db.commit()
        db.close()
        series = {s.name: [p.value for p in s.points] for s in load(self.root).series}
        self.assertEqual(series["t row_count"], [2, 1])
        self.assertEqual(series["t.kg null_rate"], [0, 1])

    def test_secrets_never_reach_a_record(self):
        self.put("app.log", "2026-11-16T02:00:00Z ERROR api password=hunter2pass a@b.com\n")
        self.assertNotIn("hunter2pass", self.one("log").text)

    def test_unreadable_file_is_reported_not_fatal(self):
        (self.root / "blob.bin").write_bytes(bytes(range(256)) * 20)
        self.put("broken.json", '{"a": ')
        store = load(self.root)
        self.assertEqual(sorted(p for p, _ in store.skipped), ["blob.bin"])


if __name__ == "__main__":
    unittest.main()
