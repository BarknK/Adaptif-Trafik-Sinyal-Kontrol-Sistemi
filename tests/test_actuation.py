from io import StringIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import UUID

from services.controller.actuation import Audit, SafeActuator
from services.producer.sumo_client import SignalStatus
from services.producer.telemetry_schema import RunIdentity


class ActuationTests(unittest.TestCase):
    def setUp(self):
        self.run = RunIdentity("normal", 42, "adaptive", UUID(int=15))
        self.output = StringIO()
        self.audit = Audit(self.output, self.run)
        self.sim = Mock()
        self.sim.simulation_time.return_value = 0
        self.sim.signal_status.return_value = SignalStatus("base", 0, "Gr", 10)
        self.sim.signal_program_logics.return_value = [
            SimpleNamespace(programID=program, type=0,
                            phases=[SimpleNamespace(state="Gr", duration=length, next=()),
                                    SimpleNamespace(state="yr", duration=4, next=()),
                                    SimpleNamespace(state="rr", duration=3, next=())])
            for program, length in (("base", 10), ("high", 12), ("low", 11))
        ]
        catalog = {"tls": {"base": (("Gr", 10), ("yr", 4), ("rr", 3)),
                           "high": (("Gr", 12), ("yr", 4), ("rr", 3)),
                           "low": (("Gr", 11), ("yr", 4), ("rr", 3))}}
        settings = {"max_metric_age_seconds": 20, "request_ttl_seconds": 30}
        rules = dict(baseline_program="base", program_by_level={"high": "high"},
                     min_control_interval_seconds=10, consecutive_high_windows=3)
        self.actuator = SafeActuator(self.sim, catalog, rules, settings, self.run, self.audit)

    def records(self):
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def offer(self, end=2, now=2, target="high", **changes):
        row = dict(run_id=str(self.run.run_id), intersection_id="tls", outcome="recommend", decision_id=str(end),
                   source_metric_id=str(end), window_end_s=end, requested_program=target, recommended_program=target,
                   state_after={"reference_program": target, "high_streak": 3}, reason="recommend", gap=False)
        self.actuator.offer(row | changes, now)

    def advance_to_clearance(self):
        for step in range(1, 18):
            if step == 11:
                self.sim.signal_status.return_value = SignalStatus("base", 1, "yr", 14)
            if step == 15:
                self.sim.signal_status.return_value = SignalStatus("base", 2, "rr", 17)
            self.actuator.advance(step)
        self.sim.set_signal_program.assert_not_called()

    def test_program_application_waits_for_full_clearance(self):
        self.offer()
        self.advance_to_clearance()
        self.sim.signal_status.side_effect = [SignalStatus("base", 0, "Gr", 27), SignalStatus("high", 0, "Gr", 29)]
        self.actuator.advance(18)
        self.sim.set_signal_program.assert_called_once_with("tls", "high")
        self.assertEqual([r["status"] for r in self.records()], ["proposed", "applying", "applied"])

    def test_expiry_overlap_and_duplicate(self):
        self.actuator.ttl = 4
        self.offer()
        self.offer(end=3, now=3, target="low")
        self.offer(end=3, now=3, target="high")
        self.advance_to_clearance()
        events = self.records()
        self.assertEqual([r["reason"] for r in events if r["status"] == "declined"],
                         ["superseded_by_new_window", "duplicate_stale_or_future_decision"])
        self.assertEqual([r["new_program"] for r in events if r["status"] == "expired"], ["low"])

    def test_future_stale_wrong_run_or_tls_do_not_actuate(self):
        context = dict(run_id=str(self.run.run_id), intersection_id="tls", scenario_id="normal",
                       seed=42, control_mode="adaptive", window_end_s=3)
        self.assertTrue(self.actuator.accepts_metric(context, 4))
        self.assertFalse(self.actuator.accepts_metric(context, 2))
        self.assertFalse(self.actuator.accepts_metric(context, 24))
        self.assertFalse(self.actuator.accepts_metric(context | {"run_id": "another"}, 4))
        self.assertFalse(self.actuator.accepts_metric(context | {"intersection_id": "unknown"}, 4))
        self.offer(run_id="another")
        self.offer(intersection_id="unknown")
        self.assertFalse(self.actuator.pending)
        self.sim.set_signal_program.assert_not_called()

    def test_invalid_runtime_transition_aborts_without_command(self):
        self.offer()
        self.sim.signal_status.return_value = SignalStatus("base", 2, "rr", 4)
        with self.assertRaisesRegex(ValueError, "phase progression"):
            self.actuator.advance(1)
        self.sim.set_signal_program.assert_not_called()

    def test_verification_failure_reports_unconfirmed(self):
        self.offer()
        self.advance_to_clearance()
        self.sim.signal_status.side_effect = [SignalStatus("base", 0, "Gr", 27), SignalStatus("high", 0, "Gr", 99)]
        with self.assertRaisesRegex(ValueError, "verification failed"):
            self.actuator.advance(18)
        self.assertEqual(self.records()[-1]["status"], "failed")

    def test_sink_failure_aborts_before_command_and_preserves_local_audit(self):
        self.offer()
        self.advance_to_clearance()
        self.audit.publisher = Mock()
        self.audit.publisher.publish_bytes.side_effect = OSError("sink failed")
        self.sim.signal_status.return_value = SignalStatus("base", 0, "Gr", 27)
        with self.assertRaisesRegex(OSError, "sink failed"):
            self.actuator.advance(18)
        self.sim.set_signal_program.assert_not_called()
        self.assertEqual(self.records()[-1]["status"], "applying")

    def test_pending_support_refresh_and_effective_cooldown(self):
        self.offer()
        self.offer(end=3, now=3)
        self.advance_to_clearance()
        self.actuator.last_applied["tls"] = 9
        self.sim.signal_status.return_value = SignalStatus("base", 0, "Gr", 27)
        self.actuator.advance(18)
        self.sim.set_signal_program.assert_not_called()
        self.assertEqual([r["status"] for r in self.records()], ["proposed", "refreshed", "deferred"])
