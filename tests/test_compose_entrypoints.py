import unittest

from infrastructure.compose.run import command


RUN = "00000000-0000-0000-0000-000000000201"


class ComposeEntrypointTests(unittest.TestCase):
    def test_run_identity_is_shared_but_each_job_owns_its_output(self):
        env = {"TRAFFIC_RUN_ID": RUN, "TRAFFIC_SCENARIO": "side_road_surge", "TRAFFIC_SAMPLE_SECONDS": "5"}
        jobs = {service: command(service, env) for service in ("baseline", "adaptive", "spark")}
        for module, args in jobs.values():
            self.assertEqual(args[:2], ["--run-id", RUN])
        self.assertIn("/checkpoints/" + RUN, jobs["spark"][1])
        self.assertIn("--ready-file", jobs["spark"][1])
        self.assertIn("--kafka", jobs["baseline"][1])
        self.assertIn("/runs/" + RUN + "/raw.jsonl", jobs["baseline"][1])
        self.assertEqual(jobs["adaptive"][0], "services.controller.run_adaptive")
        self.assertIn("/runs/" + RUN + "/control.jsonl", jobs["adaptive"][1])
        self.assertIn("side_road_surge", jobs["adaptive"][1])

    def test_missing_malformed_and_nil_run_ids_fail(self):
        for invalid in ("", "no-run", "00000000-0000-0000-0000-000000000000"):
            for service in ("spark", "adaptive", "baseline"):
                with self.subTest(invalid=invalid, service=service), self.assertRaises(ValueError):
                    command(service, {"TRAFFIC_RUN_ID": invalid})
