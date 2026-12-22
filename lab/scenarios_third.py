"""Third blind set. Written, with its answer keys, after the agent was frozen at tag blind3-frozen.

third-lab-* come from really breaking the pipeline. third-hand-* are written by hand in the shapes a Google Cloud data
team might hand over. Where two failure classes are both fair for an incident, the key lists both.
"""
import json

from .scenarios_heldout import two_quiet_weeks


def contract_tightened(w):
    two_quiet_weeks(w)
    text = (w.repo / "contracts/scan_event.json").read_text("utf-8")
    contract = json.loads(text)
    contract["fields"]["fee"]["type"] = "string"
    w.commit("2026-11-17T08:15:00", "asha", "List the owners", files={"docs/owners.md": "# Owners\n\nData platform team.\n"})
    sha = w.commit("2026-11-17T14:20:00", "chitra", "Align the contract with billing", files={"contracts/scan_event.json": json.dumps(contract, indent=2) + "\n"})
    w.run_days("2026-11-17", 1)
    w.finish("staging_row_count_low", {
        "verdict": "real_incident", "domain": ["schema_contract", "configuration_change"], "root": [sha],
        "summary": "Our own contract now asks for fee as a string. The partner still sends a number, so every row is rejected."})


def wrong_dedupe_key(w):
    two_quiet_weeks(w)
    sha = w.commit("2026-11-17T11:00:00", "ben", "Drop repeated scans earlier", edits={
        "parcelflow/load.py": ('key = row["scan_id"]', 'key = (row["facility_code"], row["scanned_at"][:13])')})
    w.commit("2026-11-17T12:30:00", "dev", "Shorten a comment", edits={
        "config/calendar.toml": ("# Days on which the partner network runs reduced operations.", "# Days with reduced operations.")})
    w.run_days("2026-11-17", 1)
    w.finish("staging_row_count_low", {
        "verdict": "real_incident", "domain": "application_code", "root": [sha],
        "summary": "Rows are now de-duplicated by facility and hour instead of scan id, so most real scans are thrown away."})


def pinned_to_a_dead_secret(w):
    """The secret store did nothing. Our own configuration went back to a revoked version."""
    two_quiet_weeks(w)
    sha = w.commit("2026-11-17T17:05:00", "dev", "Restore the settings from the template", edits={
        "config/pipeline.toml": ("secret_version = 3", "secret_version = 2")})
    w.run_days("2026-11-17", 1)
    w.finish("dashboard_freshness", {
        "verdict": "real_incident", "domain": ["auth_connectivity", "configuration_change"], "root": [sha],
        "summary": "pipeline.toml was set back to secret version 2, which the partner no longer accepts."})


def empty_delivery(w):
    """The partner answers 200 with no rows at all. Nothing fails."""
    two_quiet_weeks(w)
    w.commit("2026-11-17T10:00:00", "asha", "Tidy the README heading", edits={"README.md": ("# parcelflow", "# parcelflow pipeline")})
    w.source.volume = lambda day: 0.0 if day == "2026-11-17" else 1.0
    w.run_days("2026-11-17", 1)
    w.finish("staging_row_count_low", {
        "verdict": "real_incident", "domain": "data_quality", "root": ["landing/scans"],
        "summary": "The partner's API answered normally but returned no scans for the day."})


# ---------------------------------------------------------------- written by hand


def streaming_insert_rejected(f):
    out = []
    for day in range(1, 10):
        for hour in (1, 9, 17):
            out.append({"severity": "INFO", "timestamp": f"2026-12-{day:02d}T{hour:02d}:10:00Z", "resource": {"type": "dataflow_step", "labels": {"job_name": "delivery-events-stream", "step_id": "WriteToBQ"}},
                        "jsonPayload": {"message": "Wrote 4980 rows", "table": "ops.delivery_events"}})
    for minute in (2, 3, 6, 9):
        out.append({"severity": "ERROR", "timestamp": f"2026-12-10T11:{minute:02d}:41Z", "resource": {"type": "dataflow_step", "labels": {"job_name": "delivery-events-stream", "step_id": "WriteToBQ"}},
                    "jsonPayload": {"message": "BigQuery insertAll returned errors: [{\"reason\": \"invalid\", \"location\": \"deliveryWindow\", \"message\": \"no such field: deliveryWindow.\"}]", "table": "ops.delivery_events"}})
    f.put("logs.json", out)
    f.put("topology.yaml", "topic: delivery-events\npipeline: delivery-events-stream\ndestination_table: ops.delivery_events\n")
    f.put("releases.json", {"releases": [
        {"service": "driver-app-backend", "version": "4.18.0", "released_at": "2026-12-10T10:55:00Z", "notes": "Publish deliveryWindow on every delivery event"},
        {"service": "driver-app-backend", "version": "4.17.2", "released_at": "2026-12-03T09:00:00Z", "notes": "Fix a crash on old phones"},
        {"service": "warehouse-ui", "version": "2.9.1", "released_at": "2026-12-10T08:00:00Z", "notes": "New colours"}]})
    f.put("alert.json", {"alert_name": "delivery_events rows dropped", "table": "ops.delivery_events", "fired_at": "2026-12-10T11:15:00Z", "severity": "high"})
    f.truth({"verdict": "real_incident", "domain": "schema_contract", "root": ["4.18.0"],
             "summary": "driver-app-backend 4.18.0 started sending deliveryWindow, a field the BigQuery table does not have."})


def dag_no_longer_imports(f):
    log = []
    for day in range(1, 9):
        log += [f"[2026-12-{day:02d}T06:00:02.000+0000] INFO - DAG hub_costs run started", f"[2026-12-{day:02d}T06:09:40.000+0000] INFO - DAG hub_costs run finished successfully"]
    log += ["[2026-12-08T13:31:07.000+0000] ERROR - Failed to import: /opt/airflow/dags/hub_costs.py", "Traceback (most recent call last):",
            '  File "/opt/airflow/dags/hub_costs.py", line 14, in <module>', "    from utils.money import to_inr", "ImportError: cannot import name 'to_inr' from 'utils.money' (/opt/airflow/dags/utils/money.py)"]
    f.put("composer/airflow-scheduler.log", "\n".join(log) + "\n")
    f.put("composer/dags/hub_costs.py", "from airflow import DAG\nfrom utils.money import to_inr\n\nwith DAG('hub_costs', schedule='0 6 * * *'):\n    load_costs >> build_hub_costs\n")
    f.put("composer/dags/utils/money.py", "RATE = 84\n\n\ndef to_rupees(value):\n    return value * RATE\n")
    f.put("git.log", "commit d4c3b2a19f8e7d6c5b4a39281706f5e4d3c2b1a0\nAuthor: Farah N <farah@acme.example>\nDate:   Tue Dec 8 13:30:12 2026 +0000\n\n    Clearer helper names\n\n"
          "diff --git a/composer/dags/utils/money.py b/composer/dags/utils/money.py\n--- a/composer/dags/utils/money.py\n+++ b/composer/dags/utils/money.py\n@@ -4 +4 @@ RATE = 84\n-def to_inr(value):\n+def to_rupees(value):\n\n"
          "commit 0a1b2c3d4e5f60718293a4b5c6d7e8f901234567\nAuthor: Omar K <omar@acme.example>\nDate:   Tue Dec 8 09:00:00 2026 +0000\n\n    Faster vehicle report\n\n"
          "diff --git a/composer/dags/vehicles.py b/composer/dags/vehicles.py\n--- a/composer/dags/vehicles.py\n+++ b/composer/dags/vehicles.py\n@@ -20 +20 @@\n-    pool='default'\n+    pool='fast'\n")
    f.put("signal.json", {"alert": "hub_costs has no run today", "dag_id": "hub_costs", "fired_at": "2026-12-09T07:00:00Z", "severity": "high"})
    f.truth({"verdict": "real_incident", "domain": "application_code", "root": ["d4c3b2a"],
             "summary": "to_inr was renamed to to_rupees, but hub_costs.py still imports the old name, so the DAG cannot load."})


def another_team_takes_the_slots(f):
    lines = ["timestamp,severity,job_id,user,message"]
    for day in range(1, 10):
        lines.append(f"2026-12-{day:02d}T04:00:05Z,INFO,daily_manifest,svc-manifest,Query finished in {310 + day} s using 400 slots")
    lines += ["2026-12-10T03:41:00Z,INFO,adhoc_7741,analyst-team,Query started: full scan of ops.scan_history (912 TB) with 2000 slots reserved",
              "2026-12-10T04:00:05Z,INFO,daily_manifest,svc-manifest,Query started",
              "2026-12-10T05:00:06Z,ERROR,daily_manifest,svc-manifest,Query exceeded the 3600 s deadline while waiting for slots: 0 of 400 slots available in reservation data-prod"]
    f.put("bigquery_jobs.csv", "\n".join(lines) + "\n")
    f.put("reservation.yaml", "reservations:\n  - name: data-prod\n    slots: 2000\n    used_by: [daily_manifest, analyst-team]\n")
    f.put("alert.json", {"summary": "daily_manifest missed its deadline", "job": "daily_manifest", "starts_at": "2026-12-10T05:01:00Z", "severity": "critical"})
    f.truth({"verdict": "real_incident", "domain": ["cloud_service", "api_dependency", "configuration_change"], "root": ["adhoc_7741"],
             "summary": "An ad-hoc full scan by the analyst team took all 2000 slots, so daily_manifest never got any."})


def partitions_expire(f):
    rows = ["day,table,metric,value"]
    for day in range(1, 15):
        rows.append(f"2026-12-{day:02d}T07:00:00Z,returns_history,row_count,{(1_200_000 + day * 900) if day < 13 else 88_000 + day}")
        rows.append(f"2026-12-{day:02d}T07:00:00Z,returns_today,row_count,{2100 + day % 4}")
    f.put("table_metrics.csv", "\n".join(rows).replace("day,table", "timestamp,table") + "\n")
    f.put("ddl_history.jsonl", "\n".join(json.dumps(x) for x in [
        {"ts": "2026-12-12T16:10:00Z", "user": "cost-review", "statement": "ALTER TABLE analytics.returns_history SET OPTIONS (partition_expiration_days = 30)"},
        {"ts": "2026-12-11T10:00:00Z", "user": "bi-team", "statement": "CREATE VIEW analytics.returns_by_region AS SELECT region, COUNT(*) FROM analytics.returns_today GROUP BY region"}]) + "\n")
    f.put("alert.json", {"rule": "returns_history_shrunk", "table": "returns_history", "metric": "row_count", "observed": 88014, "threshold": 1000000,
                         "fired_at": "2026-12-14T07:05:00Z", "severity": "critical"})
    f.truth({"verdict": "real_incident", "domain": "configuration_change", "root": ["partition_expiration_days"],
             "summary": "A 30-day partition expiry was set on returns_history, so BigQuery deleted everything older."})


def unknown_status_code(f):
    log = []
    for day in range(1, 11):
        log += [f"2026-12-{day:02d} 02:00:00 INFO status_mapper started", f"2026-12-{day:02d} 02:03:10 INFO status_mapper mapped 7{day:02d}1 events"]
        rows = [{"tracking": f"T{day:02d}{i:04d}", "status": "RETURN_TO_SENDER" if day == 11 else ("PICKED_UP", "IN_TRANSIT", "DELIVERED")[i % 3]} for i in range(90)]
        f.put(f"landing/events/2026-12-{day:02d}.json", rows)
    rows = [{"tracking": f"T11{i:04d}", "status": "CUSTOMS_HOLD" if i % 9 == 0 else ("PICKED_UP", "IN_TRANSIT", "DELIVERED")[i % 3]} for i in range(90)]
    f.put("landing/events/2026-12-11.json", rows)
    log += ["2026-12-11 02:00:00 INFO status_mapper started", "2026-12-11 02:00:04 ERROR status_mapper failed", "Traceback (most recent call last):",
            '  File "/srv/status_mapper/run.py", line 33, in map_all', "    out.append(LABELS[event['status']])", "KeyError: 'CUSTOMS_HOLD'"]
    f.put("logs/status_mapper.log", "\n".join(log) + "\n")
    f.put("jobs.yaml", "jobs:\n  - name: status_mapper\n    reads: landing/events\n    writes: event_labels\n")
    f.put("commits.json", [{"sha": "a9f3310", "date": "2026-12-10T12:00:00Z", "author": "ira", "message": "Log the start time", "files": ["status_mapper/run.py"],
                            "diff": "--- a/status_mapper/run.py\n+++ b/status_mapper/run.py\n@@ -8 +8 @@\n-    log('start')\n+    log('started')"}])
    f.put("signal.json", {"alert": "event_labels not updated", "table": "event_labels", "fired_at": "2026-12-11T02:30:00Z", "severity": "high"})
    f.truth({"verdict": "real_incident", "domain": ["data_quality", "schema_contract"], "root": ["CUSTOMS_HOLD"],
             "summary": "The source started sending a new status, CUSTOMS_HOLD, that the mapper has no label for."})


def vendor_retires_endpoint(f):
    log = []
    for day in range(1, 15):
        log.append(f"2026-12-{day:02d}T05:30:00Z INFO fuel-price-sync GET https://api.fuelwatch.example/v1/prices 200 items=412")
    log += ["2026-12-15T05:30:00Z ERROR fuel-price-sync GET https://api.fuelwatch.example/v1/prices 410 Gone"]
    f.put("fuel-price-sync.log", "\n".join(log) + "\n")
    f.put("fuel-price-sync.env", "BASE_URL=https://api.fuelwatch.example/v1\nTARGET_TABLE=fuel_prices\n")
    f.put("mail/2026-11-02-vendor.md", "From: FuelWatch support\nDate: 2026-11-02\n\nWe will retire version 1 of the prices API on 2026-12-15. Please move to /v2/prices before then.\n")
    f.put("past_incidents/INC-77.md", "# INC-77 fuel prices late\nRoot cause: the vendor's API was slow during an outage.\nResolution: retried.\n")
    f.put("alert.json", {"name": "fuel_prices is stale", "table": "fuel_prices", "fired_at": "2026-12-15T08:00:00Z", "severity": "medium"})
    f.truth({"verdict": "real_incident", "domain": "api_dependency", "root": ["410|version 1"],
             "summary": "The vendor switched off version 1 of its API, as its mail of 2 November announced. We still call it."})


def config_key_renamed(f):
    events = [f"2026-12-{day:02d}T09:00:00Z Normal Started pod/label-printer-{day} Started container label-printer" for day in range(3, 10)]
    events += ["2026-12-10T09:12:00Z Normal Pulled pod/label-printer-10 Container image \"label-printer:3.2\" already present on machine",
               "2026-12-10T09:12:03Z Warning BackOff pod/label-printer-10 Back-off restarting failed container label-printer (CrashLoopBackOff)"]
    f.put("k8s/events.log", "\n".join(events) + "\n")
    f.put("k8s/label-printer-10.log", "2026-12-10T09:12:01Z INFO starting label-printer 3.2\n2026-12-10T09:12:02Z ERROR startup failed: required environment variable QUEUE_HOST is not set\n")
    f.put("k8s/configmap.yaml", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: label-printer\ndata:\n  PRINT_QUEUE_HOST: queue.internal\n  RETRIES: '3'\n")
    f.put("k8s/changes.json", [
        {"change_id": "9012", "applied_at": "2026-12-10T09:10:30Z", "applied_by": "platform-bot", "object": "configmap/label-printer", "diff": "-  QUEUE_HOST: queue.internal\n+  PRINT_QUEUE_HOST: queue.internal"},
        {"change_id": "9007", "applied_at": "2026-12-10T07:00:00Z", "applied_by": "platform-bot", "object": "ingress/portal", "diff": "-  host: portal.acme.example\n+  host: my.acme.example"}])
    f.put("alert.json", {"alertname": "KubePodCrashLooping", "labels": {"container": "label-printer", "severity": "warning"}, "startsAt": "2026-12-10T09:20:00Z"})
    f.truth({"verdict": "real_incident", "domain": "configuration_change", "root": ["9012"],
             "summary": "The config map key QUEUE_HOST was renamed to PRINT_QUEUE_HOST. The program still asks for QUEUE_HOST."})


def spark_job_slows_down(f):
    points = [{"time": f"2026-12-{day:02d}T03:00:00Z", "job": "lane_forecast", "metric": "duration_minutes", "value": v} for day, v in enumerate([41, 40, 43, 42, 41, 40, 42, 44, 41, 187], 1)]
    points += [{"time": f"2026-12-{day:02d}T03:00:00Z", "job": "lane_forecast", "metric": "input_gb", "value": 120 + day % 3} for day in range(1, 11)]
    f.put("metrics.json", {"metrics": points})
    f.put("spark/lane_forecast.conf", "spark.app.name=lane_forecast\nspark.sql.shuffle.partitions=4\nspark.executor.instances=20\n")
    f.put("commits.json", {"commits": [
        {"hash": "77fe210", "commit": "77fe210", "when": "2026-12-09T13:00:00Z", "who": "sam", "subject": "Copy settings from the small job", "files": ["spark/lane_forecast.conf"],
         "diff": "--- a/spark/lane_forecast.conf\n+++ b/spark/lane_forecast.conf\n@@ -2 +2 @@\n-spark.sql.shuffle.partitions=400\n+spark.sql.shuffle.partitions=4"},
        {"commit": "5512ab9", "when": "2026-12-09T15:00:00Z", "who": "lee", "subject": "Add a unit test", "files": ["tests/test_lane.py"], "diff": "--- a/tests/test_lane.py\n+++ b/tests/test_lane.py\n@@ -0,0 +1 @@\n+def test_lane(): assert True"}]})
    f.put("alert.json", {"alert": "lane_forecast is over its time limit", "job": "lane_forecast", "metric": "duration_minutes", "observed": 187, "threshold": 90,
                         "fired_at": "2026-12-10T06:10:00Z", "severity": "high"})
    f.truth({"verdict": "real_incident", "domain": "configuration_change", "root": ["77fe210"],
             "summary": "Shuffle partitions went from 400 to 4, so the same input now takes more than four times as long."})


def one_bundle(f):
    """Everything in one JSON document with its own names for things."""
    logs = [{"at": f"2026-12-{day:02d}T23:05:00Z", "service": "pod-archiver", "level": "info", "message": f"archived {880 + day} proof-of-delivery images"} for day in range(1, 9)]
    logs += [{"at": "2026-12-09T23:05:01Z", "service": "pod-archiver", "level": "error", "message": "404 The specified bucket does not exist: acme-pod-archive-stg"}]
    f.put("incident_bundle.json", {
        "incident_id": "HX-2041", "opened_at": "2026-12-09T23:30:00Z", "signal": {"title": "No proof-of-delivery images archived", "service": "pod-archiver", "severity": "high", "time": "2026-12-09T23:30:00Z"},
        "related_logs": logs,
        "configuration": {"pod-archiver": {"ARCHIVE_BUCKET": "acme-pod-archive-stg", "BATCH": 200}},
        "recent_changes": [
            {"id": "REL-330", "time": "2026-12-09T16:00:00Z", "service": "pod-archiver", "description": "Release 5.4", "diff": "- ARCHIVE_BUCKET: acme-pod-archive\n+ ARCHIVE_BUCKET: acme-pod-archive-stg"},
            {"id": "REL-329", "time": "2026-12-09T15:00:00Z", "service": "courier-app", "description": "Release 9.1", "diff": "- THEME: light\n+ THEME: dark"}],
        "historical_incidents": [{"id": "HX-1800", "title": "pod-archiver slow", "root_cause": "Batch size too large", "resolution": "Reduced batch size"}]})
    f.truth({"verdict": "real_incident", "domain": "configuration_change", "root": ["REL-330"],
             "summary": "Release 5.4 pointed the archiver at the staging bucket, which does not exist in production."})


def window_of_maintenance(f):
    log = [f"2026-12-{day:02d}T{h:02d}:00:00Z INFO sorter-gateway heartbeat ok" for day in range(5, 12) for h in (0, 6, 12, 18)]
    log += ["2026-12-12T01:05:00Z WARN sorter-gateway connection to sorter-plc refused", "2026-12-12T01:35:00Z WARN sorter-gateway connection to sorter-plc refused"]
    f.put("sorter-gateway.log", "\n".join(log) + "\n")
    f.put("maintenance.yaml", "windows:\n  - system: sorter-plc\n    from: 2026-12-12T01:00:00Z\n    until: 2026-12-12T03:00:00Z\n    reason: planned firmware update\n"
                              "  - system: badge-readers\n    from: 2026-12-20T01:00:00Z\n    until: 2026-12-20T03:00:00Z\n    reason: planned battery change\n")
    f.put("alert.json", {"alert": "sorter-gateway cannot reach sorter-plc", "component": "sorter-gateway", "fired_at": "2026-12-12T01:40:00Z", "severity": "high"})
    f.truth({"verdict": "false_alarm", "domain": ["data_quality", "auth_connectivity", "unclassified", "pipeline", "configuration_change"], "root": ["firmware"],
             "summary": "The sorter controller is offline for a planned firmware update until 03:00."})


def cannot_tell(f):
    """An alert, healthy logs from something else, and a change to something else. The honest answer is that this is not enough."""
    f.put("alert.json", {"alert": "claims_summary looks wrong", "table": "claims_summary", "fired_at": "2026-12-09T09:00:00Z", "severity": "medium", "description": "A user says the totals on claims_summary look too low"})
    f.put("web.log", "\n".join(f"2026-12-{day:02d}T08:00:00Z INFO web-portal served 90{day} pages" for day in range(1, 10)) + "\n")
    f.put("commits.json", [{"sha": "e01d9c4", "date": "2026-12-08T10:00:00Z", "author": "kim", "message": "New icon", "files": ["web/icon.svg"], "diff": "--- a/web/icon.svg\n+++ b/web/icon.svg\n@@ -1 +1 @@\n-<svg a/>\n+<svg b/>"}])
    f.truth({"verdict": "inconclusive", "domain": "unclassified", "root": [],
             "summary": "Nothing handed over concerns claims_summary. The agent should say so and list what it needs."})


for _written in (streaming_insert_rejected, dag_no_longer_imports, another_team_takes_the_slots, partitions_expire, unknown_status_code,
                 vendor_retires_endpoint, config_key_renamed, spark_job_slows_down, one_bundle, window_of_maintenance, cannot_tell):
    _written.by_hand = True

SCENARIOS = {
    "third-lab-01-rows": contract_tightened,
    "third-lab-02-rows": wrong_dedupe_key,
    "third-lab-03-stale": pinned_to_a_dead_secret,
    "third-lab-04-rows": empty_delivery,
    "third-hand-01-delivery": streaming_insert_rejected,
    "third-hand-02-costs": dag_no_longer_imports,
    "third-hand-03-manifest": another_team_takes_the_slots,
    "third-hand-04-returns": partitions_expire,
    "third-hand-05-labels": unknown_status_code,
    "third-hand-06-fuel": vendor_retires_endpoint,
    "third-hand-07-printer": config_key_renamed,
    "third-hand-08-forecast": spark_job_slows_down,
    "third-hand-09-bundle": one_bundle,
    "third-hand-10-sorter": window_of_maintenance,
    "third-hand-11-claims": cannot_tell,
}
