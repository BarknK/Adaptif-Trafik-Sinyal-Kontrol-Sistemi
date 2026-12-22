SELECT applied_at_utc AS time, run_id, intersection_id, event_id,
       sequence, simulation_time_s, old_program, new_program, source_metric_id
FROM control_events_unique
WHERE run_id = toUUID('__RUN_ID__')
  AND intersection_id IN (__INTERSECTIONS__)
  AND status = 'applied'
  AND $__timeFilter_ms(applied_at_utc)
ORDER BY time, sequence
LIMIT 1000
