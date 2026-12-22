# fifth-lab-03-rows: Real incident

**Signal:** stg_scans row_count is 0, below the limit of 500 alert_id=staging_row_count_low-2026-11-17 fired_at=2026-11-18T02:00:10Z rule=staging_row_count_low entity=stg_scans metric=row_count observed=0 threshold=500 severity=h... [E1]

**Root cause (high confidence, 89%):** The incoming data changed: in landing/scans/2026-11-17.jsonl, due_at null_rate went from a usual 0.00332 to 1 [E6] [E7]

| Question | Answer |
|---|---|
| Real or false alarm | Real incident (82%) |
| Failure domain | Data quality or unexpected source data |
| Severity | SEV2: Work stopped: a step failed outright. It reaches the end of the chain: exports, mart_sla_daily. 8 later steps or tables depend on the failing point. |
| Trouble starts at | landing/scans/&lt;date>.jsonl |
| Also affected | build_fact_shipments, build_mart_sla, export_dashboard, exports, fact_shipments, load_staging, mart_sla_daily, stg_scans |

## Causal chain

1. 2026-11-17T00:00:00Z in landing/scans/2026-11-17.jsonl, due_at null_rate went from a usual 0.00332 to 1 [E6] [E7]
2. 2026-11-18T02:00:10Z The alert fired: stg_scans row_count is 0, below the limit of 500 alert_id=staging_row_count_low-2026-11-17 fired_at=2026-11-18T02:00:10Z rule=staging_row_count_low entity=stg_scans metric=row_count observed=0 thresho [E1]  
   *This is the signal that started the investigation.*

## Why this verdict

- (+1.5, for a real incident) The number behind the alert is 0; the usual value is 1,185. [E2] [E3]

## What is missing

- Confirmation from the data provider that the change was intended.

## Causes considered

| | Cause | Share | For | Against |
|---|---|---|---|---|
| H1 | in landing/scans/2026-11-17.jsonl, due_at null_rate went from a usual 0.00332 to 1 [E6] [E7] | 92% | It falls between the last healthy run (2026-11-17 00:00Z) and the first failure (2026-11-18 02:00Z).; It touches landing/scans/&lt;date>.jsonl, which feeds or is the place the trouble starts (landing/scans/&lt;date>.jsonl). | - |
| H2 | Import parcelflow pipeline [E8] | 0% | It touches build_fact_shipments, build_mart_sla, contracts/scan_event.json, which feeds or is the place the trouble starts (landing/scans/&lt;date>.jsonl).; The change and the failure both mention 500, due_at, jsonl, limit, landing. | The system still worked at 2026-11-17 00:00Z, 29 days after this change.; This is the first import of the code, not a later change. |
| H3 | Document the task wiring [E9] | 0% | - | The system still worked at 2026-11-17 00:00Z, 21 days after this change.; It only edits documentation, comments or tests. |
| H4 | Say which SQL file built each table in the README [E10] | 0% | - | The system still worked at 2026-11-17 00:00Z, 7 days after this change.; It only edits documentation, comments or tests. |

## Timeline (UTC)

| Time | What happened |
|---|---|
| 2026-11-17T00:00:00Z | Last healthy run before the failure |
| 2026-11-18T00:00:00Z | landing/scans/&lt;date>.jsonl due_at null_rate changed from a usual 0.00332 to 1 [E6] [E7] |
| 2026-11-18T02:00:10Z | stg_scans row_count changed from a usual 1,185 to 0 [E2] [E3] |
| 2026-11-18T02:00:10Z | Signal: staging_row_count_low [E1] |
| 2026-11-18T02:00:12Z | another alert fired: fact_shipments row_count is 0, below the limit of 480 alert_id=fact_row_count_low-2026-11-17 fired_at=2026-11-18T02:00:12Z rule=fact_row_cou [E11] |
| 2026-11-18T02:00:12Z | fact_shipments row_count changed from a usual 1,185 to 0 [E4] [E5] |

## Evidence

- **[E1]** `signal.json` #: `{"alert_id": "staging_row_count_low-2026-11-17", "fired_at": "2026-11-18T02:00:10Z", "rule": "staging_row_count_low", "entity": "stg_scans", "metric": "row_count", "observed": 0, "threshold": 500, "severity": "high", "run_date": "2026-11-17", "message": "st...`
- **[E2]** `metrics/metrics.csv` L86: `2026-11-18T02:00:10Z,2026-11-17,stg_scans,row_count,0`
- **[E3]** `metrics/metrics.csv` L80: `2026-11-17T02:00:08Z,2026-11-16,stg_scans,row_count,1217`
- **[E4]** `metrics/metrics.csv` L87: `2026-11-18T02:00:12Z,2026-11-17,fact_shipments,row_count,0`
- **[E5]** `metrics/metrics.csv` L82: `2026-11-17T02:00:08Z,2026-11-16,fact_shipments,row_count,1217`
- **[E6]** `landing/scans/2026-11-17.jsonl` stats:due_at null_rate: `due_at null_rate=1.0`
- **[E7]** `landing/scans/2026-11-16.jsonl` stats:due_at null_rate: `due_at null_rate=0.00479`
- **[E8]** `repo` @e3019555e222b00ac01b8d97aec265499e373300: `Import parcelflow pipeline diff --git a/README.md b/README.md new file mode 100644 index 0000000..4cb0efe --- /dev/null +++ b/README.md @@ -0,0 +1,7 @@ +# parcelflow + +Daily parcel-scan pipeline. Runs at 02:00 UTC for the previous day. + +partner_scan_api ...`
- **[E9]** `repo` @69869fc258324669962c48b8ca7a9ce828a08e41: `Document the task wiring diff --git a/docs/wiring.md b/docs/wiring.md new file mode 100644 index 0000000..42ae14d --- /dev/null +++ b/docs/wiring.md @@ -0,0 +1,3 @@ +# Wiring + +Each task declares what it reads and writes in config/pipeline.toml.`
- **[E10]** `repo` @79b7d48d8f52b0950c949351f46a5a0ef269dc83: `Say which SQL file built each table in the README diff --git a/README.md b/README.md index 4cb0efe..f8d9833 100644 --- a/README.md +++ b/README.md @@ -7 +7 @@ partner_scan_api -> ingest_scans -> load_staging -> build_fact_shipments -> buil -Task wiring live...`
- **[E11]** `alerts/alerts.jsonl` L2: `{"alert_id": "fact_row_count_low-2026-11-17", "fired_at": "2026-11-18T02:00:12Z", "rule": "fact_row_count_low", "entity": "fact_shipments", "metric": "row_count", "observed": 0, "threshold": 480, "severity": "high", "run_date": "2026-11-17", "message": "fac...`

## Human decision

**Pending.** No action has been taken and none will be. Options: approve, reject, or send back for more evidence.

---
rules only, no language model. 17 tool calls, 0 model calls, 0 tokens in, 0 out, 1.37 s. faultline 0.1.0.
