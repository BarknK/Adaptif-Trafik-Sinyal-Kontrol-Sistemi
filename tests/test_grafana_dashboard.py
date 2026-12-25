import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
GRAFANA = ROOT / "infrastructure/grafana"


class GrafanaDashboardTests(unittest.TestCase):
    def setUp(self):
        self.dashboard = json.loads((GRAFANA / "dashboards/golcuk-d130.json").read_text(encoding="utf-8"))

    def test_stable_panel_ids_and_datasource(self):
        panels = self.dashboard["panels"]
        self.assertEqual(self.dashboard["uid"], "golcuk-d130-traffic")
        self.assertEqual([p["id"] for p in panels], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(self.dashboard["timezone"], "utc")
        for panel in panels:
            with self.subTest(panel=panel["id"]):
                self.assertEqual(panel["datasource"]["uid"], "traffic-clickhouse")
                for target in panel["targets"]:
                    self.assertEqual(target["datasource"]["uid"], "traffic-clickhouse")
                    sql = target["rawSql"]
                    self.assertIn("toUUIDOrNull(${run_id:sqlstring})", sql)
                    self.assertIn("IN (${intersection:sqlstring})", sql)
                    self.assertIn("$__timeFilter_ms(", sql)

    def test_intersection_options_match_the_simulation(self):
        config = json.loads((ROOT / "config/project.json").read_text(encoding="utf-8"))
        run, intersection = self.dashboard["templating"]["list"]
        self.assertFalse(run["multi"])
        self.assertFalse(run["includeAll"])
        self.assertFalse(run["allowCustomValue"])
        self.assertTrue(run["skipUrlSync"])
        self.assertEqual([x["value"] for x in intersection["options"]], config["simulation"]["intersection_ids"])
        self.assertEqual(intersection["current"]["value"], ["$__all"])
        self.assertTrue(intersection["skipUrlSync"])

    def test_verified_program_and_nullable_metrics_are_distinct(self):
        overview, queue, waiting, speed, occupancy, events, timeline = self.dashboard["panels"]
        overview_sql = overview["targets"][0]["rawSql"]
        self.assertIn("FROM signal_history", overview_sql)
        self.assertIn("Etkin plan", overview_sql)
        self.assertNotIn("'fixed_normal'", overview_sql)
        for panel in (queue, waiting, speed, occupancy):
            self.assertFalse(panel["fieldConfig"]["defaults"]["custom"]["spanNulls"])
            self.assertIn("FROM intersection_metrics_unique", panel["targets"][0]["rawSql"])
            self.assertNotIn("coalesce", panel["targets"][0]["rawSql"].lower())
        self.assertEqual(timeline["type"], "state-timeline")
        self.assertEqual(len(timeline["targets"]), len(self.dashboard["templating"]["list"][1]["options"]))
        for target in timeline["targets"]:
            self.assertIn("FROM signal_history", target["rawSql"])
        event_sql = events["targets"][0]["rawSql"]
        self.assertNotIn("LIMIT 200", event_sql)
        self.assertIn("FROM control_events_unique", event_sql)
        for label in ("Uygulandı", "Önerildi", "Başarısız"):
            self.assertIn(label, event_sql)

    def test_render_uses_project_mapping(self):
        from infrastructure.grafana.render import render
        config = json.loads((ROOT / "config/project.json").read_text(encoding="utf-8"))
        self.assertEqual(render(config), self.dashboard)
        sim = config["simulation"]
        old = sim["intersection_ids"][0]
        sim["intersection_ids"][0] = "new-site"
        sim["intersection_mapping"][0]["sumo_traffic_light_id"] = "new-site"
        generated = json.dumps(render(config))
        self.assertNotIn(old, generated)
        self.assertIn("new-site", generated)
