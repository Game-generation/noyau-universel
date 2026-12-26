"""Dated prescribed movement, independently of physics and an executor."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from fractions import Fraction
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.contracts import ContractError, INT64_MAX, INT64_MIN, StableId
from noyau.locomotion import DurationRule, MovePlan, MoveSample, SpeedRule, plan_move
from noyau.spatial import Point
from noyau.temporal import Clock, Duration, Instant
from noyau.values import Unit


def ident(value):
    return StableId("locomotion-test", value)


class LocomotionTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"), Fraction(1, 4))
        self.frame = ident("world")
        self.unit = Unit(ident("metre"), ident("length"))

    def point(self, coordinates, *, frame=None, unit=None):
        return Point(frame or self.frame, coordinates, unit or self.unit)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_explicit_duration_preserves_inputs_and_defines_exact_finish(self):
        origin, destination = self.point((1, -2)), self.point((5, 6))
        start = self.clock.instant(10)
        rule = DurationRule(self.clock.duration(8))
        plan = plan_move(origin, destination, start, rule)
        self.assertIs(plan.origin, origin)
        self.assertIs(plan.destination, destination)
        self.assertIs(plan.start, start)
        self.assertIs(plan.rule, rule)
        self.assertIs(plan.duration, rule.duration)
        self.assertEqual(plan.finish, self.clock.instant(18))
        sample = plan.sample(self.clock.instant(12))
        self.assertEqual(sample.position.coordinates, (Fraction(2), Fraction(0)))
        self.assertEqual(sample.progress, Fraction(1, 4))
        self.assertEqual(sample.status, "active")

    def test_speed_in_2d_rounds_arrival_up_without_exceeding_maximum(self):
        clock = Clock(ident("seconds"), ident("epoch"), 1)
        plan = plan_move(self.point((0, 0)), self.point((3, 4)), clock.instant(10), SpeedRule(clock, 2))
        self.assertEqual(plan.duration.ticks, 3)
        self.assertEqual(plan.finish, clock.instant(13))
        self.assertEqual(plan.sample(clock.instant(11)).position.coordinates, (Fraction(1), Fraction(4, 3)))
        distance_squared = 25
        self.assertLessEqual(Fraction(distance_squared, plan.duration.ticks**2), 4)
        self.assertGreater(Fraction(distance_squared, (plan.duration.ticks - 1)**2), 4)

    def test_speed_in_3d_uses_exact_euclidean_distance_and_clock_quantum(self):
        plan = plan_move(self.point((0, 0, 0)), self.point((1, 2, 2)),
                         self.clock.instant(1), SpeedRule(self.clock, 2))
        self.assertEqual(plan.duration.ticks, 6)
        self.assertEqual(plan.finish, self.clock.instant(7))
        self.assertEqual(plan.sample(self.clock.instant(4)).position.coordinates,
                         (Fraction(1, 2), Fraction(1), Fraction(1)))

    def test_irrational_distance_is_not_rounded_through_a_float(self):
        clock = Clock(ident("seconds"), ident("epoch"), 1)
        origin, destination = self.point((0, 0)), self.point((1, 1))
        self.assertEqual(plan_move(origin, destination, clock.instant(0), SpeedRule(clock, 1)).duration.ticks, 2)
        self.assertEqual(plan_move(origin, destination, clock.instant(0), SpeedRule(clock, Fraction(3, 2))).duration.ticks, 1)
        # sqrt(MAX^2 + 1) is strictly greater than MAX although a binary
        # float cannot resolve that difference. Two ticks are required.
        large = plan_move(origin, self.point((INT64_MAX, 1)), clock.instant(0), SpeedRule(clock, INT64_MAX))
        self.assertEqual(large.duration.ticks, 2)

    def test_tiny_positive_distance_still_requires_one_tick(self):
        clock = Clock(ident("slow-clock"), ident("epoch"), INT64_MAX)
        plan = plan_move(self.point((0, 0)), self.point((Fraction(1, INT64_MAX), 0)),
                         clock.instant(0), SpeedRule(clock, INT64_MAX))
        self.assertEqual(plan.duration.ticks, 1)
        self.assertIs(plan.sample(clock.instant(1)).position, plan.destination)

    def test_sample_boundaries_share_endpoints_and_keep_requested_date(self):
        plan = plan_move(self.point((0, 0)), self.point((2, 4)), self.clock.instant(10),
                         DurationRule(self.clock.duration(4)))
        expected = ((9, "pending", Fraction(0), plan.origin),
                    (10, "active", Fraction(0), plan.origin),
                    (14, "arrived", Fraction(1), plan.destination),
                    (99, "arrived", Fraction(1), plan.destination))
        for tick, status, progress, endpoint in expected:
            at = self.clock.instant(tick)
            sample = plan.sample(at)
            self.assertIs(sample.at, at)
            self.assertIs(sample.position, endpoint)
            self.assertEqual((sample.status, sample.progress), (status, progress))

    def test_sampling_order_and_frequency_do_not_change_any_future_result(self):
        plan = plan_move(self.point((Fraction(1, 3), -4, 2)), self.point((Fraction(5, 3), 8, 6)),
                         self.clock.instant(5), DurationRule(self.clock.duration(12)))
        original_wire = codec.dumps(plan.to_wire())
        final = plan.sample(self.clock.instant(13))
        for tick in (17, 7, 5, 6, 12, 9, 8, 11, 10, 4, 16, 15, 14):
            plan.sample(self.clock.instant(tick))
        self.assertEqual(plan.sample(self.clock.instant(13)), final)
        self.assertEqual(final.position.coordinates, (Fraction(11, 9), Fraction(4), Fraction(14, 3)))
        self.assertEqual(codec.dumps(plan.to_wire()), original_wire)

    def test_logical_duration_needs_no_seconds_scale(self):
        logical = Clock(ident("logical"), ident("epoch"))
        plan = plan_move(self.point((0, 0)), self.point((4, 8)), logical.instant(0),
                         DurationRule(logical.duration(4)))
        self.assertEqual(plan.sample(logical.instant(2)).position.coordinates, (Fraction(2), Fraction(4)))
        self.assert_code("no_time_scale", SpeedRule, logical, 1)

    def test_zero_duration_cannot_move_and_zero_distance_can_wait(self):
        origin = self.point((3, 4))
        destination = self.point((3, 4))
        self.assertIsNot(origin, destination)
        immediate = plan_move(origin, destination, self.clock.instant(5), DurationRule(self.clock.duration(0)))
        self.assertEqual(immediate.finish, immediate.start)
        self.assertEqual(immediate.sample(self.clock.instant(4)).status, "pending")
        self.assertIs(immediate.sample(self.clock.instant(5)).position, destination)
        self.assertEqual(immediate.sample(self.clock.instant(5)).status, "arrived")
        self.assert_code("zero_duration_motion", plan_move, origin, self.point((3, 5)),
                         self.clock.instant(0), DurationRule(self.clock.duration(0)))
        wait = plan_move(origin, destination, self.clock.instant(5), DurationRule(self.clock.duration(6)))
        sample = wait.sample(self.clock.instant(8))
        self.assertIs(sample.position, origin)
        self.assertEqual((sample.status, sample.progress), ("active", Fraction(1, 2)))
        self.assertEqual(wait.finish, self.clock.instant(11))

    def test_stationary_speed_rule_arrives_immediately(self):
        origin, destination = self.point((1, 2, 3)), self.point((1, 2, 3))
        plan = plan_move(origin, destination, self.clock.instant(9), SpeedRule(self.clock, Fraction(1, 3)))
        self.assertEqual(plan.duration.ticks, 0)
        self.assertEqual(plan.finish, plan.start)
        self.assertIs(plan.sample(self.clock.instant(9)).position, destination)

    def test_large_private_differences_do_not_reject_representable_positions(self):
        plan = plan_move(self.point((INT64_MIN, 0)), self.point((INT64_MAX, 0)),
                         self.clock.instant(0), DurationRule(self.clock.duration(2)))
        self.assertEqual(plan.sample(self.clock.instant(1)).position.coordinates, (Fraction(-1, 2), Fraction(0)))
        self.assertIs(plan.sample(self.clock.instant(2)).position, plan.destination)

    def test_tick_and_finish_overflows_are_refused(self):
        origin, destination = self.point((0, 0)), self.point((1, 0))
        plan = plan_move(origin, destination, self.clock.instant(INT64_MAX - 1), DurationRule(self.clock.duration(1)))
        self.assertEqual(plan.finish.ticks, INT64_MAX)
        self.assert_code("integer_range", plan_move, origin, destination, self.clock.instant(INT64_MAX),
                         DurationRule(self.clock.duration(1)))
        very_slow = Clock(ident("slow"), ident("epoch"), Fraction(1, INT64_MAX))
        self.assert_code("integer_range", plan_move, origin, destination, very_slow.instant(0),
                         SpeedRule(very_slow, Fraction(1, INT64_MAX)))
        wait = plan_move(origin, origin, self.clock.instant(0), DurationRule(self.clock.duration(INT64_MAX)))
        self.assertEqual(wait.sample(self.clock.instant(INT64_MAX - 1)).progress, Fraction(INT64_MAX - 1, INT64_MAX))

    def test_speed_is_in_coordinate_units_without_hidden_unit_conversion(self):
        centimetre = Unit(ident("centimetre"), ident("length"), Fraction(1, 100))
        plan = plan_move(self.point((0, 0), unit=centimetre), self.point((100, 0), unit=centimetre),
                         self.clock.instant(0), SpeedRule(self.clock, 100))
        self.assertEqual(plan.duration.ticks, 4)  # 100 cm / (100 cm/s), at four ticks per second.
        self.assertIs(plan.sample(self.clock.instant(2)).position.unit, centimetre)
        self.assertEqual(plan.sample(self.clock.instant(2)).position.coordinates, (Fraction(50), Fraction(0)))

    def test_frame_dimension_and_unit_mismatches_require_explicit_conversion(self):
        origin = self.point((0, 0))
        rule = DurationRule(self.clock.duration(1))
        cases = ((self.point((1, 2), frame=ident("other-frame")), "frame_mismatch"),
                 (self.point((1, 2, 3)), "dimension_mismatch"),
                 (self.point((1, 2), unit=Unit(ident("cm"), ident("length"), Fraction(1, 100))), "unit_mismatch"),
                 (self.point((1, 2), unit=Unit(self.unit.id, self.unit.dimension, 2)), "unit_conflict"),
                 (self.point((1, 2), unit=Unit(ident("kg"), ident("mass"))), "incompatible_dimension"))
        for destination, code in cases:
            with self.subTest(code=code):
                self.assert_code(code, plan_move, origin, destination, self.clock.instant(0), rule)

    def test_clocks_cannot_be_mixed_for_either_rule_or_read(self):
        other = Clock(ident("other-clock"), ident("epoch"), 1)
        origin, destination = self.point((0, 0)), self.point((1, 2))
        for rule in (DurationRule(other.duration(1)), SpeedRule(other, 1)):
            self.assert_code("clock_mismatch", plan_move, origin, destination, self.clock.instant(0), rule)
        plan = plan_move(origin, destination, self.clock.instant(0), DurationRule(self.clock.duration(1)))
        self.assert_code("clock_mismatch", plan.sample, other.instant(1))

    def test_values_are_immutable_and_accept_only_canonical_types(self):
        origin, destination = self.point((0, 0)), self.point((1, 2))
        plan = plan_move(origin, destination, self.clock.instant(0), SpeedRule(self.clock, 2))
        with self.assertRaises(FrozenInstanceError):
            plan.finish = self.clock.instant(99)
        with self.assertRaises(FrozenInstanceError):
            plan.rule.maximum = 99
        with self.assertRaises(FrozenInstanceError):
            plan.sample(self.clock.instant(0)).status = "arrived"
        class OtherPoint(Point):
            pass
        class OtherClock(Clock):
            pass
        class OtherInstant(Instant):
            pass
        class OtherDuration(Duration):
            pass
        self.assert_code("invalid_point", plan_move, OtherPoint(self.frame, (0, 0), self.unit), destination,
                         self.clock.instant(0), plan.rule)
        self.assert_code("invalid_clock", SpeedRule, OtherClock(self.clock.id, self.clock.epoch, 1), 2)
        self.assert_code("invalid_time", plan.sample, OtherInstant(self.clock.id, 0))
        self.assert_code("invalid_duration", DurationRule, OtherDuration(self.clock.id, 1))
        for value in (True, 1.0, "1"):
            self.assert_code("invalid_rational", SpeedRule, self.clock, value)
        for value in (0, -1):
            self.assert_code("invalid_speed", SpeedRule, self.clock, value)
        self.assert_code("invalid_rule", plan_move, origin, destination, self.clock.instant(0), {"speed": 1})

    def test_rule_plan_and_sample_subclasses_are_not_silently_canonicalized(self):
        class OtherDurationRule(DurationRule):
            pass
        class OtherSpeedRule(SpeedRule):
            pass
        class OtherPlan(MovePlan):
            pass
        class OtherSample(MoveSample):
            pass
        self.assert_code("invalid_rule", OtherDurationRule, self.clock.duration(1))
        self.assert_code("invalid_rule", OtherSpeedRule, self.clock, 1)
        self.assert_code("invalid_plan", OtherPlan, self.point((0, 0)), self.point((1, 0)),
                         self.clock.instant(0), DurationRule(self.clock.duration(1)))
        self.assert_code("invalid_sample", OtherSample, self.clock.instant(0), self.point((0, 0)), 0, "active")

    def test_rule_and_plan_wire_roundtrips_recompute_derived_values(self):
        for rule in (DurationRule(self.clock.duration(5)), SpeedRule(self.clock, Fraction(2, 3))):
            restored_rule = type(rule).from_wire(codec.loads(codec.dumps(rule.to_wire())))
            self.assertEqual(restored_rule, rule)
            plan = plan_move(self.point((Fraction(1, 3), -2)), self.point((5, 6)), self.clock.instant(4), rule)
            restored = MovePlan.from_wire(codec.loads(codec.dumps(plan.to_wire())))
            self.assertEqual(restored, plan)
            self.assertNotIn("finish", plan.to_wire())
            self.assertNotIn("duration", plan.to_wire())
            self.assertNotIn("_delta", plan.to_wire())
            self.assertEqual(restored.sample(plan.finish), plan.sample(plan.finish))
            changed_view = plan.to_wire()
            changed_view["origin"]["coordinates"][0]["numerator"] = "99"
            self.assertEqual(plan.origin.coordinates[0], Fraction(1, 3))

    def test_wire_rejects_duplicate_derived_fields_and_invalid_versions(self):
        plan = plan_move(self.point((0, 0)), self.point((1, 0)), self.clock.instant(0),
                         DurationRule(self.clock.duration(1)))
        wire = plan.to_wire()
        wire["finish"] = self.clock.instant(99).to_wire()
        self.assert_code("invalid_record", MovePlan.from_wire, wire)
        for value, constructor in ((plan.to_wire(), MovePlan.from_wire),
                                   (plan.rule.to_wire(), DurationRule.from_wire),
                                   (SpeedRule(self.clock, 1).to_wire(), SpeedRule.from_wire)):
            for version in (True, "1", 0, 2):
                changed = deepcopy(value)
                changed["version"] = version
                self.assert_code("unsupported_version", constructor, changed)
        speed = SpeedRule(self.clock, 1).to_wire()
        speed["maximum"] = {"numerator": "2", "denominator": "2"}
        self.assert_code("noncanonical_rational", SpeedRule.from_wire, speed)
        bad = plan.to_wire()
        bad["rule"]["schema"] = "unavailable.rule"
        self.assert_code("unsupported_schema", MovePlan.from_wire, bad)

    def test_portable_plan_must_fit_complete_codec_budget(self):
        args = (self.point((0, 0)), self.point((1, 0)), self.clock.instant(0), DurationRule(self.clock.duration(1)))
        size = len(codec.dumps(plan_move(*args).to_wire()).encode("utf-8"))
        with patch.object(codec, "MAX_BYTES", size - 1):
            self.assert_code("json_size", plan_move, *args)

    def test_import_needs_no_domain_executor_physics_or_graphics(self):
        code = (
            "import sys\n"
            "import noyau.locomotion\n"
            "for name in ('noyau.commands', 'noyau.delivery', 'noyau.information', 'noyau.relations', "
            "'noyau.occupancy', 'noyau.motion', 'noyau.mechanics', 'noyau.graphics', 'tkinter'):\n"
            "    assert name not in sys.modules, name\n"
        )
        result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
