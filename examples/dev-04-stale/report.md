# dev-04-stale: Real incident

**Signal:** export_dashboard hours_since_success is 24.009, above the limit of 20 alert_id=dashboard_freshness-2026-11-17 fired_at=2026-11-18T02:00:38Z rule=dashboard_freshness entity=export_dashboard metric=hours_since_success o... [E1]

**Root cause (high confidence, 95%):** A change caused this. In config/pipeline.toml, `page_size = 200` became `page_size = 10` (4378e4368cd3, described as 'Use smaller pages to lower memory use') [E22]

| Question | Answer |
|---|---|
| Real or false alarm | Real incident (95%) |
| Failure domain | API failure, rate limit or dependency issue |
| Severity | SEV1: Work stopped: a step failed outright. It reaches the end of the chain: exports, mart_sla_daily. 9 later steps or tables depend on the failing point. The alert rule marks this as critical. |
| Trouble starts at | ingest_scans |
| Also affected | build_fact_shipments, build_mart_sla, export_dashboard, exports, fact_shipments, landing/scans, load_staging, mart_sla_daily, stg_scans |

## Causal chain

1. 2026-11-17T12:00:00Z In config/pipeline.toml, `page_size = 200` became `page_size = 10` (4378e4368cd3, described as 'Use smaller pages to lower memory use') [E22]
2. 2026-11-18T02:00:01Z ingest_scans logged 'fetched page=40 page_size=10 rows=10' and similar 40 times in this period; the usual count is 7 [E9] [E10]  
   *It shares page_size=10, page_size with the cause.*
3. 2026-11-18T02:00:20Z ingest_scans logged: partner_scan_api returned HTTP 429 for page=41 attempt=1 body={"error": "rate_limited", "detail": "limit is 40 requests per minute"} (4 times) [E2]  
   *It follows from the previous step in the same place.*
4. 2026-11-18T02:00:32Z ingest_scans logged: task failed: SourceError: partner_scan_api still failing after 4 attempts: HTTP 429 [E3]  
   *It follows from the previous step in the same place.*
5. 2026-11-18T02:00:33Z load_staging logged: skipped because upstream failed: ingest_scans [E5]  
   *load_staging depends on ingest_scans.*
6. 2026-11-18T02:00:34Z build_fact_shipments logged: skipped because upstream failed: load_staging [E6]  
   *build_fact_shipments depends on load_staging.*
7. 2026-11-18T02:00:34Z build_mart_sla logged: skipped because upstream failed: build_fact_shipments [E7]  
   *build_mart_sla depends on build_fact_shipments.*
8. 2026-11-18T02:00:38Z The alert fired: export_dashboard hours_since_success is 24.009, above the limit of 20 alert_id=dashboard_freshness-2026-11-17 fired_at=2026-11-18T02:00:38Z rule=dashboard_freshness entity=export_dashboard metric=hour [E1]  
   *This is the signal that started the investigation.*

## Why this verdict

- (+2.5, for a real incident) 7 new kind(s) of failure message appeared, starting with: ingest_scans logged: partner_scan_api returned HTTP 429 for page=41 attempt=1 body={"error": "rate_limited", "detail": "limit is 40 requests per minute"} (4 times) [E2]
- (+1.5, for a real incident) The number behind the alert is 24; the usual value is 0.001. [E20] [E21]

## Causes considered

| | Cause | Share | For | Against |
|---|---|---|---|---|
| H1 | Use smaller pages to lower memory use [E22] | 100% | It falls between the last healthy run (2026-11-17 02:00Z) and the first failure (2026-11-18 02:00Z).; It touches partner_scan_api, which feeds or is the place the trouble starts (ingest_scans).; The change and the failure both mention page_size=10, page_size.; What changed and what failed are both about request rate or quota. | - |
| H2 | ingest_scans logged: partner_scan_api returned HTTP 429 for page=41 attempt=1 body={"error": "rate_limited", "detail"... [E2] | 0% | The message '429' describes a condition outside this pipeline's own code. | An earlier change explains this: Use smaller pages to lower memory use |
| H3 | Import parcelflow pipeline [E24] | 0% | It touches build_fact_shipments, build_mart_sla, contracts/scan_event.json, which feeds or is the place the trouble starts (ingest_scans).; The change and the failure both mention urllib.request.urlopen, urllib.error.httperror, fetch_page, exc.code, ctx.log.; What changed and what failed are both about request rate or quota. | The system still worked at 2026-11-17 02:00Z, 29 days after this change.; This is the first import of the code, not a later change. |
| H4 | Add an owner note to the README [E23] | 0% | It falls between the last healthy run (2026-11-17 02:00Z) and the first failure (2026-11-18 02:00Z). | It only edits documentation, comments or tests.; The failure message says '429'. Nothing in this change bears on that. |
| H5 | Document the task wiring [E27] | 0% | - | The system still worked at 2026-11-17 02:00Z, 21 days after this change.; It only edits documentation, comments or tests.; The failure message says '429'. Nothing in this change bears on that. |
| H6 | Say which SQL file built each table in the README [E28] | 0% | - | The system still worked at 2026-11-17 02:00Z, 7 days after this change.; It only edits documentation, comments or tests.; The failure message says '429'. Nothing in this change bears on that. |

## Similar past incidents

- tickets/INC-0412.md: past cause was "partner_scan_api had an outage in their own region.". The same cause today is **not supported** by the evidence. [E25]
- tickets/INC-0437.md: past cause was "a manual backfill loaded the same day twice.". The same cause today is **not supported** by the evidence. [E26]

## Timeline (UTC)

| Time | What happened |
|---|---|
| 2026-11-17T02:00:03Z | Last healthy run before the failure |
| 2026-11-17T12:00:00Z | Use smaller pages to lower memory use [E22] |
| 2026-11-17T15:20:00Z | Add an owner note to the README [E23] |
| 2026-11-18T02:00:01Z | ingest_scans logged 'fetched page=40 page_size=10 rows=10' and similar 40 times in this period; the usual count is 7 [E9] [E10] |
| 2026-11-18T02:00:20Z | ingest_scans logged: partner_scan_api returned HTTP 429 for page=41 attempt=1 body={"error": "rate_limited", "detail": "limit is 40 requests per minute"} (4 times) [E2] |
| 2026-11-18T02:00:32Z | ingest_scans logged: task failed: SourceError: partner_scan_api still failing after 4 attempts: HTTP 429 [E3] |
| 2026-11-18T02:00:33Z | ingest_scans logged: traceback: Traceback (most recent call last): \| File "&lt;workspace>\repo\parcelflow\ingest.py", line 26, in fetch_page \| with urllib.request.urlopen(request, timeout=src["ti... [E4] |
| 2026-11-18T02:00:33Z | load_staging logged: skipped because upstream failed: ingest_scans [E5] |
| 2026-11-18T02:00:34Z | build_fact_shipments logged: skipped because upstream failed: load_staging [E6] |
| 2026-11-18T02:00:34Z | build_mart_sla logged: skipped because upstream failed: build_fact_shipments [E7] |
| 2026-11-18T02:00:34Z | export_dashboard logged: skipped because upstream failed: build_mart_sla [E8] |
| 2026-11-18T02:00:38Z | export_dashboard hours_since_success changed from a usual 0.001 to 24 [E20] [E21] |
| 2026-11-18T02:00:38Z | build_fact_shipments did not log its usual 'task succeeded: built table=fact_shipments rows=# sql=sql/fact_shipments.sql' [E13] |
| 2026-11-18T02:00:38Z | build_mart_sla did not log its usual 'task succeeded: built table=mart_sla_daily rows=# sql=sql/mart_sla_daily.sql' [E14] |
| 2026-11-18T02:00:38Z | export_dashboard did not log its usual 'task succeeded: published exports/dashboard.json regions=#' [E15] |
| 2026-11-18T02:00:38Z | ingest_scans did not log its usual 'task succeeded: wrote landing/scans/#-#-#.jsonl rows=# pages=#' [E11] |
| 2026-11-18T02:00:38Z | load_staging did not log its usual 'task succeeded: loaded table=stg_scans rows=# rejected=#' [E12] |
| 2026-11-18T02:00:38Z | Signal: dashboard_freshness [E1] |

## Evidence

- **[E1]** `signal.json` #: `{"alert_id": "dashboard_freshness-2026-11-17", "fired_at": "2026-11-18T02:00:38Z", "rule": "dashboard_freshness", "entity": "export_dashboard", "metric": "hours_since_success", "observed": 24.009, "threshold": 20, "severity": "critical", "run_date": "2026-1...`
- **[E2]** `logs/parcelflow.log` L344: `2026-11-18T02:00:20.078Z WARN ingest_scans [run=2026-11-17] partner_scan_api returned HTTP 429 for page=41 attempt=1 body={"error": "rate_limited", "detail": "limit is 40 requests per minute"}`
- **[E3]** `logs/parcelflow.log` L348: `2026-11-18T02:00:32.881Z ERROR ingest_scans [run=2026-11-17] task failed: SourceError: partner_scan_api still failing after 4 attempts: HTTP 429`
- **[E4]** `logs/parcelflow.log` L349: `2026-11-18T02:00:33.400Z ERROR ingest_scans [run=2026-11-17] traceback: Traceback (most recent call last): \| File "&lt;workspace>\repo\parcelflow\ingest.py", line 26, in fetch_page \| with urllib.request.urlopen(request, timeout=src["timeout_s"]) as resp: ...`
- **[E5]** `logs/parcelflow.log` L350: `2026-11-18T02:00:33.465Z WARN load_staging [run=2026-11-17] skipped because upstream failed: ingest_scans`
- **[E6]** `logs/parcelflow.log` L353: `2026-11-18T02:00:34.425Z WARN build_fact_shipments [run=2026-11-17] skipped because upstream failed: load_staging`
- **[E7]** `logs/parcelflow.log` L354: `2026-11-18T02:00:34.533Z WARN build_mart_sla [run=2026-11-17] skipped because upstream failed: build_fact_shipments`
- **[E8]** `logs/parcelflow.log` L355: `2026-11-18T02:00:34.795Z WARN export_dashboard [run=2026-11-17] skipped because upstream failed: build_mart_sla`
- **[E9]** `logs/parcelflow.log` L343: `2026-11-18T02:00:19.392Z INFO ingest_scans [run=2026-11-17] fetched page=40 page_size=10 rows=10`
- **[E10]** `logs/parcelflow.log` L288: `2026-11-17T02:00:03.250Z INFO ingest_scans [run=2026-11-16] fetched page=7 page_size=200 rows=1`
- **[E11]** `logs/parcelflow.log` L289: `2026-11-17T02:00:03.938Z INFO ingest_scans [run=2026-11-16] task succeeded: wrote landing/scans/2026-11-16.jsonl rows=1201 pages=7`
- **[E12]** `logs/parcelflow.log` L292: `2026-11-17T02:00:05.134Z INFO load_staging [run=2026-11-16] task succeeded: loaded table=stg_scans rows=1179 rejected=8`
- **[E13]** `logs/parcelflow.log` L296: `2026-11-17T02:00:06.640Z INFO build_fact_shipments [run=2026-11-16] task succeeded: built table=fact_shipments rows=1179 sql=sql/fact_shipments.sql`
- **[E14]** `logs/parcelflow.log` L298: `2026-11-17T02:00:07.094Z INFO build_mart_sla [run=2026-11-16] task succeeded: built table=mart_sla_daily rows=4 sql=sql/mart_sla_daily.sql`
- **[E15]** `logs/parcelflow.log` L300: `2026-11-17T02:00:07.820Z INFO export_dashboard [run=2026-11-16] task succeeded: published exports/dashboard.json regions=4`
- **[E20]** `metrics/metrics.csv` L88: `2026-11-18T02:00:38Z,2026-11-17,export_dashboard,hours_since_success,24.009`
- **[E21]** `metrics/metrics.csv` L85: `2026-11-17T02:00:09Z,2026-11-16,export_dashboard,hours_since_success,0.001`
- **[E22]** `repo` @4378e4368cd310f2a9f90aff1c418700025e7e78: `Use smaller pages to lower memory use diff --git a/config/pipeline.toml b/config/pipeline.toml index 6f1f5a2..70c6f33 100644 --- a/config/pipeline.toml +++ b/config/pipeline.toml @@ -10 +10 @@ secret_version = 3 -page_size = 200 +page_size = 10`
- **[E23]** `repo` @7c0d08160728c1b1dec0a1b64b4ce8731ba37a60: `Add an owner note to the README diff --git a/README.md b/README.md index f8d9833..cc99034 100644 --- a/README.md +++ b/README.md @@ -3 +3 @@ -Daily parcel-scan pipeline. Runs at 02:00 UTC for the previous day. +Daily parcel-scan pipeline, owned by the data ...`
- **[E24]** `repo` @e3019555e222b00ac01b8d97aec265499e373300: `Import parcelflow pipeline diff --git a/README.md b/README.md new file mode 100644 index 0000000..4cb0efe --- /dev/null +++ b/README.md @@ -0,0 +1,7 @@ +# parcelflow + +Daily parcel-scan pipeline. Runs at 02:00 UTC for the previous day. + +partner_scan_api ...`
- **[E25]** `tickets/INC-0412.md` L1-L7: `# INC-0412 Dashboard stale after partner API outage Opened: 2026-09-14T02:20:00Z Resolved: 2026-09-14T06:05:00Z Severity: high Symptoms: dashboard_freshness fired, ingest_scans failed with HTTP 503 from partner_scan_api. Root cause: partner_scan_api had an ...`
- **[E26]** `tickets/INC-0437.md` L1-L7: `# INC-0437 Revenue out of range Opened: 2026-10-05T02:14:00Z Resolved: 2026-10-05T09:40:00Z Severity: medium Symptoms: mart_revenue_out_of_range fired with revenue above the limit. Root cause: a manual backfill loaded the same day twice. Resolution: deleted...`
- **[E27]** `repo` @69869fc258324669962c48b8ca7a9ce828a08e41: `Document the task wiring diff --git a/docs/wiring.md b/docs/wiring.md new file mode 100644 index 0000000..42ae14d --- /dev/null +++ b/docs/wiring.md @@ -0,0 +1,3 @@ +# Wiring + +Each task declares what it reads and writes in config/pipeline.toml.`
- **[E28]** `repo` @79b7d48d8f52b0950c949351f46a5a0ef269dc83: `Say which SQL file built each table in the README diff --git a/README.md b/README.md index 4cb0efe..f8d9833 100644 --- a/README.md +++ b/README.md @@ -7 +7 @@ partner_scan_api -> ingest_scans -> load_staging -> build_fact_shipments -> buil -Task wiring live...`

## Human decision

**Pending.** No action has been taken and none will be. Options: approve, reject, or send back for more evidence.

---
rules only, no language model. 17 tool calls, 0 model calls, 0 tokens in, 0 out, 1.44 s. faultline 0.1.0.
