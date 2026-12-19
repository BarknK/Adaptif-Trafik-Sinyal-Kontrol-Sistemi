"""Regression coverage for required-but-nullable vehicle telemetry measurements."""

from dataclasses import replace
import json
from pathlib import Path
import unittest

from traci.constants import INVALID_DOUBLE_VALUE

from services.producer.sumo_client import VehicleTelemetryInfo
from services.producer.telemetry_collector import vehicle_payload
from services.producer.telemetry_schema import make_record, RunIdentity, validate_record

FIELDS = ("acceleration_mps2", "position_x_m", "position_y_m")
EXAMPLES = Path(__file__).resolve().parents[1] / "docs/examples/telemetry-sumo-seed42.json"


class NullableTelemetryTests(unittest.TestCase):
    def setUp(self):
        with EXAMPLES.open(encoding="utf-8") as fixture:
            self.records = json.load(fixture)
        self.vehicle = next(row for row in self.records if row["event_type"] == "vehicle")

    def test_original_wp08_examples_remain_valid(self):
        for record in self.records:
            validate_record(record)
        for field in FIELDS:
            self.assertIsInstance(self.vehicle[field], (float, int))

    def test_unavailable_measurements_from_collector_are_null_with_stable_identity(self):
        available = VehicleTelemetryInfo(
            speed=8.5, edge_id="edge", lane_id="edge_0", waiting_time=0, type_id="passenger", lane_position=3,
            acceleration=-1.5, accumulated_waiting_time=7, distance=180, position=(3.5, -4.0), length=5,
        )
        unavailable = replace(available, acceleration=INVALID_DOUBLE_VALUE,
                              position=(INVALID_DOUBLE_VALUE, INVALID_DOUBLE_VALUE))
        run = RunIdentity("normal", 42)
        timestamp = self.vehicle["produced_at_utc"]
        first = make_record(run, "vehicle", 1, 1.0, timestamp, vehicle_payload("car", available))
        second = make_record(run, "vehicle", 1, 1.0, timestamp, vehicle_payload("car", unavailable))
        self.assertEqual((first["event_id"], first["run_id"]), (second["event_id"], second["run_id"]))
        self.assertEqual([first[key] for key in FIELDS], [-1.5, 3.5, -4.0])
        self.assertEqual([second[key] for key in FIELDS], [None, None, None])
        self.assertEqual(json.loads(json.dumps(second, allow_nan=False)), second)

    def test_each_unavailable_field_can_be_null_independently(self):
        for field in FIELDS:
            with self.subTest(field=field):
                validate_record({**self.vehicle, field: None})

    def test_invalid_measurements_and_missing_fields_still_fail(self):
        for field in FIELDS:
            for invalid in (float("nan"), float("inf"), float("-inf"), "3", True, [], {}):
                with self.subTest(field=field, invalid=invalid), self.assertRaisesRegex(ValueError, field):
                    validate_record({**self.vehicle, field: invalid})
            missing = dict(self.vehicle)
            del missing[field]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                validate_record(missing)


if __name__ == "__main__":
    unittest.main()
