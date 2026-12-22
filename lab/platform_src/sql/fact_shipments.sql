DELETE FROM fact_shipments WHERE run_date = :run_date;
INSERT INTO fact_shipments (scan_id, shipment_id, run_date, region, weight_kg, fee, on_time)
SELECT s.scan_id,
       s.shipment_id,
       s.load_date,
       COALESCE(f.region, 'UNMAPPED'),
       s.weight_kg,
       s.fee,
       CASE WHEN s.scanned_at <= s.due_at THEN 1 ELSE 0 END
FROM stg_scans s
LEFT JOIN dim_facility f ON f.facility_code = s.facility_code
WHERE s.load_date = :run_date;
