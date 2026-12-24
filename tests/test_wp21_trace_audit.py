from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from scripts.wp21_trace_audit import audit_phases
from scripts.wp21_checks import TLS


class TraceAuditTest(unittest.TestCase):
    def test_wrong_green_clock_rejected(self):
        catalog = Path("simulation/network/traffic-lights.add.xml")
        traces = []
        for tls in TLS:
            phase = ET.parse(catalog).find(f"./tlLogic[@id='{tls}'][@programID='fixed_normal']/phase")
            traces.append(dict(intersection_id=tls, kind="initial", simulation_time_s=0,
                               program_id="fixed_normal", phase_index=0, state=phase.get("state"),
                               next_switch_s=float(phase.get("duration")) + 1))
        with self.assertRaisesRegex(ValueError, "incorrect scheduled phase duration"):
            audit_phases(traces, catalog)

    def test_missing_intersection_trace_rejected(self):
        with self.assertRaisesRegex(ValueError, "unexpected phase trace intersections"):
            audit_phases([], Path("simulation/network/traffic-lights.add.xml"))


if __name__ == "__main__":
    unittest.main()
