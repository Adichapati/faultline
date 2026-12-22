"""SQLite warehouse access."""
import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS stg_scans (scan_id TEXT, shipment_id TEXT, facility_code TEXT, scanned_at TEXT,
    due_at TEXT, weight_kg REAL, fee REAL, load_date TEXT);
CREATE TABLE IF NOT EXISTS dim_facility (facility_code TEXT, region TEXT);
CREATE TABLE IF NOT EXISTS fact_shipments (scan_id TEXT, shipment_id TEXT, run_date TEXT, region TEXT,
    weight_kg REAL, fee REAL, on_time INTEGER);
CREATE TABLE IF NOT EXISTS mart_sla_daily (run_date TEXT, region TEXT, shipments INTEGER, on_time_rate REAL,
    avg_weight_kg REAL, revenue REAL);
"""


@contextmanager
def connect(ctx):
    path = ctx.ws / "warehouse/parcelflow.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.executescript(SCHEMA)
        yield db
        db.commit()
    finally:
        db.close()
