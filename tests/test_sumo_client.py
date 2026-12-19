"""Fast unit tests for WP07. No SUMO process is started here."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from services.producer import run_simulation, sumo_client


class ProjectConfigTests(unittest.TestCase):
    def setUp(self):
        self.config = sumo_client.load_project_config()

    def test_load_project_config(self):
        self.assertEqual(self.config.baseline_program, "fixed_normal")
        self.assertEqual(self.config.target_traffic_lights, ("1625834504", "5553356464", "donanma_joined"))
        self.assertFalse(self.config.default_gui)

    def test_resolve_every_scenario_and_seed(self):
        for scenario in self.config.scenario_ids:
            for seed in self.config.seeds:
                with self.subTest(scenario=scenario, seed=seed):
                    path = self.config.scenario_file(scenario, seed)
                    self.assertTrue(path.is_file())
                    self.assertEqual(path.name, f"{scenario}-seed{seed}.sumocfg")

    def test_reject_unknown_scenario(self):
        with self.assertRaisesRegex(ValueError, "Unknown scenario"):
            sumo_client.SumoClient(self.config, "missing", self.config.seeds[0])

    def test_reject_unknown_or_non_integer_seed(self):
        for seed in (999, "42", 42.0):
            with self.subTest(seed=seed), self.assertRaisesRegex(ValueError, "Seed .* is not configured"):
                sumo_client.SumoClient(self.config, self.config.scenario_ids[0], seed)

    def test_invalid_project_file_has_context(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "project.json"
            path.write_text("{")
            with self.assertRaisesRegex(sumo_client.SumoError, "Cannot load project configuration.*project.json"):
                sumo_client.load_project_config(path)

    def test_missing_configured_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "nonexistent-sumo.exe"
            config = replace(self.config, sumo_executable=str(missing))
            client = sumo_client.SumoClient(config, config.scenario_ids[0], config.seeds[0], gui=False)
            with self.assertRaisesRegex(FileNotFoundError, "Configured sumo executable was not found"):
                client.start()
            client.close()

    @patch.dict(sumo_client.os.environ, {}, clear=True)
    @patch.object(sumo_client, "distribution", side_effect=sumo_client.PackageNotFoundError)
    @patch.object(sumo_client.shutil, "which", return_value=None)
    def test_no_executable_found_suggests_installation(self, _which, _distribution):
        with self.assertRaisesRegex(FileNotFoundError, "SUMO executable 'sumo-gui'.*SUMO_HOME"):
            sumo_client.find_sumo_executable(self.config, gui=True)

    def test_runner_import_and_step_limit(self):
        self.assertEqual(run_simulation.positive_int("120"), 120)
        for value in ("0", "-1", "invalid"):
            with self.subTest(value=value), self.assertRaises(run_simulation.argparse.ArgumentTypeError):
                run_simulation.positive_int(value)


if __name__ == "__main__":
    unittest.main()
