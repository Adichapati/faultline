# parcelflow

Daily parcel-scan pipeline. Runs at 02:00 UTC for the previous day.

partner_scan_api -> ingest_scans -> load_staging -> build_fact_shipments -> build_mart_sla -> export_dashboard

Task wiring lives in `config/pipeline.toml`, alert rules in `config/monitoring.toml`.
