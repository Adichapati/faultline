DELETE FROM mart_sla_daily WHERE run_date = :run_date;
INSERT INTO mart_sla_daily (run_date, region, shipments, on_time_rate, avg_weight_kg, revenue)
SELECT run_date,
       region,
       COUNT(DISTINCT shipment_id),
       AVG(on_time),
       AVG(weight_kg),
       SUM(fee)
FROM fact_shipments
WHERE run_date = :run_date
GROUP BY run_date, region;
