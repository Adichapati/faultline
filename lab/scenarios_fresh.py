"""Second blind set. Written, with its answer keys, after the agent was frozen at tag blind2-frozen.

It was drawn from the event's official failure classes, with other faults, platforms and file formats than the first set.
fresh-lab-* come from really breaking the pipeline. fresh-hand-* are written by hand.
Where two failure classes are both fair for an incident, the key lists both.
"""
import json

from .scenarios_heldout import two_quiet_weeks


def reference_file_repeated(w):
    """A reference file is overwritten with every site listed three times, so a join triples the facts."""
    two_quiet_weeks(w)
    path = w.dir / "reference/facilities.csv"
    header, *rows = path.read_text("utf-8").splitlines()
    path.write_text("\n".join([header, *rows, *rows, *rows]) + "\n", "utf-8", newline="\n")
    w.audit("storage_audit", {"time": "2026-11-12T08:30:00Z", "actor": "ben", "action": "ObjectWrite", "resource": "reports/weekly.csv", "bytes": 1840})
    w.audit("storage_audit", {"time": "2026-11-17T18:22:41Z", "actor": "site-registry-sync", "action": "ObjectOverwrite",
                              "resource": "reference/facilities.csv", "previous_rows": len(rows), "new_rows": 3 * len(rows)})
    w.run_days("2026-11-17", 1)
    w.finish("mart_revenue_out_of_range", {
        "verdict": "real_incident", "domain": "data_quality", "root": ["ObjectOverwrite"],
        "summary": "facilities.csv was overwritten with every site listed three times, so the join tripled most shipments."})


def rerun_appends(w):
    """The clean-up step was dropped five days ago. Nothing shows until a day is run a second time."""
    two_quiet_weeks(w, 2)
    sha = w.commit("2026-11-12T12:00:00", "asha", "Trim the fact model", edits={
        "sql/fact_shipments.sql": ("DELETE FROM fact_shipments WHERE run_date = :run_date;\n", "")})
    w.run_days("2026-11-12", 6)
    w.run("2026-11-17", at="05:30:00")
    w.finish("mart_revenue_out_of_range", {
        "verdict": "real_incident", "domain": ["sql_transformation", "pipeline"], "root": [sha],
        "summary": "The model no longer clears the day before inserting, so the second run of 17 November doubled it."})


def extract_size_limit(w):
    two_quiet_weeks(w)
    sha = w.commit("2026-11-17T09:40:00", "chitra", "Tighten limits", edits={
        "config/pipeline.toml": ("max_file_kb = 256", "max_file_kb = 0.5")})
    w.commit("2026-11-17T10:05:00", "ben", "Fix a typo in the loader docstring", edits={
        "parcelflow/load.py": ("Validate landed files against their contract", "Check landed files against their contract")})
    w.run_days("2026-11-17", 1)
    w.finish("dashboard_freshness", {
        "verdict": "real_incident", "domain": "configuration_change", "root": [sha],
        "summary": "max_file_kb went from 256 to 0.5, so the normal extract is refused."})


def outage_that_healed(w):
    """The partner was down at 02:00. The 03:30 retry worked before anyone looked."""
    two_quiet_weeks(w)
    down = {"now": True}
    w.source.outage = lambda day, count: 503 if down["now"] and day == "2026-11-17" else None
    w.run_days("2026-11-17", 1)
    down["now"] = False
    w.run("2026-11-17", at="03:30:00")
    w.finish("dashboard_freshness", {
        "verdict": "false_alarm", "domain": "api_dependency", "root": ["503"],
        "summary": "A short partner outage. The next run succeeded on its own and the dashboard is up to date."})


# ---------------------------------------------------------------- written by hand


def iam_binding_removed(f):
    """Cloud logging, one JSON object per line. An access clean-up removes a role a nightly job needs."""
    lines, table = [], "projects/acme-data/datasets/finance/tables/invoices"
    for day in range(1, 12):
        lines += [{"timestamp": f"2026-12-{day:02d}T03:15:02.113Z", "severity": "INFO", "resource": {"type": "cloud_function", "labels": {"function_name": "invoice-loader"}},
                   "textPayload": "Function execution started"},
                  {"timestamp": f"2026-12-{day:02d}T03:15:44.870Z", "severity": "INFO", "resource": {"type": "cloud_function", "labels": {"function_name": "invoice-loader"}},
                   "textPayload": f"inserted {2100 + 7 * day} rows into finance.invoices"}]
    lines += [{"timestamp": "2026-12-12T03:15:02.090Z", "severity": "INFO", "resource": {"type": "cloud_function", "labels": {"function_name": "invoice-loader"}}, "textPayload": "Function execution started"},
              {"timestamp": "2026-12-12T03:15:06.412Z", "severity": "ERROR", "resource": {"type": "cloud_function", "labels": {"function_name": "invoice-loader"}},
               "textPayload": "google.api_core.exceptions.Forbidden: 403 Access Denied: Table acme-data:finance.invoices: Permission bigquery.tables.updateData denied on table acme-data:finance.invoices (or it may not exist)."}]
    f.put("logs/functions.ndjson", "\n".join(json.dumps(x) for x in lines) + "\n")
    f.put("logs/activity.ndjson", "\n".join(json.dumps(x) for x in [
        {"timestamp": "2026-12-08T10:02:00Z", "protoPayload": {"methodName": "storage.buckets.update", "resourceName": "projects/_/buckets/acme-marketing-assets",
         "authenticationInfo": {"principalEmail": "design@acme.example"}}},
        {"timestamp": "2026-12-11T16:48:19Z", "protoPayload": {"methodName": "SetIamPolicy", "resourceName": "projects/acme-data/datasets/finance",
         "authenticationInfo": {"principalEmail": "access-review@acme.example"},
         "serviceData": {"policyDelta": {"bindingDeltas": [{"action": "REMOVE", "role": "roles/bigquery.dataEditor", "member": "serviceAccount:invoice-loader@acme-data.iam.gserviceaccount.com"}]}}}},
    ]) + "\n")
    f.put("functions/invoice-loader/deploy.yaml", "name: invoice-loader\nruntime: python311\nschedule: '15 3 * * *'\ndestination: finance.invoices\nservice_account: invoice-loader@acme-data.iam.gserviceaccount.com\n")
    f.put("alert.json", {"incident": {"policy_name": "Invoices not refreshed", "condition_name": "finance.invoices age", "started_at": "2026-12-12T05:00:00Z",
                                      "resource_name": "finance.invoices", "severity": "critical", "summary": "finance.invoices has not been updated for 25 hours"}})
    f.truth({"verdict": "real_incident", "domain": "auth_connectivity", "root": ["SetIamPolicy"],
             "summary": "An access review removed roles/bigquery.dataEditor from the loader's service account the evening before."})


def dbt_column_renamed(f):
    """dbt text log, and the history as plain `git log -p` output."""
    log = []
    for day in range(1, 8):
        log += [f"2026-12-{day:02d} 04:00:11.204 [info ] 1 of 3 START sql table model analytics.stg_parcels",
                f"2026-12-{day:02d} 04:00:19.921 [info ] 1 of 3 OK created sql table model analytics.stg_parcels [CREATE TABLE (88.{day}k rows) in 8.7s]",
                f"2026-12-{day:02d} 04:00:31.350 [info ] 2 of 3 OK created sql table model analytics.fct_transit_time [CREATE TABLE (81.{day}k rows) in 11.4s]",
                f"2026-12-{day:02d} 04:00:39.870 [info ] 3 of 3 OK created sql table model analytics.rpt_transit_weekly [CREATE TABLE (52 rows) in 8.5s]"]
    log += ["2026-12-08 04:00:11.190 [info ] 1 of 3 START sql table model analytics.stg_parcels",
            "2026-12-08 04:00:19.700 [info ] 1 of 3 OK created sql table model analytics.stg_parcels [CREATE TABLE (88.9k rows) in 8.5s]",
            "2026-12-08 04:00:21.377 [error] 2 of 3 ERROR creating sql table model analytics.fct_transit_time [ERROR in 1.7s]",
            "2026-12-08 04:00:21.380 [info ] 3 of 3 SKIP relation analytics.rpt_transit_weekly [SKIP]",
            "2026-12-08 04:00:21.402 [error] Database Error in model fct_transit_time (models/marts/fct_transit_time.sql): Unrecognized name: picked_up_at at [6:22]"]
    f.put("dbt/logs/dbt.log", "\n".join(log) + "\n")
    f.put("dbt/models/staging/stg_parcels.sql", "select\n  parcel_id,\n  pickup_ts as collected_at,\n  delivered_ts as delivered_at\nfrom {{ source('ops', 'parcels') }}\n")
    f.put("dbt/models/marts/fct_transit_time.sql", "select\n  parcel_id,\n  delivered_at,\n  timestamp_diff(\n    delivered_at,\n    picked_up_at, hour) as transit_hours\nfrom {{ ref('stg_parcels') }}\n")
    f.put("dbt/models/marts/rpt_transit_weekly.sql", "select avg(transit_hours) as avg_transit_hours\nfrom {{ ref('fct_transit_time') }}\n")
    f.put("git_log.txt", """commit 5b0e7d19a3c14f6e8b2d7a90c1e3f45a6b7c8d90
Author: Meera S <meera@acme.example>
Date:   Mon Dec 7 14:31:09 2026 +0000

    Use the operations team's wording in staging

diff --git a/dbt/models/staging/stg_parcels.sql b/dbt/models/staging/stg_parcels.sql
index 1d2e3f4..5a6b7c8 100644
--- a/dbt/models/staging/stg_parcels.sql
+++ b/dbt/models/staging/stg_parcels.sql
@@ -3 +3 @@ select
-  pickup_ts as picked_up_at,
+  pickup_ts as collected_at,

commit 81c0aa34be5f60718293a4b5c6d7e8f901234567
Author: Kabir T <kabir@acme.example>
Date:   Mon Dec 7 09:12:44 2026 +0000

    Describe the weekly report

diff --git a/dbt/models/marts/schema.yml b/dbt/models/marts/schema.yml
index 9f8e7d6..0a1b2c3 100644
--- a/dbt/models/marts/schema.yml
+++ b/dbt/models/marts/schema.yml
@@ -4 +4 @@ models:
-    description: weekly
+    description: Average transit time per week
""")
    f.put("signal.json", {"alert": "rpt_transit_weekly was not rebuilt", "table": "rpt_transit_weekly", "fired_at": "2026-12-08T04:30:00Z", "severity": "high"})
    f.truth({"verdict": "real_incident", "domain": ["sql_transformation", "schema_contract"], "root": ["5b0e7d1"],
             "summary": "stg_parcels renamed picked_up_at to collected_at. fct_transit_time still selects the old name."})


def avro_type_change(f):
    """A Java consumer, a stack trace over several lines, and changes as CSV."""
    lines = []
    for day in range(1, 10):
        for hour in (2, 10, 18):
            lines.append(f"2026-12-{day:02d} {hour:02d}:00:03,412 INFO  [consumer-0] c.a.s.TrackingSink - Flushed {5200 + 11 * day + hour} records to tracking_events")
    for minute in (4, 5, 7):
        lines += [f"2026-12-10 09:{minute:02d}:17,088 ERROR [consumer-0] c.a.s.TrackingSink - Failed to process record from topic parcel.tracking.v1",
                  "org.apache.avro.AvroTypeException: Found string, expecting long",
                  "\tat org.apache.avro.io.ResolvingDecoder.doAction(ResolvingDecoder.java:308)",
                  "\tat org.apache.avro.io.ResolvingDecoder.readLong(ResolvingDecoder.java:169)",
                  "\tat com.acme.sink.TrackingSink.decode(TrackingSink.java:88)"]
    f.put("tracking-sink.log", "\n".join(lines) + "\n")
    f.put("changes.csv", "timestamp,system,actor,action,detail\n"
          "2026-12-09T11:20:00Z,grafana,oncall,dashboard_edit,Moved the lag panel to the top row\n"
          "2026-12-10T09:02:51Z,schema-registry,scanner-team,register_schema,subject parcel.tracking.v1-value version 7: field scanned_at changed from long to string\n")
    f.put("schemas/parcel.tracking.v1.avsc", {"type": "record", "name": "Tracking", "fields": [
        {"name": "parcel_id", "type": "string"}, {"name": "scanned_at", "type": "string"}, {"name": "hub", "type": "string"}]})
    f.put("sink.properties", "name=tracking-sink\ntopics=parcel.tracking.v1\ntable=tracking_events\nerrors.tolerance=none\n")
    f.put("alert.json", {"title": "tracking_events ingest stopped", "status": "firing", "startsAt": "2026-12-10T09:20:00Z",
                         "labels": {"severity": "critical", "table": "tracking_events"}, "value": 0, "threshold": 1000})
    f.truth({"verdict": "real_incident", "domain": "schema_contract", "root": ["version 7"],
             "summary": "The producer registered a new schema version that turned scanned_at from long into string."})


def library_upgrade(f):
    log = []
    for day in range(1, 11):
        log += [f"2026-12-{day:02d}T06:10:00Z INFO  route-features job started", f"2026-12-{day:02d}T06:12:31Z INFO  route-features wrote 9{day:02d} feature rows"]
    log += ["2026-12-11T06:10:00Z INFO  route-features job started",
            "2026-12-11T06:10:09Z ERROR route-features job failed", "Traceback (most recent call last):",
            '  File "/app/route_features/build.py", line 57, in <module>', "    main()",
            '  File "/app/route_features/build.py", line 41, in main', "    table = table.append(extra, ignore_index=True)",
            '  File "/usr/local/lib/python3.11/site-packages/pandas/core/generic.py", line 6204, in __getattr__', "    return object.__getattribute__(self, name)",
            "AttributeError: 'DataFrame' object has no attribute 'append'"]
    f.put("job.log", "\n".join(log) + "\n")
    f.put("commits.json", [
        {"id": "c41f0aa", "date": "2026-12-10T13:25:00Z", "author": "renovate", "title": "Update dependencies", "files": ["route_features/requirements.txt"],
         "patch": "--- a/route_features/requirements.txt\n+++ b/route_features/requirements.txt\n@@ -1,2 +1,2 @@\n-pandas==1.5.3\n-numpy==1.24.4\n+pandas==2.2.3\n+numpy==1.26.4"},
        {"id": "0be77d2", "date": "2026-12-10T15:02:00Z", "author": "lena", "title": "Rename a helper", "files": ["route_features/geo.py"],
         "patch": "--- a/route_features/geo.py\n+++ b/route_features/geo.py\n@@ -12 +12 @@\n-def km(a, b):\n+def distance_km(a, b):"}])
    f.put("route_features/build.py", "import pandas as pd\n" + "\n".join(f"# step {i}" for i in range(2, 41)) + "\n    table = table.append(extra, ignore_index=True)\n")
    f.put("signal.json", {"alert": "route-features job failed", "component": "route-features", "fired_at": "2026-12-11T06:15:00Z", "severity": "medium"})
    f.truth({"verdict": "real_incident", "domain": ["api_dependency", "application_code"], "root": ["c41f0aa"],
             "summary": "pandas went from 1.5.3 to 2.2.3, which removed DataFrame.append. build.py still calls it."})


def firewall_rule_removed(f):
    """Terraform, a Dataflow job and a database it can no longer reach."""
    log = []
    for day in range(3, 11):
        log += [{"time": f"2026-12-{day:02d}T00:30:05Z", "severity": "INFO", "job": "billing-sync", "message": "Worker pool started."},
                {"time": f"2026-12-{day:02d}T00:41:00Z", "severity": "INFO", "job": "billing-sync", "message": "Job finished. Wrote ledger_entries."}]
    log += [{"time": "2026-12-11T00:30:05Z", "severity": "INFO", "job": "billing-sync", "message": "Worker pool started."}]
    log += [{"time": f"2026-12-11T00:{m}:10Z", "severity": "ERROR", "job": "billing-sync",
             "message": "org.postgresql.util.PSQLException: The connection attempt failed. java.net.SocketTimeoutException: connect timed out (10.20.0.5:5432)"} for m in (33, 36, 39)]
    f.put("dataflow/job_messages.json", log)
    f.put("infra/network.tf", 'resource "google_compute_firewall" "allow_health_checks" {\n  name    = "allow-health-checks"\n  network = "data-vpc"\n\n  allow {\n    protocol = "tcp"\n    ports    = ["8080"]\n  }\n}\n')
    f.put("infra/dataflow.tf", 'resource "google_dataflow_job" "billing_sync" {\n  name    = "billing-sync"\n  network = "data-vpc"\n\n  parameters = {\n    jdbc_url = "jdbc:postgresql://10.20.0.5:5432/billing"\n    output   = "ledger_entries"\n  }\n}\n')
    f.put("infra/history.json", [
        {"commit": "f10c9b3", "timestamp": "2026-12-10T17:20:00Z", "author": "platform", "message": "Remove unused network rules", "files": ["infra/network.tf"],
         "diff": '--- a/infra/network.tf\n+++ b/infra/network.tf\n@@ -11,12 +10,0 @@\n-resource "google_compute_firewall" "allow_dataflow_sql" {\n-  name    = "allow-dataflow-sql"\n-  network = "data-vpc"\n-\n-  allow {\n-    protocol = "tcp"\n-    ports    = ["5432"]\n-  }\n-  source_tags = ["dataflow"]\n-}'},
        {"commit": "2ad4418", "timestamp": "2026-12-09T10:00:00Z", "author": "platform", "message": "Tag the marketing bucket", "files": ["infra/storage.tf"],
         "diff": '--- a/infra/storage.tf\n+++ b/infra/storage.tf\n@@ -4 +4 @@\n-  labels = {}\n+  labels = { team = "marketing" }'}])
    f.put("alert.json", {"alert": "ledger_entries is stale", "table": "ledger_entries", "fired_at": "2026-12-11T01:30:00Z", "severity": "critical"})
    f.truth({"verdict": "real_incident", "domain": ["auth_connectivity", "configuration_change"], "root": ["f10c9b3"],
             "summary": "The firewall rule that let Dataflow workers reach the database on port 5432 was removed as unused."})


def disk_fills_slowly(f):
    """The change is four days before the failure. The disk fills a little more each day."""
    used, rows, log = [61, 60, 62, 61, 62, 61, 70, 79, 88, 97], [], []
    for day, percent in enumerate(used, 1):
        rows.append(f"2026-12-{day:02d}T00:00:00Z,kafka-broker-1,disk_used_percent,{percent}")
        rows.append(f"2026-12-{day:02d}T00:00:00Z,kafka-broker-1,messages_in_per_second,{410 + day % 3}")
        log.append(f"[2026-12-{day:02d} 00:00:10,004] INFO [Log partition=scans-0, dir=/var/lib/kafka] Rolled new log segment (kafka.log.Log)")
    log += ["[2026-12-10 07:42:51,310] ERROR Error while appending records to scans-0 in dir /var/lib/kafka (kafka.server.LogDirFailureChannel)",
            "java.io.IOException: No space left on device", "[2026-12-10 07:42:51,390] ERROR Shutdown broker because all log dirs in /var/lib/kafka have failed (kafka.log.LogManager)"]
    f.put("metrics.csv", "timestamp,host,metric,value\n" + "\n".join(rows) + "\n")
    f.put("kafka-broker-1/server.log", "\n".join(log) + "\n")
    f.put("kafka-broker-1/topics.yaml", "topics:\n  scans:\n    partitions: 12\n    retention_hours: 336\n  audits:\n    partitions: 3\n    retention_hours: 72\n")
    f.put("changes.json", {"changes": [
        {"id": "CHG-301", "applied_at": "2026-12-06T12:00:00Z", "by": "streaming", "title": "Keep scans for two weeks", "files": ["kafka-broker-1/topics.yaml"],
         "diff": "--- a/kafka-broker-1/topics.yaml\n+++ b/kafka-broker-1/topics.yaml\n@@ -4 +4 @@\n-    retention_hours: 72\n+    retention_hours: 336"},
        {"id": "CHG-305", "applied_at": "2026-12-09T09:30:00Z", "by": "streaming", "title": "Rename a consumer group", "files": ["consumers.yaml"],
         "diff": "--- a/consumers.yaml\n+++ b/consumers.yaml\n@@ -2 +2 @@\n-  group: sink\n+  group: sink-main"}]})
    f.put("alert.json", {"alertname": "BrokerDown", "instance": "kafka-broker-1", "severity": "critical", "startsAt": "2026-12-10T07:45:00Z",
                         "description": "kafka-broker-1 stopped accepting writes"})
    f.truth({"verdict": "real_incident", "domain": "configuration_change", "root": ["CHG-301"],
             "summary": "Retention for the scans topic went from 72 to 336 hours, so the disk grew each day until it was full."})


def announced_load_test(f):
    points = [{"ts": f"2026-12-{day:02d}T{hour:02d}:00:00Z", "subscription": "orders-sub", "metric": "undelivered_messages", "value": 300 + 20 * hour // 6 + day}
              for day in range(1, 9) for hour in (0, 6, 12, 18)]
    points += [{"ts": f"2026-12-09T{hour:02d}:00:00Z", "subscription": "orders-sub", "metric": "undelivered_messages", "value": v} for hour, v in ((0, 311), (6, 322), (12, 48200))]
    f.put("monitoring/points.json", {"points": points})
    f.put("logs/orders-worker.log", "\n".join(f"2026-12-{day:02d}T{hour:02d}:05:00Z INFO orders-worker acked batch from orders-sub" for day in range(1, 10) for hour in (0, 6, 12)) + "\n")
    f.put("docs/change-calendar.md", "# Change calendar\n\n| Date | Owner | What |\n|---|---|---|\n| 2026-12-04 | web | New login page |\n"
          "| 2026-12-09 | performance | Planned load test on orders-sub from 11:00 to 14:00 UTC. A large backlog is expected. |\n")
    f.put("alert.json", {"alert": "orders-sub backlog high", "resource": "orders-sub", "metric": "undelivered_messages", "observed": 48200, "threshold": 5000,
                         "fired_at": "2026-12-09T12:05:00Z", "severity": "high"})
    f.truth({"verdict": "false_alarm", "domain": ["data_quality", "pipeline", "unclassified"], "root": ["load test"],
             "summary": "The backlog comes from a load test announced in the change calendar. Workers kept running."})


def amounts_in_another_currency(f):
    """Daily CSV drops only. No logs, no changes. One region starts sending dollars instead of rupees."""
    for day in range(1, 10):
        out = ["invoice_id,region,amount,currency"]
        for i in range(60):
            region = ("north", "south", "west")[i % 3]
            amount = 4000 + (i * 137 + day * 53) % 3000
            dollars = day == 9 and region == "west"
            out.append(f"INV{day:02d}{i:03d},{region},{amount / 84:.2f},USD" if dollars else f"INV{day:02d}{i:03d},{region},{amount:.2f},INR")
        f.put(f"drops/invoices_2026-12-{day:02d}.csv", "\n".join(out) + "\n")
    f.put("alert.json", {"alert": "Daily invoice total is low", "dataset": "drops/invoices", "metric": "amount_total", "observed": 224000, "threshold": 300000,
                         "fired_at": "2026-12-10T01:00:00Z", "severity": "medium"})
    f.truth({"verdict": "real_incident", "domain": "data_quality", "root": ["currency"],
             "summary": "A third of the rows on 9 December are in USD instead of INR. The totals add the two together."})


def upstream_schedule_moved(f):
    """The failing job is untouched. A different team's job now runs after it instead of before it."""
    log = []
    for day in range(1, 10):
        log += [f"[2026-12-{day:02d}T01:20:00.000+0000] {{taskinstance.py:1157}} INFO - dag=manifest_export task=write_manifest state=success",
                f"[2026-12-{day:02d}T02:00:03.120+0000] {{taskinstance.py:1157}} INFO - dag=customs_report task=wait_for_manifest state=success"]
    log += ["[2026-12-10T02:00:03.090+0000] {filesystem.py:64} INFO - dag=customs_report task=wait_for_manifest Poking for file /data/manifest/2026-12-10/_SUCCESS",
            "[2026-12-10T03:00:04.310+0000] {taskinstance.py:1824} ERROR - dag=customs_report task=wait_for_manifest Task failed with exception airflow.exceptions.AirflowSensorTimeout: Sensor has timed out; run duration of 3600 seconds exceeds the specified timeout of 3600.",
            "[2026-12-10T03:00:05.010+0000] {taskinstance.py:1157} INFO - dag=customs_report task=build_report state=upstream_failed",
            "[2026-12-10T05:20:00.000+0000] {taskinstance.py:1157} INFO - dag=manifest_export task=write_manifest state=success"]
    f.put("airflow.log", "\n".join(log) + "\n")
    f.put("dags/manifest_export.yaml", "dag: manifest_export\nschedule: '0 5 * * *'\ntasks:\n  write_manifest:\n    writes: /data/manifest\n")
    f.put("dags/customs_report.yaml", "dag: customs_report\nschedule: '0 2 * * *'\ntasks:\n  wait_for_manifest:\n    reads: /data/manifest\n    timeout: 3600\n  build_report:\n    depends_on: [wait_for_manifest]\n")
    f.put("deployments.yaml", "deployments:\n  - version: '118'\n    deployed_at: 2026-12-09T15:00:00Z\n    team: manifests\n    summary: Run after the night shift closes\n"
          "    files: [dags/manifest_export.yaml]\n    diff: |\n      --- a/dags/manifest_export.yaml\n      +++ b/dags/manifest_export.yaml\n      @@ -2 +2 @@\n      -schedule: '0 1 * * *'\n      +schedule: '0 5 * * *'\n"
          "  - version: '117'\n    deployed_at: 2026-12-08T11:00:00Z\n    team: web\n    summary: Update the footer\n    files: [site/footer.html]\n")
    f.put("signal.json", {"alert": "customs_report did not finish", "dag": "customs_report", "fired_at": "2026-12-10T03:05:00Z", "severity": "high"})
    f.truth({"verdict": "real_incident", "domain": ["pipeline", "configuration_change"], "root": ["118"],
             "summary": "manifest_export moved from 01:00 to 05:00, so the file customs_report waits for at 02:00 is no longer there."})


def pasted_page(f):
    """Everything the on-call engineer had: one page with a pasted log."""
    f.put("incident.md", """# Dataproc job geo-enrich did not finish

Fired at: 2026-12-10T22:40:00Z
Severity: high

The nightly geo-enrich job did not produce geo_enriched_scans. Output so far:

```
2026-12-08T22:00:04Z INFO geo-enrich Cluster create request accepted
2026-12-08T22:31:40Z INFO geo-enrich Job finished, wrote geo_enriched_scans
2026-12-09T22:00:05Z INFO geo-enrich Cluster create request accepted
2026-12-09T22:30:58Z INFO geo-enrich Job finished, wrote geo_enriched_scans
2026-12-10T22:00:04Z INFO geo-enrich Cluster create request accepted
2026-12-10T22:00:09Z ERROR geo-enrich Cluster creation failed: Insufficient 'CPUS' quota. Requested 64.0, available 12.0 in region asia-south1
```

Nobody on the team changed anything as far as we know.
""")
    f.truth({"verdict": "real_incident", "domain": ["cloud_service", "api_dependency"], "root": ["quota"],
             "summary": "The project had too little CPU quota left in asia-south1 to create the cluster. What used it up is not in the evidence."})


def monitor_is_blind(f):
    """The pipeline is healthy. The probe that reports on it lost its access."""
    log = []
    for day in range(1, 11):
        log += [f"2026-12-{day:02d}T01:00:00Z INFO hub-loader start", f"2026-12-{day:02d}T01:07:20Z INFO hub-loader finished table=hub_events rows={15000 + 31 * day}"]
    f.put("logs/hub-loader.log", "\n".join(log) + "\n")
    probe = [f"2026-12-{day:02d}T02:00:00Z INFO freshness-probe hub_events age_hours=0.9 ok" for day in range(1, 10)]
    probe += ["2026-12-10T02:00:00Z ERROR freshness-probe cannot read hub_events: password authentication failed for user \"probe\"",
              "2026-12-10T02:00:01Z WARN freshness-probe hub_events reported as stale because no reading was possible"]
    f.put("logs/freshness-probe.log", "\n".join(probe) + "\n")
    f.put("probe.yaml", "probes:\n  - name: freshness-probe\n    reads: hub_events\n    max_age_hours: 6\n")
    f.put("lineage.yaml", "nodes:\n  - name: hub-loader\n    writes: hub_events\n")
    f.put("vault_audit.json", [{"timestamp": "2026-12-09T20:00:00Z", "actor": "dba", "action": "RotatePassword", "resource": "probe", "detail": "database user probe"}])
    f.put("alert.json", {"alert": "hub_events is stale", "table": "hub_events", "fired_at": "2026-12-10T02:00:01Z", "severity": "critical"})
    f.truth({"verdict": "false_alarm", "domain": "auth_connectivity", "root": ["RotatePassword"],
             "summary": "hub_events was loaded as usual at 01:07. The probe's password had been rotated, so it could not look."})


for _written in (iam_binding_removed, dbt_column_renamed, avro_type_change, library_upgrade, firewall_rule_removed, disk_fills_slowly,
                 announced_load_test, amounts_in_another_currency, upstream_schedule_moved, pasted_page, monitor_is_blind):
    _written.by_hand = True

SCENARIOS = {
    "fresh-lab-01-revenue": reference_file_repeated,
    "fresh-lab-02-revenue": rerun_appends,
    "fresh-lab-03-stale": extract_size_limit,
    "fresh-lab-04-stale": outage_that_healed,
    "fresh-hand-01-invoices": iam_binding_removed,
    "fresh-hand-02-dbt": dbt_column_renamed,
    "fresh-hand-03-tracking": avro_type_change,
    "fresh-hand-04-features": library_upgrade,
    "fresh-hand-05-ledger": firewall_rule_removed,
    "fresh-hand-06-broker": disk_fills_slowly,
    "fresh-hand-07-backlog": announced_load_test,
    "fresh-hand-08-invoices": amounts_in_another_currency,
    "fresh-hand-09-customs": upstream_schedule_moved,
    "fresh-hand-10-page": pasted_page,
    "fresh-hand-11-hub": monitor_is_blind,
}
