"""Incidents used while building the agent. Results on these are not evidence of generality."""


def usual_history(w):
    """Ordinary changes and prior tickets that every incident carries as background."""
    w.commit("2026-10-27T11:03:00", "ben", "Document the task wiring", files={
        "docs/wiring.md": "# Wiring\n\nEach task declares what it reads and writes in config/pipeline.toml.\n"})
    w.ticket("INC-0412", """
# INC-0412 Dashboard stale after partner API outage
Opened: 2026-09-14T02:20:00Z
Resolved: 2026-09-14T06:05:00Z
Severity: high
Symptoms: dashboard_freshness fired, ingest_scans failed with HTTP 503 from partner_scan_api.
Root cause: partner_scan_api had an outage in their own region.
Resolution: re-ran ingest_scans once the partner recovered.
""")
    w.ticket("INC-0437", """
# INC-0437 Revenue out of range
Opened: 2026-10-05T02:14:00Z
Resolved: 2026-10-05T09:40:00Z
Severity: medium
Symptoms: mart_revenue_out_of_range fired with revenue above the limit.
Root cause: a manual backfill loaded the same day twice.
Resolution: deleted the duplicate rows and re-ran build_mart_sla.
""")


def mid_history(w):
    w.commit("2026-11-10T10:21:00", "chitra", "Say which SQL file built each table in the README", edits={
        "README.md": ("Task wiring lives", "Each build log line names its SQL file. Task wiring lives")})


def source_renames_field(w):
    usual_history(w)
    w.run_days("2026-11-03", 7)
    mid_history(w)

    def reshape(day, row):
        if day >= "2026-11-17":
            row["weight_grams"] = round(row.pop("weight_kg") * 1000)
        return row
    w.source.reshape = reshape
    w.run_days("2026-11-10", 8)
    w.finish("staging_weight_nulls", {
        "verdict": "real_incident", "domain": "schema_contract", "root": ["weight_grams"],
        "summary": "Partner renamed weight_kg to weight_grams in the feed; the optional field silently loads as null."})


def join_drops_rows(w):
    usual_history(w)
    w.run_days("2026-11-03", 7)
    mid_history(w)
    w.run_days("2026-11-10", 6)
    w.commit("2026-11-15T08:30:00", "ben", "Reword the monitoring comment", edits={
        "config/monitoring.toml": ("# Alert rules. A check fires", "# Alert rules: a check fires")})
    sha = w.commit("2026-11-16T14:42:00", "dev", "Tidy fact_shipments query", edits={
        "sql/fact_shipments.sql": ("LEFT JOIN dim_facility f ON f.facility_code = s.facility_code",
                                   "JOIN dim_facility f ON f.facility_code = s.facility_code AND f.region <> 'SOUTH'")})
    w.run_days("2026-11-16", 1)
    w.finish("fact_row_count_low", {
        "verdict": "real_incident", "domain": "sql_transformation", "root": [sha],
        "summary": "The SQL tidy-up turned a LEFT JOIN into a filtering inner JOIN and dropped most rows."})


def token_revoked(w):
    usual_history(w)
    w.run_days("2026-11-03", 7)
    mid_history(w)
    w.run_days("2026-11-10", 6)
    w.rotate_secret("2026-11-16T09:05:12", "security-automation")
    w.commit("2026-11-16T13:10:00", "chitra", "Rename a local variable in transform", edits={
        "parcelflow/transform.py": ("    script = (REPO / task[\"sql\"]).read_text(\"utf-8\")\n    table",
                                    "    script = (REPO / task[\"sql\"]).read_text(encoding=\"utf-8\")\n    table")})
    w.run_days("2026-11-16", 1)
    w.finish("dashboard_freshness", {
        "verdict": "real_incident", "domain": "auth_connectivity", "root": ["RotateSecret"],
        "summary": "source_token was rotated and version 3 revoked while pipeline.toml still pins secret_version 3."})


def page_size_hits_rate_limit(w):
    usual_history(w)
    w.run_days("2026-11-03", 7)
    mid_history(w)
    w.run_days("2026-11-10", 7)
    sha = w.commit("2026-11-17T12:00:00", "ben", "Use smaller pages to lower memory use", edits={
        "config/pipeline.toml": ("page_size = 200", "page_size = 10")})
    w.commit("2026-11-17T15:20:00", "asha", "Add an owner note to the README", edits={
        "README.md": ("Daily parcel-scan pipeline.", "Daily parcel-scan pipeline, owned by the data platform team.")})
    w.run_days("2026-11-17", 1)
    w.finish("dashboard_freshness", {
        "verdict": "real_incident", "domain": "api_dependency", "root": [sha],
        "summary": "page_size went from 200 to 10, so one run made 20 times the requests and hit the partner's rate limit."})


def holiday_volume(w):
    usual_history(w)
    w.commit("2026-11-06T10:00:00", "asha", "Add the November holiday to the calendar", edits={
        "config/calendar.toml": ('[[events]]\ndate = "2026-12-25"', '[[events]]\ndate = "2026-11-17"\nname = '
                                 '"Regional holiday"\nexpected_volume = "about 20% of a normal day"\n\n'
                                 '[[events]]\ndate = "2026-12-25"')})
    w.run_days("2026-11-03", 7)
    mid_history(w)
    w.source.volume = lambda day: 0.2 if day == "2026-11-17" else 1.0
    w.run_days("2026-11-10", 8)
    w.finish("staging_row_count_low", {
        "verdict": "false_alarm", "domain": "data_quality", "root": ["Regional holiday"],
        "summary": "Volume was low because of a holiday that the calendar already lists. Nothing failed."})


def threshold_typo(w):
    usual_history(w)
    w.run_days("2026-11-03", 7)
    mid_history(w)
    w.run_days("2026-11-10", 6)
    sha = w.commit("2026-11-16T16:45:00", "dev", "Tighten the staging row count rule", edits={
        "config/monitoring.toml": ("min = 500", "min = 5000")})
    w.run_days("2026-11-16", 1)
    w.finish("staging_row_count_low", {
        "verdict": "false_alarm", "domain": "configuration_change", "root": [sha],
        "summary": "The rule's minimum went from 500 to 5000. The table itself is at its normal size."})


SCENARIOS = {
    "dev-01-weights": source_renames_field,
    "dev-02-rows": join_drops_rows,
    "dev-03-stale": token_revoked,
    "dev-04-stale": page_size_hits_rate_limit,
    "dev-05-volume": holiday_volume,
    "dev-06-volume": threshold_typo,
}
