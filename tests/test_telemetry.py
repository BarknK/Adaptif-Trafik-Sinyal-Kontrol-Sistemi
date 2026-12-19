"""Telemetry unit tests. The step observer tests use synthetic TraCI responses."""

from dataclasses import replace
from datetime import datetime, timezone
import json
import math
import unittest
from unittest.mock import Mock

from services.producer.sumo_client import SimulationInfo, StepEvents, VehicleTelemetryInfo, load_project_config
from services.producer.telemetry_collector import (
    IncomingLane, LaneSample, TelemetryCollector, load_telemetry_settings, traffic_metrics,
)
from services.producer.telemetry_schema import RunIdentity, make_record, validate_record


class TelemetryUnitTests(unittest.TestCase):
    def setUp(self):
        self.project = load_project_config()
        self.run = RunIdentity("normal", 42)

    def test_config_sampling_and_selection(self):
        settings = load_telemetry_settings(self.project)
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.interval_steps, 1)
        self.assertEqual(len(settings.event_types), 4)
        self.assertEqual(settings.vehicle_scope, "controlled_lanes")
        override = load_telemetry_settings(self.project, interval_s=10, event_types=["lane"], enabled=False)
        self.assertEqual(override.interval_steps, 10)
        self.assertEqual(override.event_types, {"lane"})
        self.assertFalse(override.enabled)
        finer_project = replace(self.project, step_seconds=0.1)
        self.assertEqual(load_telemetry_settings(finer_project, interval_s=0.3).interval_steps, 3)

    def test_config_rejects_invalid_sampling(self):
        for value in (0, -1, 0.5, 2.5, True, "5", math.nan, math.inf):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Invalid telemetry settings"):
                load_telemetry_settings(self.project, interval_s=value)
        with self.assertRaisesRegex(ValueError, "Unknown telemetry type"):
            load_telemetry_settings(self.project, event_types=["invalid"])

    def test_queue_empty_lanes_and_aggregations(self):
        first = IncomingLane("tls", "first", "edge", 100, ("d130", "toward_yalova"))
        second = replace(first, lane_id="second", length_m=50)
        vehicle = VehicleTelemetryInfo(
            speed=0.0, edge_id="edge", lane_id="first", waiting_time=8, type_id="car",
            lane_position=80, acceleration=0, accumulated_waiting_time=13, distance=10,
            position=(1, 2), length=5,
        )
        moving = replace(vehicle, speed=0.1, waiting_time=0, lane_position=60)
        empty = LaneSample(second, {}, 0)
        first_sample = LaneSample(first, {"stopped": vehicle, "moving": moving}, 10)
        self.assertEqual(traffic_metrics([empty, first_sample]), {
            "vehicle_count": 2, "halting_vehicle_count": 1, "mean_speed_mps": 0.05,
            "mean_waiting_time_s": 4.0, "occupancy_pct": 1000 / 150,
            "queue_length_estimate_m": 25,
        })
        self.assertIsNone(traffic_metrics([empty])["mean_waiting_time_s"])
        self.assertIsNone(traffic_metrics([empty])["mean_speed_mps"])

    def test_record_identity_validation_and_strict_json(self):
        payload = {
            "active_vehicle_count": 1, "departed_since_sample": 1, "arrived_since_sample": 0,
            "cumulative_departed": 1, "cumulative_arrived": 0, "teleport_starts_since_sample": 0,
            "teleport_ends_since_sample": 0, "collisions_since_sample": 0, "execution_status": "running",
        }
        timestamp = datetime.now(timezone.utc).isoformat()
        row = make_record(self.run, "simulation", 1, 1.0, timestamp, payload)
        retry = make_record(self.run, "simulation", 1, 1.0, datetime.now(timezone.utc).isoformat(), payload)
        next_step = make_record(self.run, "simulation", 2, 2.0, timestamp, payload)
        other_run = make_record(RunIdentity("normal", 42), "simulation", 1, 1.0, timestamp, payload)
        self.assertEqual(row["event_id"], retry["event_id"])
        self.assertNotEqual(row["event_id"], next_step["event_id"])
        self.assertNotEqual(row["event_id"], other_run["event_id"])
        self.assertEqual(json.loads(json.dumps(row, allow_nan=False)), row)

        for changes in (
            {"simulation_time_s": math.nan}, {"simulation_time_s": math.inf},
            {"produced_at_utc": "2026-12-11T10:00:00"}, {"produced_at_utc": "2026-12-11T10:00:00+03:00"},
            {"active_vehicle_count": -1}, {"active_vehicle_count": True}, {"scenario_id": "  "},
            {"event_id": next_step["event_id"]}, {"departed_since_sample": 2},
            {"unexpected": object()},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_record({**row, **changes})
        row.pop("execution_status")
        with self.assertRaisesRegex(ValueError, "Missing telemetry fields"):
            validate_record(row)

    def test_mocked_step_events_accumulate_and_final_sample_flushes(self):
        settings = load_telemetry_settings(self.project, interval_s=3, event_types=["simulation"])
        simulation = Mock()
        simulation.simulation_time.return_value = 0
        simulation.simulation_info.return_value = SimulationInfo(0, 1, 0, 0, 0)
        simulation.step_events.side_effect = [
            StepEvents(1, 0, 0), StepEvents(0, 0, 1), StepEvents(0, 1, 0), StepEvents(0, 0, 0),
        ]
        collector = TelemetryCollector(simulation, self.project, settings, self.run)
        self.assertEqual(collector.observe(1, SimulationInfo(1, 1, 1, 1, 0), "running"), [])
        with self.assertRaisesRegex(ValueError, "consecutive steps"):
            collector.observe(1, SimulationInfo(1, 1, 1, 1, 0), "running")
        self.assertEqual(collector.observe(2, SimulationInfo(2, 1, 2, 1, 0), "running"), [])
        first, = collector.observe(3, SimulationInfo(3, 1, 1, 0, 1), "running")
        final, = collector.observe(4, SimulationInfo(4, 1, 2, 1, 0), "step_limit_reached")
        self.assertEqual((first["departed_since_sample"], first["arrived_since_sample"]), (2, 1))
        self.assertEqual((first["teleport_starts_since_sample"], first["teleport_ends_since_sample"],
                          first["collisions_since_sample"]), (1, 1, 1))
        self.assertEqual((final["departed_since_sample"], final["cumulative_departed"]), (1, 3))
        self.assertEqual((final["arrived_since_sample"], final["cumulative_arrived"]), (0, 1))
        self.assertEqual(final["collisions_since_sample"], 0)
        self.assertEqual(collector.sample_count, 2)
        self.assertEqual(simulation.step_events.call_count, 4)
        simulation.step.assert_not_called()


if __name__ == "__main__":
    unittest.main()
