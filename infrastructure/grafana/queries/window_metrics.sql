SELECT last_produced_at_utc AS time, run_id, intersection_id,
       metric_id, window_start_s, window_end_s, sample_count,
       mean_queue_length_m, mean_waiting_time_s, mean_speed_mps, mean_occupancy_pct
FROM intersection_metrics_unique
WHERE run_id = toUUID('__RUN_ID__')
  AND intersection_id IN (__INTERSECTIONS__)
  AND $__timeFilter_ms(last_produced_at_utc)
ORDER BY time, intersection_id, window_end_s
LIMIT 1000
