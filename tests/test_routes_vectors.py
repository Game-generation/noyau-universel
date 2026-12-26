"""Handwritten route vectors and a separate cumulative-time reference model."""

from fractions import Fraction
import itertools
import json
from pathlib import Path
import unittest

from noyau import codec
from noyau.contracts import ContractError, StableId
from noyau.locomotion import DurationRule, SpeedRule
from noyau.routes import MoveTo, RoutePlan, WaitFor, plan_route
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


MAXIMUM = 2**63 - 1
MINIMUM = -(2**63)


def ident(value):
    return StableId("route-vector", value)


def ratio(value):
    result = Fraction(value)
    if value != f"{result.numerator}/{result.denominator}":
        raise ValueError("Fixture values must be reduced p/q strings")
    return result


def ratio_text(value):
    return f"{value.numerator}/{value.denominator}"


def speed_duration(left, right, maximum, quantum):
    """Independent bounded search, without roots or production helpers."""
    squared = sum((b - a) ** 2 for a, b in zip(left, right))
    for ticks in range(10001):
        if squared <= (maximum * quantum * ticks) ** 2:
            return ticks
    raise AssertionError("Oracle bound does not cover this fixture")


def oracle_route(case):
    """Build a simple list by accumulation, with no production objects."""
    if len(case["steps"]) > case.get("max_steps", 256):
        return {"construction_error": "route_budget_exceeded"}
    point = tuple(map(ratio, case["origin"]))
    cursor = int(case["start"])
    stages = []
    for row in case["steps"]:
        if row["kind"] == "wait":
            destination, duration = point, int(row["ticks"])
        elif row["kind"] == "move":
            destination = tuple(map(ratio, row["destination"]))
            rule = row["rule"] if row["rule"] is not None else case["rule"]
            if rule is None:
                return {"construction_error": "missing_rule"}
            if rule["kind"] == "duration":
                duration = int(rule["ticks"])
                if duration == 0 and point != destination:
                    return {"construction_error": "zero_duration_motion"}
            elif rule["kind"] == "speed":
                duration = speed_duration(point, destination, ratio(rule["maximum"]),
                                          ratio(case["quantum_seconds"]))
            else:
                raise AssertionError("Unknown reference rule")
        else:
            raise AssertionError("Unknown reference step")
        end = cursor + duration
        if not 0 <= end <= MAXIMUM:
            return {"construction_error": "integer_range"}
        stages.append((cursor, end, point, destination))
        cursor, point = end, destination
    return {"duration": str(cursor - int(case["start"])), "finish": str(cursor),
            "destination": point, "stages": stages}


def oracle_sample(case, tick):
    expected = oracle_route(case)
    if "construction_error" in expected:
        raise AssertionError("Cannot sample a refused route")
    start, finish = int(case["start"]), int(expected["finish"])
    index = local = None
    if tick < start:
        point, progress, status = tuple(map(ratio, case["origin"])), Fraction(0), "pending"
    elif tick >= finish:
        point, progress, status = expected["destination"], Fraction(1), "arrived"
    else:
        progress = Fraction(tick - start, finish - start)
        # A linear scan is deliberately independent of the binary search in
        # the implementation. It also checks every zero-duration boundary.
        for index, (left_at, right_at, left, right) in enumerate(expected["stages"]):
            if left_at <= tick < right_at:
                local = Fraction(tick - left_at, right_at - left_at)
                point = tuple((1 - local) * a + local * b for a, b in zip(left, right))
                status = "waiting" if left == right else "moving"
                break
        else:
            raise AssertionError("Reference timeline has an uncovered active instant")
    if any(not MINIMUM <= value.numerator <= MAXIMUM or value.denominator > MAXIMUM
           for value in point):
        return {"at": str(tick), "error": "unrepresentable_position"}
    return {"at": str(tick), "status": status, "progress": ratio_text(progress),
            "position": list(map(ratio_text, point)), "step_index": index,
            "step_progress": None if local is None else ratio_text(local)}


class RouteVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vectors = json.loads((Path(__file__).parent / "fixtures" / "c04c2-vectors.json")
                                 .read_text(encoding="utf-8"))

    def make_plan(self, case):
        clock = Clock(ident("clock"), ident("epoch"),
                      ratio(case["quantum_seconds"]) if "quantum_seconds" in case else None)
        unit_row = case.get("unit", {"id": "metre", "scale": "1/1"})
        unit = Unit(ident(unit_row["id"]), ident("length"), ratio(unit_row["scale"]))

        def point(values):
            return Point(ident("frame"), tuple(map(ratio, values)), unit)

        def rule(row):
            if row is None:
                return None
            if row["kind"] == "duration":
                return DurationRule(clock.duration(int(row["ticks"])))
            return SpeedRule(clock, ratio(row["maximum"]))

        steps = tuple(WaitFor(clock.duration(int(row["ticks"]))) if row["kind"] == "wait"
                      else MoveTo(point(row["destination"]), rule(row["rule"]))
                      for row in case["steps"])
        plan = plan_route(point(case["origin"]), steps, clock.instant(int(case["start"])),
                          rule(case["rule"]), max_steps=case.get("max_steps", 256))
        return plan, clock

    def observation(self, plan, clock, tick):
        try:
            sample = plan.sample(clock.instant(tick))
        except ContractError as error:
            return {"at": str(tick), "error": error.code}
        self.assertEqual(sample.at, clock.instant(tick))
        self.assertEqual(sample.position.frame, plan.origin.frame)
        self.assertEqual(sample.position.unit, plan.origin.unit)
        return {"at": str(tick), "status": sample.status,
                "progress": ratio_text(sample.progress),
                "position": list(map(ratio_text, sample.position.coordinates)),
                "step_index": sample.step_index,
                "step_progress": None if sample.step_progress is None else ratio_text(sample.step_progress)}

    def test_handwritten_routes_match_independent_timeline_oracle(self):
        self.assertEqual(self.vectors["schema"], "noyau.c04c2_vectors")
        self.assertEqual(self.vectors["version"], 1)
        self.assertEqual(len(self.vectors["cases"]), 14)
        for case in self.vectors["cases"]:
            with self.subTest(case=case["name"]):
                expected = oracle_route(case)
                if "construction_error" in case:
                    self.assertEqual(expected, {"construction_error": case["construction_error"]})
                else:
                    self.assertEqual(expected["duration"], case["duration"])
                    self.assertEqual(expected["finish"], case["finish"])
                    for row in case["samples"]:
                        self.assertEqual(oracle_sample(case, int(row["at"])), row)

    def test_route_vectors_and_explicit_input_only_round_trip(self):
        for case in self.vectors["cases"]:
            with self.subTest(case=case["name"]):
                if "construction_error" in case:
                    with self.assertRaises(ContractError) as error:
                        self.make_plan(case)
                    self.assertEqual(error.exception.code, case["construction_error"])
                    continue
                plan, clock = self.make_plan(case)
                self.assertEqual(str(plan.duration.ticks), case["duration"])
                self.assertEqual(str(plan.finish.ticks), case["finish"])
                record = plan.to_wire()
                self.assertEqual(set(record), {"schema", "version", "origin", "start", "rule", "steps"})
                source = codec.dumps(record)
                restored = RoutePlan.from_wire(codec.loads(source))
                self.assertEqual(restored, plan)
                for candidate in (plan, restored):
                    for row in case["samples"]:
                        self.assertEqual(self.observation(candidate, clock, int(row["at"])), row)
                    self.assertEqual(codec.dumps(candidate.to_wire()), source)

    def test_dense_sparse_reverse_and_repeated_queries_preserve_route(self):
        for case in self.vectors["cases"]:
            if "construction_error" in case:
                continue
            with self.subTest(case=case["name"]):
                plan, clock = self.make_plan(case)
                source = codec.dumps(plan.to_wire())
                sparse = [int(row["at"]) for row in case["samples"]]
                dense = list(range(int(case["start"]), int(case["finish"]) + 1))
                for schedule in (sparse, dense, list(reversed(dense)), sparse * 3):
                    for tick in schedule:
                        self.assertEqual(self.observation(plan, clock, tick), oracle_sample(case, tick))
                    self.assertEqual(codec.dumps(plan.to_wire()), source)

    def test_small_routes_match_independent_speed_and_wait_oracle(self):
        count = 0
        for first, change, wait, quantum, maximum in itertools.product(
            ((0, 0), (1, 0), (1, 1)), ((0, 0), (0, 1), (-1, 1)),
            (0, 1, 3), (Fraction(1, 2), Fraction(1)), (Fraction(1), Fraction(2)),
        ):
            second = tuple(a + b for a, b in zip(first, change))
            case = {
                "name": "independent-speed-route", "origin": ["0/1", "0/1"], "start": "2",
                "quantum_seconds": ratio_text(quantum),
                "rule": {"kind": "speed", "maximum": ratio_text(maximum)},
                "steps": [
                    {"kind": "move", "destination": [ratio_text(Fraction(v)) for v in first], "rule": None},
                    {"kind": "wait", "ticks": str(wait)},
                    {"kind": "move", "destination": [ratio_text(Fraction(v)) for v in second], "rule": None},
                ],
            }
            with self.subTest(first=first, change=change, wait=wait, quantum=quantum, maximum=maximum):
                expected = oracle_route(case)
                plan, clock = self.make_plan(case)
                self.assertEqual(plan.duration.ticks, int(expected["duration"]))
                self.assertEqual(plan.finish.ticks, int(expected["finish"]))
                for tick in range(1, int(expected["finish"]) + 2):
                    self.assertEqual(self.observation(plan, clock, tick), oracle_sample(case, tick))
                count += 1
        self.assertEqual(count, 108)


if __name__ == "__main__":
    unittest.main()
