"""Handwritten motion vectors and independent exact bounded-time oracles."""

from fractions import Fraction
import itertools
import json
from pathlib import Path
import unittest

from noyau import codec
from noyau.contracts import ContractError, StableId
from noyau.locomotion import DurationRule, MovePlan, SpeedRule, plan_move
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


MAXIMUM = 2**63 - 1
MINIMUM = -(2**63)


def ident(value):
    return StableId("vector", value)


def ratio(value):
    parsed = Fraction(value)
    if value != f"{parsed.numerator}/{parsed.denominator}":
        raise ValueError("Fixture values must be reduced p/q strings")
    return parsed


def ratio_text(value):
    return f"{value.numerator}/{value.denominator}"


def first_tick(squared_distance, per_tick, limit=10000):
    """Independent bounded search: no square root or production helper."""
    for ticks in range(limit + 1):
        if squared_distance <= (per_tick * ticks) ** 2:
            return ticks
    raise AssertionError("Oracle limit does not cover this test input")


def oracle_plan(case):
    origin = tuple(map(ratio, case["origin"]))
    destination = tuple(map(ratio, case["destination"]))
    start = int(case["start"])
    rule = case["rule"]
    if rule["kind"] == "duration":
        duration = int(rule["ticks"])
    elif rule["kind"] == "speed":
        squared_distance = sum((right - left) ** 2 for left, right in zip(origin, destination))
        per_tick = ratio(rule["maximum"]) * ratio(rule["quantum_seconds"])
        duration = first_tick(squared_distance, per_tick)
    else:
        raise AssertionError("Unknown fixture rule")
    finish = start + duration
    if not 0 <= finish <= MAXIMUM:
        return {"construction_error": "integer_range"}
    return {"duration": str(duration), "finish": str(finish)}


def oracle_sample(case, ticks):
    origin, destination = tuple(map(ratio, case["origin"])), tuple(map(ratio, case["destination"]))
    start, finish, duration = int(case["start"]), int(case["finish"]), int(case["duration"])
    if ticks < start:
        progress, status = Fraction(0), "pending"
    elif ticks >= finish:
        progress, status = Fraction(1), "arrived"
    else:
        progress, status = Fraction(ticks - start, duration), "active"
    # Barycentric evaluation, rather than the implementation's cached delta.
    coordinates = tuple((1 - progress) * left + progress * right
                        for left, right in zip(origin, destination))
    if any(not MINIMUM <= value.numerator <= MAXIMUM or value.denominator > MAXIMUM
           for value in coordinates):
        return {"at": str(ticks), "error": "unrepresentable_position"}
    return {"at": str(ticks), "status": status, "progress": ratio_text(progress),
            "position": list(map(ratio_text, coordinates))}


class LocomotionVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).parent / "fixtures" / "c04c1-vectors.json"
        cls.vectors = json.loads(path.read_text(encoding="utf-8"))

    def make_plan(self, case):
        rule = case["rule"]
        clock = Clock(ident("clock"), ident("epoch"),
                      ratio(rule["quantum_seconds"]) if rule["kind"] == "speed" else None)
        unit_row = case.get("unit", {"id": "metre", "scale": "1/1"})
        unit = Unit(ident(unit_row["id"]), ident("length"), ratio(unit_row["scale"]))
        origin = Point(ident("frame"), tuple(map(ratio, case["origin"])), unit)
        destination = Point(ident("frame"), tuple(map(ratio, case["destination"])), unit)
        definition = (DurationRule(clock.duration(int(rule["ticks"])))
                      if rule["kind"] == "duration" else SpeedRule(clock, ratio(rule["maximum"])))
        return plan_move(origin, destination, clock.instant(int(case["start"])), definition), clock

    def observation(self, plan, clock, ticks):
        try:
            sample = plan.sample(clock.instant(ticks))
        except ContractError as error:
            return {"at": str(ticks), "error": error.code}
        self.assertEqual(sample.at, clock.instant(ticks))
        self.assertEqual(sample.position.unit, plan.origin.unit)
        self.assertEqual(sample.position.frame, plan.origin.frame)
        return {"at": str(ticks), "status": sample.status,
                "progress": ratio_text(sample.progress),
                "position": list(map(ratio_text, sample.position.coordinates))}

    def test_handwritten_vectors_match_independent_oracle(self):
        self.assertEqual(self.vectors["schema"], "noyau.c04c1_vectors")
        self.assertEqual(self.vectors["version"], 1)
        self.assertEqual(len(self.vectors["cases"]), 12)
        for case in self.vectors["cases"]:
            with self.subTest(case=case["name"]):
                calculated = oracle_plan(case)
                if "construction_error" in case:
                    self.assertEqual(calculated, {"construction_error": case["construction_error"]})
                else:
                    self.assertEqual(calculated, {"duration": case["duration"], "finish": case["finish"]})
                    for row in case["samples"]:
                        self.assertEqual(oracle_sample(case, int(row["at"])), row)

    def test_portable_results_and_input_only_round_trip(self):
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
                wire = codec.dumps(plan.to_wire())
                restored = MovePlan.from_wire(codec.loads(wire))
                self.assertEqual(restored, plan)
                for candidate in (plan, restored):
                    for row in case["samples"]:
                        self.assertEqual(self.observation(candidate, clock, int(row["at"])), row)
                    self.assertEqual(codec.dumps(candidate.to_wire()), wire)

    def test_query_cadence_order_and_repetition_do_not_change_positions(self):
        for case in self.vectors["cases"]:
            if "construction_error" in case:
                continue
            with self.subTest(case=case["name"]):
                plan, clock = self.make_plan(case)
                source = codec.dumps(plan.to_wire())
                sparse = [int(row["at"]) for row in case["samples"]]
                dense = list(range(int(case["start"]), int(case["finish"]) + 1))
                schedules = (sparse, dense, list(reversed(dense)), sparse * 3)
                expected_sparse = [oracle_sample(case, tick) for tick in sparse]
                for schedule in schedules:
                    for tick in schedule:
                        self.assertEqual(self.observation(plan, clock, tick), oracle_sample(case, tick))
                    self.assertEqual([self.observation(plan, clock, tick) for tick in sparse], expected_sparse)
                    self.assertEqual(codec.dumps(plan.to_wire()), source)

    def test_bounded_speed_cases_choose_first_admissible_tick(self):
        # All tick counts are independently found by bounded integer search.
        # Replacing ceil by floor, rounding distance first, or using a
        # Manhattan distance changes at least one of these small cases.
        unit = Unit(ident("metre"), ident("length"))
        differences = list(itertools.product(range(-2, 3), repeat=2)) + [(1, 1, 1), (1, 2, 2)]
        for difference, quantum, maximum in itertools.product(
            differences, (Fraction(1, 4), Fraction(2, 3), Fraction(1)),
            (Fraction(1, 3), Fraction(1), Fraction(5, 2)),
        ):
            with self.subTest(difference=difference, quantum=quantum, maximum=maximum):
                clock = Clock(ident("clock"), ident("epoch"), quantum)
                origin = Point(ident("frame"), (Fraction(0),) * len(difference), unit)
                destination = Point(ident("frame"), tuple(map(Fraction, difference)), unit)
                plan = plan_move(origin, destination, clock.instant(4), SpeedRule(clock, maximum))
                squared_distance = sum(Fraction(component) ** 2 for component in difference)
                expected = first_tick(squared_distance, maximum * quantum, limit=128)
                self.assertEqual(plan.duration.ticks, expected)
                self.assertEqual(plan.finish.ticks, 4 + expected)
                self.assertEqual(plan.sample(plan.finish).position, destination)


if __name__ == "__main__":
    unittest.main()
