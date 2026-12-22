-- Set the run_id client parameter to a run UUID.
-- Latest verified effective change per intersection.
SELECT
    intersection_id,
    argMax(new_program, sequence) AS effective_program,
    argMax(simulation_time_s, sequence) AS applied_simulation_time_s,
    argMax(applied_at_utc, sequence) AS last_applied_at_utc
FROM traffic_analytics.control_events_unique
WHERE run_id = {run_id:UUID} AND status = 'applied'
GROUP BY intersection_id
ORDER BY intersection_id;

-- Recent finalized measurements. Simulation seconds and the source UTC clock are separate.
SELECT intersection_id, window_start_s, window_end_s, last_produced_at_utc,
       sample_count, vehicle_observation_count, mean_queue_length_m,
       mean_waiting_time_s, mean_speed_mps, mean_occupancy_pct
FROM traffic_analytics.intersection_metrics_unique
WHERE run_id = {run_id:UUID}
ORDER BY window_end_s DESC, intersection_id
LIMIT 30;

-- Audit failed validation without rereading raw payloads.
SELECT kafka_topic, kafka_partition, kafka_offset, kafka_timestamp_utc, payload_bytes, reason
FROM traffic_analytics.ingestion_rejections_unique
ORDER BY kafka_timestamp_utc DESC, kafka_topic, kafka_partition, kafka_offset
LIMIT 20;
