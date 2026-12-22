"""Apply verified plans on the original SUMO phase clock, through the run owner."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from uuid import uuid5
from xml.etree import ElementTree as ET

from services.producer.sumo_client import TRACI_ERRORS
from .congestion import safe_scalar


def same_time(first, second):
    return math.isclose(first, second, rel_tol=0, abs_tol=1e-6)


def phases(logic):
    return tuple((phase.get("state"), float(phase.get("duration"))) for phase in logic.findall("phase"))


def load_catalog(root, scenario_file, config, rules):
    path = (root / config["control"]["signal_plans"]["file"]).resolve()
    baseline_path = (root / config["simulation"]["baseline_additional_file"]).resolve()
    entry = ET.parse(scenario_file).find("./input/additional-files")
    if entry is None or not entry.get("value"):
        raise ValueError("SUMO scenario does not declare additional files")
    files = tuple((scenario_file.parent / item.strip()).resolve() for item in entry.get("value").split(","))
    if files.count(baseline_path) != 1 or path in files:
        raise ValueError("Expected the original baseline additional file exactly once")
    programs = {(logic.get("id"), logic.get("programID")): phases(logic)
                for logic in ET.parse(path).findall("tlLogic")}
    original = {logic.get("id"): phases(logic) for logic in ET.parse(baseline_path).findall("tlLogic")}
    plans = rules["program_by_level"].values()
    baseline = rules["baseline_program"]
    catalog = {}
    for tls in rules["intersection_ids"]:
        source = programs[tls, baseline]
        if source != original.get(tls) or not source or len(source) % 3:
            raise ValueError(f"Incompatible baseline sequence: {tls}")
        catalog[tls] = {program: programs[tls, program] for program in (baseline, *plans)}
        for program, sequence in catalog[tls].items():
            if [state for state, _ in sequence] != [state for state, _ in source]:
                raise ValueError(f"Incompatible phase sequence: {tls}/{program}")
            for index in range(0, len(sequence), 3):
                (green, green_s), (yellow, yellow_s), (red, red_s) = sequence[index:index + 3]
                if (set(green) - {"G", "r"} or "G" not in green or yellow != green.replace("G", "y")
                        or red != "r" * len(green) or len(green) != len(source[0][0])
                        or not all(math.isfinite(d) and d.is_integer() for d in (green_s, yellow_s, red_s))
                        or green_s < 10 or yellow_s < 4 or red_s < 3):
                    raise ValueError(f"Incompatible phase or clearance duration: {tls}/{program}")
    return tuple(path if item == baseline_path else item for item in files), catalog


@dataclass
class Pending:
    decision: dict
    proposal_id: str
    deadline: float


class Audit:
    def __init__(self, stream, run, publisher=None):
        self.stream = stream
        self.run = run
        self.publisher = publisher
        self.sequence = 0

    def emit(self, status, reason, now, row=None, **fields):
        row = row or {}
        self.sequence += 1
        event = {
            "schema_version": 1, "event_id": str(uuid5(self.run.run_id, f"control:{self.sequence}")),
            "sequence": self.sequence, "run_id": str(self.run.run_id), "scenario_id": self.run.scenario_id,
            "seed": self.run.seed, "control_mode": self.run.control_mode,
            "status": status, "reason": reason, "simulation_time_s": now,
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            **{name: safe_scalar(row.get(name)) for name in ("intersection_id", "decision_id",
                "window_start_s", "window_end_s", "first_produced_at_utc", "last_produced_at_utc")},
            "source_metric_id": safe_scalar(row.get("source_metric_id", row.get("metric_id"))), **fields,
        }
        encoded = json.dumps(event, ensure_ascii=False, allow_nan=False)
        self.stream.write(encoded + "\n")
        self.stream.flush()
        if self.publisher is not None:
            key = f"{self.run.run_id}:{event['intersection_id'] or ''}"
            self.publisher.publish_bytes(key.encode(), encoded.encode())
        return event


class SafeActuator:
    def __init__(self, simulation, catalog, rules, settings, run, audit, trace=None):
        self.simulation = simulation
        self.catalog = catalog
        self.minimum_interval = rules["min_control_interval_seconds"]
        self.required_high = rules["consecutive_high_windows"]
        self.high_program = rules["program_by_level"]["high"]
        self.max_age = settings["max_metric_age_seconds"]
        self.ttl = settings["request_ttl_seconds"]
        self.run = run
        self.audit = audit
        self.trace = trace
        self.now = simulation.simulation_time()
        self.pending = {}
        self.last_observed_end = {}
        self.last_applied = {}
        self.status = {}
        for tls, expected in catalog.items():
            loaded = {}
            for logic in simulation.signal_program_logics(tls):
                if logic.programID in expected and logic.type == 0 and all(not p.next for p in logic.phases):
                    loaded[logic.programID] = tuple((p.state, p.duration) for p in logic.phases)
            if loaded != expected:
                raise ValueError(f"Loaded TraCI plans differ from the verified catalog at {tls}")
            status = simulation.signal_status(tls)
            if status.program_id != rules["baseline_program"] or status.phase_index != 0:
                raise ValueError(f"Unexpected starting program or phase at {tls}")
            _, duration = self._phase(tls, status)
            if not same_time(status.next_switch, self.now + duration):
                raise ValueError(f"Unexpected initial phase schedule at {tls}")
            self.status[tls] = status
            self._trace(tls, "initial", status)

    def accepts_metric(self, row, now):
        if not isinstance(row, dict):
            self.audit.emit("declined", "invalid_metric_json", now)
            return False
        if row.get("run_id") != str(self.run.run_id):
            # The topic is shared across runs. Its unrelated windows are routine.
            return False
        if safe_scalar(row.get("intersection_id")) not in self.catalog or (
            row.get("scenario_id"), row.get("seed"), row.get("control_mode")
        ) != (self.run.scenario_id, self.run.seed, self.run.control_mode):
            self.audit.emit("declined", "run_context_or_intersection_mismatch", now, row)
            return False
        end = row.get("window_end_s")
        if type(end) is not int or not 0 < end <= now:
            self.audit.emit("declined", "future_or_invalid_window", now, row)
            return False
        if now - end > self.max_age:
            self.audit.emit("declined", "stale_metric", now, row)
            return False
        return True

    def offer(self, decision, now):
        if decision.get("run_id") != str(self.run.run_id) or safe_scalar(decision.get("intersection_id")) not in self.catalog:
            self.audit.emit("declined", "wrong_decision_run_or_intersection", now, decision)
            return
        tls = decision["intersection_id"]
        if decision["outcome"] == "ignored":
            self.audit.emit("declined", decision["reason"], now, decision)
            return
        end = decision["window_end_s"]
        if (type(end) is not int or end <= self.last_observed_end.get(tls, -1)
                or not 0 < end <= now or now - end > self.max_age):
            self.audit.emit("declined", "duplicate_stale_or_future_decision", now, decision)
            return
        self.last_observed_end[tls] = end
        target = decision["recommended_program"]
        if decision["reason"] == "same_program":
            target = decision["state_after"]["reference_program"]
        if target == self.high_program and decision["state_after"]["high_streak"] < self.required_high:
            target = None
        old = self.pending.get(tls)
        if old and target == old.decision["requested_program"] and not decision["gap"] and now <= old.deadline:
            self.pending[tls] = Pending({**decision, "requested_program": target}, old.proposal_id, now + self.ttl)
            self.audit.emit("refreshed", "new_supporting_window", now, decision, proposal_id=old.proposal_id,
                            old_program=self.status[tls].program_id, new_program=target)
            return
        if old:
            expired = now > old.deadline
            self._finish(tls, "expired" if expired else "declined",
                         "safe_boundary_deadline" if expired else "superseded_by_new_window", now)
        if target is None or target == self.status[tls].program_id:
            return
        if target not in self.catalog[tls]:
            self.audit.emit("declined", "unknown_program", now, decision, new_program=target)
            return
        proposal = self.audit.emit("proposed", decision["reason"], now, decision,
                                   old_program=self.status[tls].program_id, new_program=target,
                                   expires_at_simulation_s=now + self.ttl)
        self.pending[tls] = Pending({**decision, "requested_program": target}, proposal["event_id"], now + self.ttl)

    def _finish(self, tls, status, reason, now, **fields):
        request = self.pending.pop(tls)
        self.audit.emit(status, reason, now, request.decision, proposal_id=request.proposal_id,
                        old_program=self.status[tls].program_id, new_program=request.decision["requested_program"],
                        **fields)

    def finish(self, reason):
        for tls in list(self.pending):
            self._finish(tls, "declined", reason, self.now)

    def _phase(self, tls, status):
        sequence = self.catalog[tls].get(status.program_id)
        if sequence is None or not 0 <= status.phase_index < len(sequence):
            raise ValueError(f"Unexpected runtime program or phase at {tls}")
        state, duration = sequence[status.phase_index]
        if status.state != state or not math.isfinite(status.next_switch):
            raise ValueError(f"Unexpected runtime signal state at {tls}")
        return sequence, duration

    def _trace(self, tls, kind, status):
        if self.trace is not None:
            self.trace.write(json.dumps(dict(kind=kind, simulation_time_s=self.now, intersection_id=tls,
                program_id=status.program_id, phase_index=status.phase_index, state=status.state,
                next_switch_s=status.next_switch)) + "\n")
            self.trace.flush()

    def advance(self, now, *, allow_apply=True):
        if not same_time(now - self.now, 1):
            raise ValueError("WP15 must observe every one-second simulation step")
        self.now = now
        for tls, previous in self.status.items():
            current = self.simulation.signal_status(tls)
            sequence, duration = self._phase(tls, current)
            changed = current.phase_index != previous.phase_index
            if current.program_id != previous.program_id or (
                changed and (current.phase_index != (previous.phase_index + 1) % len(sequence)
                             or not same_time(previous.next_switch, now - 1)
                             or not same_time(previous.next_switch + duration, current.next_switch))
            ) or (not changed and (not same_time(current.next_switch, previous.next_switch)
                                   or current.next_switch < now)):
                raise ValueError(f"Unverified signal phase progression at {tls}, simulation {now:g} s")
            self.status[tls] = current
            if changed:
                self._trace(tls, "phase", current)
            request = self.pending.get(tls)
            if request is None:
                continue
            if now > request.deadline:
                self._finish(tls, "expired", "safe_boundary_deadline", now)
            elif allow_apply and changed and current.phase_index == 0:
                if now - self.last_applied.get(tls, -math.inf) >= self.minimum_interval:
                    self._apply(tls, current, duration, request)
                else:
                    self.audit.emit("deferred", "effective_change_cooldown", now, request.decision,
                                    proposal_id=request.proposal_id, old_program=current.program_id,
                                    new_program=request.decision["requested_program"])

    def _apply(self, tls, current, source_duration, request):
        target = request.decision["requested_program"]
        self.audit.emit("applying", "verified_cycle_boundary", self.now, request.decision,
                        proposal_id=request.proposal_id, old_program=current.program_id, new_program=target)
        try:
            self.simulation.set_signal_program(tls, target)
            after = self.simulation.signal_status(tls)
            _, target_duration = self._phase(tls, after)
            if (after.program_id != target or after.phase_index != 0 or after.state != current.state
                    or not same_time(after.next_switch, current.next_switch - source_duration + target_duration)):
                raise ValueError(f"TraCI setProgram verification failed at {tls}")
        except (OSError, ValueError, *TRACI_ERRORS):
            self._finish(tls, "failed", "apply_result_unconfirmed", self.now)
            raise
        self._finish(tls, "applied", "program_phase_and_clock_verified", self.now,
                     phase_index=after.phase_index, signal_state=after.state, next_switch_s=after.next_switch)
        self.status[tls] = after
        self.last_applied[tls] = self.now
        self._trace(tls, "applied", after)
