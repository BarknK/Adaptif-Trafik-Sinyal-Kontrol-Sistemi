from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from infrastructure.compose.run import command
from services.producer.run_simulation import run_steps


class MatchedPacingTests(unittest.TestCase):
    @patch("services.producer.run_simulation.sleep")
    def test_only_nonfinal_steps_pace_even_without_an_observer(self, sleep):
        sim = Mock()
        sim.simulation_time.return_value = 0
        sim.is_complete.return_value = False
        sim.simulation_info.side_effect = [SimpleNamespace(time=i, arrived_count=0, departed_count=0)
                                           for i in (1, 2, 3)]
        result = run_steps(sim, 3, step_delay=0.5)
        self.assertEqual((result.steps, result.end, result.status), (3, 3, "step_limit_reached"))
        self.assertEqual([call.args for call in sleep.call_args_list], [(0.5,), (0.5,)])

    def test_both_compose_jobs_get_the_same_pace(self):
        env = {"TRAFFIC_RUN_ID": "00000000-0000-0000-0000-000000000210", "TRAFFIC_STEP_DELAY": "0.75"}
        for service in ("baseline", "adaptive"):
            _, args = command(service, env)
            self.assertEqual(args[args.index("--step-delay") + 1], "0.75")
