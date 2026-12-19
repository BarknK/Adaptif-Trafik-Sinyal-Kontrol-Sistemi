"""Use real SUMO to check telemetry contracts, traffic response and read-only behavior."""

from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timedelta
import json
import socket
from statistics import mean
import unittest

from services.producer.run_simulation import run_steps
from services.producer.sumo_client import SumoClient, load_project_config
from services.producer.telemetry_collector import TelemetryCollector, load_telemetry_settings
from services.producer.telemetry_schema import RunIdentity, validate_record

EXPECTED_LANES = {
    "1625834504": {"1348687013_0", "1348687013_1", "1348494724_0"},
    "5553356464": {"579827755#1_0", "579827755#1_1", "-579970635#0_0"},
    "donanma_joined": {"579827755#10_0", "579827755#10_1", "579861508#4_1", "149630492#9_0"},
}


class TelemetryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.project = load_project_config()

    def capture(self, scenario, seconds, interval, *, enabled=True, trace=False, network_scope=False):
        records, observations = [], []
        identity = RunIdentity(scenario, 42)
        settings = load_telemetry_settings(self.project, interval_s=interval, enabled=enabled)
        if network_scope:
            settings = replace(settings, vehicle_scope="network")
        with SumoClient(self.project, scenario, 42, gui=False) as client:
            process = client._process
            collector = TelemetryCollector(client, self.project, settings, identity) if enabled else None

            def observe(step, info, status):
                sample = collector.observe(step, info, status) if collector else []
                if sample:
                    records.extend(sample)
                if trace:
                    vehicles = tuple((vehicle_id, client.vehicle_info(vehicle_id))
                                     for vehicle_id in sorted(client.vehicle_ids()))
                    signals = tuple(client.signal_status(tls_id) for tls_id in self.project.target_traffic_lights)
                    observations.append((info, status, vehicles, signals))
                if enabled and interval == 1 and scenario == "normal" and step == 70:
                    lane = next(row for row in sample if row.get("lane_id") == "579827755#1_0"
                                and row["event_type"] == "lane")
                    self.assertEqual(lane["vehicle_count"], 1)
                    self.assertAlmostEqual(lane["occupancy_pct"], 100 * 5 / lane["lane_length_m"])
                    for row in sample:
                        if row["event_type"] == "vehicle":
                            domain = client._session.vehicle
                            vehicle_id = row["vehicle_id"]
                            self.assertEqual(row["waiting_time_s"], domain.getWaitingTime(vehicle_id))
                            self.assertEqual(row["accumulated_waiting_time_s"],
                                             domain.getAccumulatedWaitingTime(vehicle_id))

            result = run_steps(client, seconds, observe)
            self.assertEqual(client.target_programs(),
                             dict.fromkeys(self.project.target_traffic_lights, self.project.baseline_program))
        self.assertEqual(process.poll(), 0)
        port = int(process.args[process.args.index("--remote-port") + 1])
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        return result, records, observations

    def test_real_120_seconds_all_scenarios_and_record_contracts(self):
        for scenario in self.project.scenario_ids:
            with self.subTest(scenario=scenario):
                result, records, _ = self.capture(scenario, 120, 1)
                counts = Counter(row["event_type"] for row in records)
                self.assertEqual((result.steps, result.departed, result.arrived), (120, 56, 3))
                self.assertEqual(counts, {"vehicle": 528, "lane": 1200, "intersection": 360, "simulation": 120})
                self.assertEqual(len({row["event_id"] for row in records}), len(records))
                self.assertEqual(len({row["run_id"] for row in records}), 1)
                self.assertEqual(json.loads(json.dumps(records, allow_nan=False)), records)

                by_step = defaultdict(list)
                for row in records:
                    validate_record(row)
                    self.assertEqual(row["simulation_time_s"], row["simulation_step"])
                    self.assertEqual(datetime.fromisoformat(row["produced_at_utc"]).utcoffset(), timedelta(0))
                    by_step[row["simulation_step"]].append(row)
                self.assertEqual(list(by_step), list(range(1, 121)))
                saw_empty_intersection = saw_resumed_vehicle = False
                for sample in by_step.values():
                    lanes = defaultdict(list)
                    vehicles = defaultdict(list)
                    self.assertEqual(len({row["produced_at_utc"] for row in sample}), 1)
                    for row in sample:
                        if row["event_type"] == "lane":
                            lanes[row["intersection_id"]].append(row)
                        elif row["event_type"] == "vehicle":
                            vehicles[row["lane_id"]].append(row)
                            saw_resumed_vehicle |= (row["waiting_time_s"] == 0 < row["accumulated_waiting_time_s"])
                    for tls_id, lane_rows in lanes.items():
                        self.assertEqual({row["lane_id"] for row in lane_rows}, EXPECTED_LANES[tls_id])
                        for lane in lane_rows:
                            occupants = vehicles[lane["lane_id"]]
                            self.assertEqual(lane["vehicle_count"], len(occupants))
                            self.assertEqual(lane["halting_vehicle_count"], sum(v["speed_mps"] < 0.1 for v in occupants))
                            expected_wait = mean(v["waiting_time_s"] for v in occupants) if occupants else None
                            self.assertEqual(lane["mean_waiting_time_s"], expected_wait)
                            if not occupants:
                                self.assertIsNone(lane["mean_speed_mps"])
                                self.assertEqual(lane["queue_length_estimate_m"], 0)
                    for row in sample:
                        if row["event_type"] == "intersection":
                            lane_rows = lanes[row["intersection_id"]]
                            self.assertEqual(row["lane_count"], len(lane_rows))
                            self.assertEqual(row["vehicle_count"], sum(lane["vehicle_count"] for lane in lane_rows))
                            self.assertEqual(row["program_id"], self.project.baseline_program)
                            if row["vehicle_count"] == 0:
                                saw_empty_intersection = True
                                self.assertIsNone(row["mean_waiting_time_s"])
                self.assertTrue(saw_empty_intersection)
                self.assertTrue(saw_resumed_vehicle)

    def test_real_7_second_sampling_flush_and_behavior_with_telemetry_disabled(self):
        with_telemetry, records, observed = self.capture("normal", 125, 7, trace=True, network_scope=True)
        without, disabled_records, disabled_trace = self.capture("normal", 125, 7, enabled=False, trace=True)
        self.assertEqual(with_telemetry, without)
        self.assertEqual(observed, disabled_trace)
        self.assertEqual(disabled_records, [])
        sim = [row for row in records if row["event_type"] == "simulation"]
        self.assertEqual([row["simulation_step"] for row in sim], [*range(7, 125, 7), 125])
        self.assertEqual(sim[-1]["execution_status"], "step_limit_reached")
        self.assertEqual(sum(row["departed_since_sample"] for row in sim), with_telemetry.departed)
        self.assertEqual(sum(row["arrived_since_sample"] for row in sim), with_telemetry.arrived)
        self.assertEqual(sim[-1]["cumulative_departed"], with_telemetry.departed)
        self.assertEqual(sim[-1]["cumulative_arrived"], with_telemetry.arrived)
        for row in sim:
            count = sum(record["event_type"] == "vehicle" and record["simulation_step"] == row["simulation_step"]
                        for record in records)
            self.assertEqual(count, row["active_vehicle_count"])

    def test_bounded_surges_show_changes_on_actual_approaches(self):
        _, normal, _ = self.capture("normal", 960, 10)
        for scenario, tls_id, lane_id, group, direction in (
            ("main_road_surge", "5553356464", "579827755#1_0", "d130", "toward_yalova"),
            ("side_road_surge", "donanma_joined", "149630492#9_0", "side_road", "from_north"),
        ):
            with self.subTest(scenario=scenario):
                result, records, _ = self.capture(scenario, 960, 10)
                self.assertEqual((result.steps, result.end), (960, 960))
                queues, ref_queues = [], []
                for dataset, output in ((normal, ref_queues), (records, queues)):
                    lane_values, approach_values = [], []
                    for row in dataset:
                        if not 600 < row["simulation_time_s"] <= 960:
                            continue
                        if row["event_type"] == "lane" and row["lane_id"] == lane_id:
                            lane_values.append(row["queue_length_estimate_m"])
                        elif row["event_type"] == "intersection" and row["intersection_id"] == tls_id:
                            approach_values.extend(a["queue_length_estimate_m"] for a in row["approaches"]
                                                   if (a["approach_group"], a["approach_direction"]) == (group, direction))
                    self.assertEqual((len(lane_values), len(approach_values)), (36, 36))
                    output.extend((mean(lane_values), mean(approach_values)))
                self.assertGreater(queues[0], ref_queues[0])
                self.assertGreater(queues[1], ref_queues[1])


if __name__ == "__main__":
    unittest.main()
