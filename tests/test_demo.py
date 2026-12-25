import gzip
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.demo import audit_run, jsonl, run
from infrastructure.grafana.smoke import inspect_frames


class DemoChecks(unittest.TestCase):
    def test_real_short_traces(self):
        saved = Path("docs/examples/wp21-revision")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ["baseline", "control", "phases"]:
                path = folder / (("raw" if name == "baseline" else name) + ".jsonl")
                path.write_bytes(gzip.decompress((saved / f"{name}.jsonl.gz").read_bytes()))
            for mode, source, count in [("baseline", "raw", 0), ("adaptive", "control", 3)]:
                run_id = jsonl(folder / f"{source}.jsonl")[0]["run_id"]
                self.assertEqual(audit_run(folder, mode, run_id), count)
                with self.assertRaises(ValueError):
                    audit_run(folder, mode, "wrong-id")

    def test_missing_intersection_fails(self):
        fields = ["time", "metric_id", "mean_speed_mps", "mean_waiting_time_s", "intersection_id"]
        frame = {"schema": {"fields": [{"name": n} for n in fields]},
                 "data": {"values": [[0], ["m"], [1], [2], ["a"]]}}
        data = {"results": {"A": {"frames": [frame]}}}
        self.assertEqual(inspect_frames(data, "metric_id", expected_tls=["a"]), (1, 0))
        with self.assertRaisesRegex(ValueError, "intersection"):
            inspect_frames(data, "metric_id", expected_tls=["a", "b"])

    @patch("scripts.demo.subprocess.run")
    @patch("scripts.demo.subprocess.check_output", return_value="windows")
    def test_windows_containers_not_supported(self, info, invoke):
        with self.assertRaisesRegex(ValueError, "Linux"):
            run("baseline")
        self.assertEqual(invoke.call_count, 1)

    def test_schedule_uses_config_and_final_flush(self):
        from scripts.demo import schedule, demo_defaults
        settings = demo_defaults()
        sites, _, ticks, windows, _ = schedule(settings)
        self.assertEqual((len(sites)*len(ticks), windows), (87, 42))
        settings["TRAFFIC_MAX_STEPS"] = "164"
        _, _, ticks, windows, _ = schedule(settings)
        self.assertIn(164, ticks)
        self.assertEqual(windows, 45)

    @patch("builtins.print")
    @patch("scripts.demo.RUNS")
    @patch("scripts.demo.run")
    def test_verify_runs_both_modes(self, run, _runs, _print):
        from scripts.demo import verify
        run.side_effect = [dict(mode=m, run_id=m) for m in ("baseline", "adaptive")]
        verify()
        self.assertEqual([c.args for c in run.call_args_list], [("baseline",), ("adaptive",)])
