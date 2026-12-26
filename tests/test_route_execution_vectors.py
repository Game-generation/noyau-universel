"""Independent event-time reference and handwritten execution timelines."""

from copy import deepcopy
from fractions import Fraction
import itertools
import json
from pathlib import Path
import unittest


MAXIMUM = 2**63 - 1
MINIMUM = -(2**63)


class ReferenceError(Exception):
    def __init__(self, code):
        self.code = code


def ratio(text):
    value = Fraction(text)
    if text != f"{value.numerator}/{value.denominator}":
        raise ValueError("Fixture fractions must be reduced p/q strings")
    return value


def ratio_text(value):
    return None if value is None else f"{value.numerator}/{value.denominator}"


def initial_reference(case):
    return {"now": int(case["now"]), "position": tuple(map(ratio, case["origin"])),
            "mode": "idle", "revision": 0, "route": None, "elapsed": None,
            "progress": None, "phase": None, "arrived_at": None}


def reference_route(origin, at, operation, case):
    """Accumulate plain stages; no RoutePlan, production root or binary search."""
    steps = operation["steps"]
    if len(steps) > case.get("max_steps", 256):
        raise ReferenceError("route_budget_exceeded")
    point, elapsed, stages = origin, 0, []
    for row in steps:
        if row["kind"] == "wait":
            target, duration = point, int(row["ticks"])
        else:
            target = tuple(map(ratio, row["destination"]))
            selected = row["rule"] if row["rule"] is not None else operation.get("rule")
            if selected is None:
                raise ReferenceError("missing_rule")
            if selected["kind"] == "duration":
                duration = int(selected["ticks"])
            else:
                squared = sum((b - a) ** 2 for a, b in zip(point, target))
                per_tick = ratio(selected["maximum"]) * ratio(case["quantum_seconds"])
                for duration in range(10001):
                    if squared <= (duration * per_tick) ** 2:
                        break
                else:
                    raise AssertionError("Independent speed-search bound exceeded")
            if duration == 0 and target != point:
                raise ReferenceError("zero_duration_motion")
        if duration < 0 or at + elapsed + duration > MAXIMUM:
            raise ReferenceError("integer_range")
        stages.append((elapsed, elapsed + duration, point, target))
        elapsed += duration
        point = target
    return {"start": at, "duration": elapsed, "stages": stages,
            "origin": origin, "destination": point}


def reference_position(route, elapsed):
    if elapsed >= route["duration"]:
        return route["destination"], Fraction(1), "arrived"
    for left_at, right_at, left, right in route["stages"]:
        if left_at <= elapsed < right_at:
            fraction = Fraction(elapsed - left_at, right_at - left_at)
            point = tuple((1 - fraction) * a + fraction * b for a, b in zip(left, right))
            if any(not MINIMUM <= value.numerator <= MAXIMUM or value.denominator > MAXIMUM
                   for value in point):
                raise ReferenceError("unrepresentable_position")
            return point, Fraction(elapsed, route["duration"]), ("waiting" if left == right else "moving")
    raise AssertionError("Reference route leaves active time uncovered")


def reference_arrive(state, point, at):
    state.update(position=point, mode="arrived", route=None, elapsed=None,
                 progress=Fraction(1), phase="arrived", arrived_at=at)


def reference_advance(state, at):
    if at < state["now"]:
        raise ReferenceError("time_reversal")
    if state["mode"] == "running":
        route = state["route"]
        remaining = route["duration"] - state["elapsed"]
        spent = min(at - state["now"], remaining)
        elapsed = state["elapsed"] + spent
        if elapsed == route["duration"]:
            reference_arrive(state, route["destination"], state["now"] + remaining)
        else:
            point, progress, phase = reference_position(route, elapsed)
            state.update(position=point, elapsed=elapsed, progress=progress, phase=phase)
    state["now"] = at


def reference_operation(before, operation, case):
    """Prepare against a copy, then publish exactly once if successful."""
    if "expected_revision" in operation and operation["expected_revision"] != before["revision"]:
        return before, "revision_conflict"
    prepared = deepcopy(before)
    try:
        at = int(operation["at"])
        if not 0 <= at <= MAXIMUM:
            raise ReferenceError("integer_range")
        reference_advance(prepared, at)
        name = operation["op"]
        if name in {"start", "replace"}:
            if name == "start" and prepared["mode"] in {"running", "paused"}:
                raise ReferenceError("already_active")
            preserve_pause = name == "replace" and prepared["mode"] == "paused"
            route = reference_route(prepared["position"], at, operation, case)
            if route["duration"] == 0:
                reference_arrive(prepared, route["destination"], at)
            else:
                point, progress, phase = reference_position(route, 0)
                prepared.update(route=route, position=point, elapsed=0, progress=progress,
                                phase=phase, mode="paused" if preserve_pause else "running",
                                arrived_at=None)
        elif name == "pause":
            if prepared["mode"] == "running":
                prepared["mode"] = "paused"
        elif name == "resume":
            if prepared["mode"] in {"idle", "stopped"}:
                raise ReferenceError("invalid_transition")
            if prepared["mode"] == "paused":
                if at + prepared["route"]["duration"] - prepared["elapsed"] > MAXIMUM:
                    raise ReferenceError("integer_range")
                prepared["mode"] = "running"
        elif name == "stop":
            if prepared["mode"] in {"running", "paused"}:
                prepared.update(mode="stopped", route=None, elapsed=None, progress=None,
                                phase=None, arrived_at=None)
        elif name != "advance":
            raise AssertionError("Unknown reference operation")
    except ReferenceError as error:
        return before, error.code
    if prepared != before:
        if before["revision"] == MAXIMUM:
            return before, "integer_range"
        prepared["revision"] = before["revision"] + 1
    return prepared, None


def reference_observation(state):
    route = state["route"]
    return {"now": str(state["now"]), "position": list(map(ratio_text, state["position"])),
            "mode": state["mode"], "revision": str(state["revision"]),
            "elapsed": None if state["elapsed"] is None else str(state["elapsed"]),
            "progress": ratio_text(state["progress"]), "phase": state["phase"],
            "arrived_at": None if state["arrived_at"] is None else str(state["arrived_at"]),
            "route_start": None if route is None else str(route["start"]),
            "route_duration": None if route is None else str(route["duration"])}


class ExecutionVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads((Path(__file__).parent / "fixtures" / "c04c3-vectors.json")
                               .read_text(encoding="utf-8"))["cases"]

    def make_execution(self, case):
        from noyau.contracts import StableId
        from noyau.route_execution import RouteExecution
        from noyau.spatial import Point
        from noyau.temporal import Clock
        from noyau.values import Unit
        ident = lambda value: StableId("execution-vector", value)
        clock = Clock(ident("clock"), ident("epoch"),
                      ratio(case["quantum_seconds"]) if "quantum_seconds" in case else None)
        unit = Unit(ident("metre"), ident("length"))
        point = Point(ident("frame"), tuple(map(ratio, case["origin"])), unit)
        execution = RouteExecution(clock, point, now=clock.instant(int(case["now"])),
                                   max_steps=case.get("max_steps", 256))
        return execution, clock

    def request(self, execution, clock, operation, *, prepare=False):
        from noyau.locomotion import DurationRule, SpeedRule
        from noyau.routes import MoveTo, WaitFor
        from noyau.spatial import Point
        current = execution.state.position

        def rule(row):
            if row is None:
                return None
            if row["kind"] == "duration":
                return DurationRule(clock.duration(int(row["ticks"])))
            return SpeedRule(clock, ratio(row["maximum"]))

        kwargs = {}
        if "expected_revision" in operation:
            kwargs["expected_revision"] = operation["expected_revision"]
        name = ("prepare_" if prepare else "") + operation["op"]
        method = getattr(execution, name)
        at = clock.instant(int(operation["at"]))
        if operation["op"] == "advance":
            return method(at, **kwargs)
        if operation["op"] in {"start", "replace"}:
            steps = tuple(WaitFor(clock.duration(int(row["ticks"]))) if row["kind"] == "wait"
                          else MoveTo(Point(current.frame, tuple(map(ratio, row["destination"])), current.unit),
                                      rule(row["rule"])) for row in operation["steps"])
            return method(steps, rule(operation.get("rule")), at=at, **kwargs)
        return method(at=at, **kwargs)

    def observation(self, state):
        return {"now": str(state.now.ticks), "position": list(map(ratio_text, state.position.coordinates)),
                "mode": state.mode, "revision": str(state.revision),
                "elapsed": None if state.elapsed is None else str(state.elapsed.ticks),
                "progress": ratio_text(state.progress), "phase": state.phase,
                "arrived_at": None if state.arrived_at is None else str(state.arrived_at.ticks),
                "route_start": None if state.route is None else str(state.route.start.ticks),
                "route_duration": None if state.route is None else str(state.route.duration.ticks)}

    def run_timeline(self, case, *, restore=False):
        from noyau.contracts import ContractError
        from noyau.route_execution_state import export_execution, restore_execution
        execution, clock = self.make_execution(case)
        model = initial_reference(case)
        self.assertEqual(self.observation(execution.state), reference_observation(model))
        for index, operation in enumerate(case["operations"]):
            with self.subTest(case=case["id"], operation=index, command=operation["op"]):
                previous = execution.state
                projected, error = reference_operation(model, operation, case)
                if "error" in operation:
                    self.assertEqual(error, operation["error"])
                else:
                    self.assertIsNone(error)
                    if "expected" in operation:
                        self.assertEqual(reference_observation(projected), operation["expected"])
                if error is not None:
                    with self.assertRaises(ContractError) as caught:
                        self.request(execution, clock, operation)
                    self.assertEqual(caught.exception.code, error)
                    self.assertIs(execution.state, previous)
                else:
                    self.request(execution, clock, operation)
                    self.assertEqual(self.observation(execution.state), reference_observation(projected))
                    if projected == model:
                        self.assertIs(execution.state, previous)
                    self.assertEqual(execution.state.position.frame, previous.position.frame)
                    self.assertEqual(execution.state.position.unit, previous.position.unit)
                    model = projected
                if restore:
                    wire = export_execution(execution)
                    self.assertEqual(set(wire), {"schema", "version", "clock", "now", "revision", "mode",
                                                 "position", "route", "elapsed", "arrived_at"})
                    restored = restore_execution(wire, max_steps=case.get("max_steps", 256))
                    self.assertEqual(self.observation(restored.state), reference_observation(model))
                    self.assertEqual(export_execution(restored), wire)
                    execution = restored
        return execution, clock, model

    def test_handwritten_timelines_match_independent_event_oracle(self):
        for case in self.cases:
            self.run_timeline(case)

    def test_optional_snapshots_resume_the_same_timelines_without_a_journal(self):
        for case in self.cases:
            self.run_timeline(case, restore=True)

    def test_generated_pause_wait_resume_profiles_match_independent_clock(self):
        count = 0
        for quantum, speed, target, wait_ticks, pause_hint in itertools.product(
                ("1/1", "1/2"), ("1/1", "2/1"),
                (("3/1", "0/1"), ("0/1", "4/1"), ("1/1", "1/1")), (0, 2), (0, 1, 3)):
            case = {"id": f"generated-{count}", "origin": ["0/1", "0/1"], "now": "2",
                    "quantum_seconds": quantum}
            start = {"op": "start", "at": "2", "steps": [
                {"kind": "move", "destination": list(target), "rule": None},
                {"kind": "wait", "ticks": str(wait_ticks)},
                {"kind": "move", "destination": ["4/1", "5/1"],
                 "rule": {"kind": "duration", "ticks": "3"}}],
                "rule": {"kind": "speed", "maximum": speed}}
            route = reference_route(tuple(map(ratio, case["origin"])), 2, start, case)
            pause_elapsed = min(pause_hint, route["duration"] - 1)
            pause_at = 2 + pause_elapsed
            case["operations"] = [start,
                {"op": "pause", "at": str(pause_at)},
                {"op": "advance", "at": str(pause_at + 3)},
                {"op": "resume", "at": str(pause_at + 5)},
                {"op": "advance", "at": str(2 + route["duration"] + 7)}]
            self.run_timeline(case, restore=count % 2 == 0)
            count += 1
        self.assertEqual(count, 72)

    def test_prepared_operations_are_passive_instance_bound_and_replay_limited(self):
        from noyau.contracts import ContractError
        case = {"origin": ["0/1", "0/1"], "now": "0"}
        execution, clock = self.make_execution(case)
        other, _ = self.make_execution(case)
        operation = {"op": "start", "at": "0", "steps": [
            {"kind": "move", "destination": ["6/1", "0/1"], "rule": None}],
            "rule": {"kind": "duration", "ticks": "6"}}
        before = execution.state
        plan = self.request(execution, clock, operation, prepare=True)
        self.assertIs(execution.state, before)
        self.assertIs(plan.before, before)
        self.assertEqual(plan.operation, "start")
        with self.assertRaises(ContractError) as caught:
            other.commit(plan)
        self.assertEqual(caught.exception.code, "foreign_plan")
        execution.commit(plan)
        self.assertIs(execution.state, plan.after)
        execution.commit(plan)
        self.assertIs(execution.state, plan.after)
        execution.advance(clock.instant(0))
        execution.commit(plan)
        self.assertIs(execution.state, plan.after)
        execution.pause(at=clock.instant(1))
        paused = execution.state
        with self.assertRaises(ContractError) as caught:
            execution.commit(plan)
        self.assertEqual(caught.exception.code, "stale_plan")
        self.assertIs(execution.state, paused)

    def test_failed_late_change_does_not_invalidate_an_existing_preparation(self):
        from noyau.contracts import ContractError
        case = {"origin": ["0/1", "0/1"], "now": "0"}
        execution, clock = self.make_execution(case)
        self.request(execution, clock, {"op": "start", "at": "0", "steps": [
            {"kind": "move", "destination": ["6/1", "0/1"], "rule": None}],
            "rule": {"kind": "duration", "ticks": "6"}})
        prepared = execution.prepare_advance(clock.instant(4))
        before = execution.state
        with self.assertRaises(ContractError) as caught:
            self.request(execution, clock, {"op": "replace", "at": "3", "steps": [
                {"kind": "move", "destination": ["9/1", "0/1"],
                 "rule": {"kind": "duration", "ticks": "0"}}], "rule": None})
        self.assertEqual(caught.exception.code, "zero_duration_motion")
        self.assertIs(execution.state, before)
        execution.commit(prepared)
        self.assertIs(execution.state, prepared.after)
        self.assertEqual(execution.state.position.coordinates, (4, 0))
        self.assertEqual(execution.state.revision, 2)


if __name__ == "__main__":
    unittest.main()
