"""Focused tests for the official WP23 comparisons and source data joins."""

import csv
from html.parser import HTMLParser
import json
from pathlib import Path
from statistics import mean
import unittest
from xml.etree import ElementTree as ET

from experiments.paired_analysis import analyze, latency_stats, signed_percent, stats, summarize_pairs, weighted_queue

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "experiments/evidence/wp22"


class PairedAnalysisTest(unittest.TestCase):
    def test_signed_percent_and_undefined_baselines(self):
        self.assertEqual(signed_percent(20, 18), -10)
        self.assertEqual(signed_percent(20, 0), -100)
        self.assertEqual(signed_percent(20, 20), 0)
        self.assertIsNone(signed_percent(0, 2))
        self.assertIsNone(signed_percent(None, 2))
        self.assertIsNone(signed_percent(20, None))

    def test_paired_variation_and_distinct_percent_definitions(self):
        values = [
            dict(scenario="normal", metric="waiting_s", fixed=10, adaptive=11, delta=1, percentage=10),
            dict(scenario="normal", metric="waiting_s", fixed=20, adaptive=23, delta=3, percentage=15),
            dict(scenario="normal", metric="waiting_s", fixed=30, adaptive=35, delta=5, percentage=100 / 6),
        ]
        row = summarize_pairs(values)[0]
        self.assertEqual((row["pairs_n"], row["delta_mean"], row["delta_sd"]), (3, 3, 2))
        self.assertEqual(row["percent_of_means"], 15)
        self.assertAlmostEqual(row["mean_pair_percent"], (10 + 15 + 100 / 6) / 3)
        incomplete = dict(values[0], adaptive=None, delta=None, percentage=None)
        summary = summarize_pairs([incomplete, *values[1:]])[0]
        self.assertEqual((summary["pairs_n"], summary["fixed_mean"]), (2, 25))
        self.assertIsNone(stats([1])["sd"])

    def test_sample_weighted_queue_and_nearest_rank_latency(self):
        self.assertEqual(weighted_queue({"x": {"samples": 1, "mean_queue_m": 1},
                                         "y": {"samples": 3, "mean_queue_m": 5}}), 4)
        self.assertEqual(latency_stats([9, 1, 3, 2]), dict(n=4, mean=3.75, p50=2, p95=9))
        self.assertEqual(latency_stats([]), dict(n=0, mean=None, p50=None, p95=None))

    def test_delivered_run_ledger_against_tripinfo(self):
        data = analyze(EVIDENCE)
        self.assertEqual(len({row["run_id"] for row in data["runs"]}), 18)
        self.assertEqual(len(data["pairs"]), 90)
        self.assertEqual(len(data["latency_events"]), 214)
        for row in data["runs"]:
            with self.subTest(run_id=row["run_id"]):
                source = (EVIDENCE / row["evidence"]).with_name("trips.xml")
                trips = [trip for trip in ET.parse(source).findall("tripinfo")
                         if float(trip.get("arrival")) >= 0 and not trip.get("vaporized")]
                self.assertEqual(row["arrived"], len(trips))
                self.assertEqual(row["throughput"], len(trips) * 2)
                self.assertAlmostEqual(row["waiting_s"], mean(float(trip.get("waitingTime")) for trip in trips))
                self.assertAlmostEqual(row["trip_s"], mean(float(trip.get("duration")) for trip in trips))
                self.assertAlmostEqual(row["stops"], mean(float(trip.get("waitingCount")) for trip in trips))
                self.assertAlmostEqual(row["speed_mps"], mean(float(trip.get("routeLength")) / float(trip.get("duration"))
                                                            for trip in trips if float(trip.get("duration")) > 0))
                if row["mode"] == "fixed_time":
                    self.assertIsNone(row["latency_newest_p95"])

    def test_report_csv_and_evidence_links(self):
        report = ROOT / "docs/wp23"
        with (report / "scenario-summary.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        first = next(r for r in rows if (r["scenario"], r["metric"]) == ("normal", "waiting_s"))
        manifest = json.loads((EVIDENCE / "manifest.json").read_text(encoding="utf-8"))
        means = {}
        for mode in ("fixed_time", "adaptive"):
            rates = []
            for seed in (42, 123, 456):
                attempt = manifest["cases"][f"normal/{seed}/{mode}"]["attempts"][-1]
                trips = ET.parse(EVIDENCE / attempt["directory"] / "trips.xml").findall("tripinfo")
                waits = [float(t.get("waitingTime")) for t in trips
                         if float(t.get("arrival")) >= 0 and not t.get("vaporized")]
                rates.append(sum(waits) / len(waits))
            means[mode] = sum(rates) / len(rates)
        expected = 100 * (means["adaptive"] / means["fixed_time"] - 1)
        self.assertAlmostEqual(float(first["percent_of_means"]), expected)
        self.assertTrue(all(r["percent_of_means"] == "" for r in rows if r["metric"] == "control_rate"))
        self.assertEqual(len(rows), 30)
        markdown = (report / "report.md").read_text(encoding="utf-8")
        self.assertIn("| −2,28 |", markdown)
        self.assertNotIn("+−", markdown)
        self.assertTrue((report / "../../experiments/evidence/wp22/manifest.json").is_file())
        self.assertIn("../../experiments/evidence/wp22/manifest.json", markdown)

        class Images(HTMLParser):
            def __init__(self):
                super().__init__()
                self.sources = []

            def handle_starttag(self, tag, attrs):
                if tag == "img":
                    self.sources.append(dict(attrs))

        html = Images()
        html.feed((report / "report.html").read_text(encoding="utf-8"))
        self.assertEqual(len(html.sources), 5)
        self.assertTrue(all(r["src"].startswith("data:image/png") and r["alt"] for r in html.sources))


if __name__ == "__main__":
    unittest.main()
