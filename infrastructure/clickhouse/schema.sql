CREATE DATABASE IF NOT EXISTS __DATABASE__;

CREATE TABLE IF NOT EXISTS __DATABASE__.intersection_metrics
(
    schema_version UInt16,
    metric_id FixedString(64),
    run_id UUID,
    scenario_id LowCardinality(String),
    seed Int64,
    control_mode LowCardinality(String),
    intersection_id String,
    window_start_s UInt64,
    window_end_s UInt64,
    first_simulation_step UInt64,
    last_simulation_step UInt64,
    sample_count UInt64,
    populated_sample_count UInt64,
    vehicle_observation_count UInt64,
    first_produced_at_utc DateTime64(6, 'UTC'),
    last_produced_at_utc DateTime64(6, 'UTC'),
    mean_queue_length_m Float64,
    mean_occupancy_pct Float64,
    mean_waiting_time_s Nullable(Float64),
    mean_speed_mps Nullable(Float64),
    kafka_topic LowCardinality(String),
    kafka_partition UInt32,
    kafka_offset UInt64,
    kafka_timestamp_utc Nullable(DateTime64(3, 'UTC'))
)
ENGINE = ReplacingMergeTree
ORDER BY (run_id, intersection_id, window_end_s, metric_id);

CREATE TABLE IF NOT EXISTS __DATABASE__.control_events
(
    schema_version UInt16,
    event_id UUID,
    sequence UInt64,
    run_id UUID,
    scenario_id LowCardinality(String),
    seed Int64,
    control_mode LowCardinality(String),
    status LowCardinality(String),
    reason String,
    simulation_time_s Float64,
    recorded_at_utc DateTime64(6, 'UTC'),
    applied_at_utc Nullable(DateTime64(6, 'UTC')) MATERIALIZED
        if(status = 'applied', toNullable(recorded_at_utc), NULL),
    intersection_id Nullable(String),
    decision_id Nullable(String),
    source_metric_id Nullable(String),
    proposal_id Nullable(UUID),
    window_start_s Nullable(UInt64),
    window_end_s Nullable(UInt64),
    first_produced_at_utc Nullable(DateTime64(6, 'UTC')),
    last_produced_at_utc Nullable(DateTime64(6, 'UTC')),
    old_program Nullable(String),
    new_program Nullable(String),
    phase_index Nullable(UInt32),
    signal_state Nullable(String),
    next_switch_s Nullable(Float64),
    expires_at_simulation_s Nullable(Float64),
    eligible_metric_count Nullable(UInt64),
    detail Nullable(String),
    kafka_topic LowCardinality(String),
    kafka_partition UInt32,
    kafka_offset UInt64,
    kafka_timestamp_utc Nullable(DateTime64(3, 'UTC'))
)
ENGINE = ReplacingMergeTree
ORDER BY (run_id, sequence, event_id);

CREATE TABLE IF NOT EXISTS __DATABASE__.ingestion_rejections
(
    kafka_topic LowCardinality(String),
    kafka_partition UInt32,
    kafka_offset UInt64,
    kafka_timestamp_utc Nullable(DateTime64(3, 'UTC')),
    payload_bytes UInt64,
    payload_sha256 Nullable(FixedString(64)),
    reason String
)
ENGINE = ReplacingMergeTree
ORDER BY (kafka_topic, kafka_partition, kafka_offset);

CREATE VIEW IF NOT EXISTS __DATABASE__.intersection_metrics_unique AS
SELECT * FROM __DATABASE__.intersection_metrics FINAL;

CREATE OR REPLACE VIEW __DATABASE__.control_events_unique AS
SELECT schema_version, event_id, sequence, run_id, scenario_id, seed, control_mode, status, reason,
       simulation_time_s, recorded_at_utc, applied_at_utc, intersection_id, decision_id,
       source_metric_id, proposal_id, window_start_s, window_end_s, first_produced_at_utc,
       last_produced_at_utc, old_program, new_program, phase_index, signal_state, next_switch_s,
       expires_at_simulation_s, eligible_metric_count, detail, kafka_topic, kafka_partition,
       kafka_offset, kafka_timestamp_utc
FROM __DATABASE__.control_events FINAL;

CREATE VIEW IF NOT EXISTS __DATABASE__.ingestion_rejections_unique AS
SELECT * FROM __DATABASE__.ingestion_rejections FINAL;

CREATE TABLE IF NOT EXISTS __DATABASE__.signal_observations
(
    run_id UUID,
    event_id UUID,
    intersection_id String,
    program_id String,
    observed_at_utc DateTime64(6, 'UTC'),
    simulation_step UInt64,
    kafka_topic LowCardinality(String),
    kafka_partition UInt32,
    kafka_offset UInt64,
    kafka_timestamp_utc Nullable(DateTime64(3, 'UTC'))
)
ENGINE = ReplacingMergeTree
ORDER BY (run_id, intersection_id, simulation_step, event_id);

CREATE OR REPLACE VIEW __DATABASE__.signal_history AS
SELECT run_id, intersection_id, observed_at_utc AS moment, program_id,
       toUInt8(0) AS confirmed_change, simulation_step AS seq
FROM __DATABASE__.signal_observations FINAL
UNION ALL
SELECT run_id, assumeNotNull(intersection_id), recorded_at_utc, assumeNotNull(new_program),
       toUInt8(1), sequence
FROM __DATABASE__.control_events FINAL
WHERE status = 'applied' AND intersection_id IS NOT NULL AND new_program IS NOT NULL;
