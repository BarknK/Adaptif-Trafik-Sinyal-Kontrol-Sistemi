"""WP07 real-process tests. Install SUMO 1.26.0 before running these tests."""

import socket
import unittest
from dataclasses import replace
from unittest.mock import patch

from services.producer import sumo_client


class SumoIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.config = sumo_client.load_project_config()
        self.client = sumo_client.SumoClient(self.config, "normal", 42, gui=False)
        self.addCleanup(self.client.close)

    def assert_process_and_port_closed(self, process):
        self.assertEqual(process.poll(), 0)
        port = int(process.args[process.args.index("--remote-port") + 1])
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        with self.assertRaisesRegex(sumo_client.SumoError, "SUMO is not connected"):
            self.client.simulation_time()

    def test_observations_and_normal_cleanup(self):
        with self.client as client:
            process = client._process
            self.assertTrue(client.version().endswith("1.26.0"))
            initial = client.simulation_info()
            self.assertEqual((initial.time, initial.step_duration, initial.active_vehicle_count), (0, 1, 0))
            self.assertFalse(client.is_complete())

            self.assertEqual(set(client.traffic_light_ids()), set(self.config.target_traffic_lights))
            initial_phases = {}
            for tls_id in self.config.target_traffic_lights:
                light = client.traffic_light_info(tls_id)
                self.assertEqual(light.program_id, self.config.baseline_program)
                self.assertEqual(light.phase_index, 0)
                self.assertTrue(light.controlled_lanes)
                self.assertTrue(all(light.controlled_links))
                self.assertEqual(len(light.state), len(light.controlled_links))
                initial_phases[tls_id] = light.state

            client.step()
            self.assertEqual(client.simulation_time(), initial.time + initial.step_duration)
            observed_states = {tls_id: {state} for tls_id, state in initial_phases.items()}
            for step in range(2, 121):
                client.step()
                if step % 10 == 0:
                    for tls_id, states in observed_states.items():
                        light = client.traffic_light_info(tls_id)
                        self.assertEqual(light.program_id, self.config.baseline_program)
                        states.add(light.state)
            self.assertTrue(all(len(states) > 1 for states in observed_states.values()))
            info = client.simulation_info()
            self.assertEqual(info.time, 120)
            self.assertGreater(info.active_vehicle_count, 0)
            self.assertGreaterEqual(info.departed_count, 0)
            self.assertGreaterEqual(info.arrived_count, 0)
            vehicles = client.vehicle_ids()
            self.assertEqual(info.active_vehicle_count, len(vehicles))
            vehicle = client.vehicle_info(vehicles[0])
            self.assertGreaterEqual(vehicle.speed, 0)
            self.assertGreaterEqual(vehicle.waiting_time, 0)
            self.assertTrue(vehicle.edge_id)
            self.assertTrue(vehicle.lane_id)
        self.assert_process_and_port_closed(process)

    def test_cleanup_on_exception_and_keyboard_interrupt(self):
        for error_type in (RuntimeError, KeyboardInterrupt):
            with self.subTest(error_type=error_type):
                with self.assertRaises(error_type), self.client as client:
                    process = client._process
                    client.step()
                    raise error_type("interrupted run")
                self.assert_process_and_port_closed(process)

    def test_cleanup_when_baseline_check_fails_before_first_step(self):
        config = replace(self.config, baseline_program="incorrect_program")
        self.client = sumo_client.SumoClient(config, "normal", 42, gui=False)
        processes = []
        popen = sumo_client.subprocess.Popen

        def record_process(*args, **kwargs):
            process = popen(*args, **kwargs)
            processes.append(process)
            return process

        with patch.object(sumo_client.subprocess, "Popen", side_effect=record_process):
            with self.assertRaisesRegex(sumo_client.SumoError, "before the first step"):
                self.client.start()
        self.assertEqual(len(processes), 1)
        self.assert_process_and_port_closed(processes[0])


if __name__ == "__main__":
    unittest.main()
