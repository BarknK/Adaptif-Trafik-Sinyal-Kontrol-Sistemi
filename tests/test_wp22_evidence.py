from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from experiments.wp22_evidence import expected_window_ends, summarize_trips, unique_capture


class ExperimentEvidenceTest(unittest.TestCase):
    def test_finalization_uses_simulation_watermark(self):
        self.assertEqual(expected_window_ends(1800), set(range(10, 1800, 10)))
        self.assertEqual(expected_window_ends(15), {10})

    def test_summary_keeps_arrived_running_removed_and_undeparted_separate(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            (path / "summary.xml").write_text(
                '<summary><step time="0" arrived="2" inserted="3" running="1" waiting="1" discarded="0" '
                'teleports="2" collisions="0"/></summary>'
            )
            (path / "trips.xml").write_text(
                '<tripinfos><tripinfo id="a" depart="0" arrival="1" duration="1" routeLength="8" '
                'waitingTime="0.5" waitingCount="1" vaporized=""/>'
                '<tripinfo id="b" depart="0" arrival="-1" vaporized=""/>'
                '<tripinfo id="c" depart="0" arrival="1" vaporized="collision"/>'
                '<tripinfo id="d" depart="-1" arrival="-1"/></tripinfos>'
            )
            result = summarize_trips(path, 1)
            self.assertEqual((result["arrived"], result["running_at_end"], result["removed_after_departure"],
                              result["undeparted_in_tripinfo"]), (1, 1, 1, 1))
            self.assertEqual(result["mean_arrived_trip_speed_mps"], 8)
            self.assertEqual(result["mean_arrived_waiting_time_s"], 0.5)
            self.assertEqual(result["mean_arrived_stops"], 1)
            self.assertEqual(result["network_arrivals_per_sim_hour"], 3600)
            with self.assertRaisesRegex(ValueError, "every requested step"):
                summarize_trips(path, 2)

    def test_kafka_capture_rejects_another_run(self):
        case = {"run_id": "wanted", "scenario": "normal", "seed": 42, "mode": "adaptive"}
        with self.assertRaisesRegex(ValueError, "foreign Kafka data"):
            unique_capture([{"stream": "raw", "record": {"run_id": "other"}}], case)


if __name__ == "__main__":
    unittest.main()
