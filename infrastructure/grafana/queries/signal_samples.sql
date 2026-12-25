SELECT observed_at_utc AS time, event_id AS observation_id, intersection_id, program_id, simulation_step
FROM signal_observations FINAL
WHERE run_id = toUUID('__RUN_ID__')
  AND intersection_id IN (__INTERSECTIONS__)
  AND $__timeFilter_ms(observed_at_utc)
ORDER BY simulation_step, intersection_id
