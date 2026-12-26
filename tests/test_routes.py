"""Whole prescribed routes, explicit waiting and optional export."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from fractions import Fraction
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.contracts import ContractError, INT64_MAX, INT64_MIN, StableId
from noyau.locomotion import DurationRule, MovePlan, SpeedRule
from noyau.routes import MAX_ROUTE_STEPS, MoveTo, RoutePlan, RouteSample, WaitFor, plan_route
from noyau.spatial import Point
from noyau.temporal import Clock, Duration, Instant
from noyau.values import Unit


def ident(value):
    return StableId("route-test", value)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"), Fraction(1, 4))
        self.frame = ident("world")
        self.unit = Unit(ident("metre"), ident("length"))
        self.origin = self.point((0, 0))

    def point(self, coordinates, *, frame=None, unit=None):
        return Point(frame or self.frame, coordinates, unit or self.unit)

    def duration_rule(self, ticks):
        return DurationRule(self.clock.duration(ticks))

    def route(self, steps, *, start=10, rule=None, **options):
        return plan_route(self.origin, steps, self.clock.instant(start), rule, **options)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_corner_and_wait_follow_supplied_steps_without_a_diagonal_shortcut(self):
        corner, destination = self.point((4, 0)), self.point((4, 8))
        route = self.route([MoveTo(corner), WaitFor(self.clock.duration(3)), MoveTo(destination)],
                           rule=self.duration_rule(4))
        self.assertEqual(route.duration.ticks, 11)
        self.assertEqual(route.finish, self.clock.instant(21))
        expected = ((10, (0, 0), "moving", 0, Fraction(0)),
                    (12, (2, 0), "moving", 0, Fraction(1, 2)),
                    (14, (4, 0), "waiting", 1, Fraction(0)),
                    (16, (4, 0), "waiting", 1, Fraction(2, 3)),
                    (17, (4, 0), "moving", 2, Fraction(0)),
                    (19, (4, 4), "moving", 2, Fraction(1, 2)))
        for tick, coordinates, status, index, step_progress in expected:
            with self.subTest(tick=tick):
                sample = route.sample(self.clock.instant(tick))
                self.assertEqual(sample.position.coordinates, coordinates)
                self.assertEqual((sample.status, sample.step_index, sample.step_progress),
                                 (status, index, step_progress))
                self.assertEqual(sample.progress, Fraction(tick - 10, 11))

    def test_pending_and_arrival_share_endpoints_without_an_active_step(self):
        destination = self.point((3, 0))
        route = self.route((MoveTo(destination),), rule=self.duration_rule(4))
        for tick, position, status, progress in ((9, self.origin, "pending", Fraction(0)),
                                                (14, destination, "arrived", Fraction(1)),
                                                (99, destination, "arrived", Fraction(1))):
            at = self.clock.instant(tick)
            sample = route.sample(at)
            self.assertIs(sample.at, at)
            self.assertIs(sample.position, position)
            self.assertEqual((sample.status, sample.progress), (status, progress))
            self.assertIsNone(sample.step_index)
            self.assertIsNone(sample.step_progress)

    def test_common_duration_is_per_move_and_override_does_not_change_other_steps(self):
        common, override = self.duration_rule(2), self.duration_rule(5)
        steps = (MoveTo(self.point((1, 0))), MoveTo(self.point((2, 0)), override),
                 MoveTo(self.point((3, 0))))
        route = self.route(steps, rule=common)
        self.assertIs(route.rule, common)
        self.assertEqual(tuple(s.duration.ticks for s in route.segments), (2, 5, 2))
        self.assertIs(route.segments[0].rule, common)
        self.assertIs(route.segments[1].rule, override)
        self.assertIs(route.segments[2].rule, common)
        self.assertEqual(route.duration.ticks, 9)

    def test_speed_override_and_mixed_rules_keep_separate_segment_arrivals(self):
        common = SpeedRule(self.clock, 2)
        faster = SpeedRule(self.clock, 4)
        route = self.route((MoveTo(self.point((3, 4))), MoveTo(self.point((3, 6)), faster),
                            MoveTo(self.point((3, 8)), self.duration_rule(3))), rule=common)
        self.assertEqual(tuple(s.duration.ticks for s in route.segments), (10, 2, 3))
        self.assertEqual(route.finish.ticks, 25)
        self.assertEqual(route.sample(self.clock.instant(21)).position.coordinates, (3, 5))

    def test_explicit_waits_work_without_a_common_rule_or_seconds_scale(self):
        logical = Clock(ident("logical"), ident("logical-epoch"))
        route = plan_route(self.origin, [WaitFor(logical.duration(6))], logical.instant(2))
        self.assertEqual(route.sample(logical.instant(5)).status, "waiting")
        self.assertIs(route.sample(logical.instant(5)).position, self.origin)
        self.assertEqual(route.duration.ticks, 6)
        self.assertEqual(route.finish.ticks, 8)

    def test_global_progress_counts_waiting_time_not_covered_distance(self):
        route = self.route((MoveTo(self.point((100, 0)), self.duration_rule(2)),
                            WaitFor(self.clock.duration(8))))
        sample = route.sample(self.clock.instant(12))
        self.assertEqual(sample.position.coordinates, (100, 0))
        self.assertEqual(sample.status, "waiting")
        self.assertEqual(sample.progress, Fraction(1, 5))

    def test_empty_route_and_all_zero_steps_arrive_at_start(self):
        empty = self.route([], max_steps=0)
        self.assertEqual(empty.steps, ())
        self.assertEqual(empty.segments, ())
        self.assertIs(empty.finish, empty.start)
        self.assertIs(empty.destination, self.origin)
        zero = self.route((WaitFor(self.clock.duration(0)),
                           MoveTo(self.origin, self.duration_rule(0)),
                           MoveTo(self.origin, SpeedRule(self.clock, 1))))
        for route in (empty, zero):
            self.assertEqual(route.duration.ticks, 0)
            self.assertEqual(route.sample(self.clock.instant(9)).status, "pending")
            self.assertEqual(route.sample(self.clock.instant(10)).status, "arrived")
            self.assertEqual(route.sample(self.clock.instant(11)).progress, 1)

    def test_boundary_skips_zero_duration_steps_and_selects_next_active_step(self):
        corner = self.point((2, 0))
        route = self.route((WaitFor(self.clock.duration(0)),
                            MoveTo(corner, self.duration_rule(2)),
                            WaitFor(self.clock.duration(0)),
                            MoveTo(corner, SpeedRule(self.clock, 1)),
                            WaitFor(self.clock.duration(3)),
                            MoveTo(self.point((2, 2)), self.duration_rule(2)),
                            WaitFor(self.clock.duration(0))))
        self.assertEqual(route.sample(self.clock.instant(10)).step_index, 1)
        at_corner = route.sample(self.clock.instant(12))
        self.assertEqual((at_corner.step_index, at_corner.status), (4, "waiting"))
        self.assertEqual(route.sample(self.clock.instant(15)).step_index, 5)
        self.assertEqual(route.sample(self.clock.instant(17)).status, "arrived")

    def test_zero_displacement_duration_move_is_reported_as_waiting(self):
        route = self.route((MoveTo(self.origin),), rule=self.duration_rule(4))
        sample = route.sample(self.clock.instant(12))
        self.assertEqual((sample.status, sample.step_index, sample.step_progress), ("waiting", 0, Fraction(1, 2)))
        self.assertIs(sample.position, self.origin)

    def test_nonzero_displacement_cannot_use_zero_duration(self):
        self.assert_code("zero_duration_motion", self.route, (MoveTo(self.point((1, 0))),),
                         rule=self.duration_rule(0))

    def test_dense_sparse_and_reverse_queries_do_not_change_source_or_future(self):
        route = self.route((MoveTo(self.point((4, 0))), WaitFor(self.clock.duration(3)),
                            MoveTo(self.point((4, 8)))), rule=self.duration_rule(4))
        expected = route.sample(self.clock.instant(19))
        before = route.to_wire()
        for tick in (21, 19, 9, 10, 12, 14, 11, 20, 13, 16, 15, 17, 18):
            route.sample(self.clock.instant(tick))
        self.assertEqual(route.sample(self.clock.instant(19)), expected)
        self.assertEqual(route.to_wire(), before)

    def test_three_dimensional_route_uses_whole_coordinates_without_grid_snapping(self):
        origin = self.point((Fraction(1, 3), 0, 0))
        corner = self.point((Fraction(1, 3), 2, 4))
        route = plan_route(origin, (MoveTo(corner), MoveTo(self.point((Fraction(2, 3), 2, 4)))),
                           self.clock.instant(0), self.duration_rule(4))
        self.assertEqual(route.sample(self.clock.instant(2)).position.coordinates, (Fraction(1, 3), 1, 2))
        self.assertEqual(route.sample(self.clock.instant(6)).position.coordinates, (Fraction(1, 2), 2, 4))

    def test_read_samples_only_one_segment_and_does_not_encode_or_record_history(self):
        route = self.route(tuple(MoveTo(self.point((i, 0))) for i in range(1, 65)),
                           rule=self.duration_rule(2))
        original = MovePlan.sample
        calls = []
        def count_segment(segment, at):
            calls.append(segment)
            return original(segment, at)
        with patch.object(MovePlan, "sample", count_segment), \
             patch.object(codec, "dumps", side_effect=AssertionError("Unexpected encoding")):
            sample = route.sample(self.clock.instant(137))
        self.assertEqual(sample.position.coordinates, (Fraction(127, 2), 0))
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0], route.segments[63])

    def test_step_budget_refuses_whole_input_before_preparing_any_segment(self):
        with patch("noyau.routes.MovePlan", side_effect=AssertionError("Unexpected preparation")):
            self.assert_code("route_budget_exceeded", self.route, (object(), object()), max_steps=1)
            self.assert_code("route_budget_exceeded", self.route, (WaitFor(self.clock.duration(1)),), max_steps=0)
        for invalid, code in ((True, "invalid_integer"), (1.0, "invalid_integer"),
                              (-1, "integer_range"), (MAX_ROUTE_STEPS + 1, "integer_range")):
            self.assert_code(code, self.route, (), max_steps=invalid)

    def test_invalid_late_step_does_not_change_input_or_an_existing_route(self):
        first = MoveTo(self.point((1, 0)), self.duration_rule(2))
        existing = self.route((first,))
        before = existing.sample(existing.finish)
        steps = [first, WaitFor(Clock(ident("other"), ident("epoch")).duration(3))]
        supplied = tuple(steps)
        self.assert_code("clock_mismatch", self.route, steps)
        self.assertEqual(tuple(steps), supplied)
        self.assertEqual(existing.sample(existing.finish), before)

    def test_input_sequence_is_copied_but_immutable_values_and_rules_are_shared(self):
        common = self.duration_rule(2)
        step = MoveTo(self.point((1, 0)))
        steps = [step]
        route = self.route(steps, rule=common)
        steps.clear()
        self.assertEqual(route.steps, (step,))
        self.assertIs(route.steps[0], step)
        self.assertIs(route.segments[0].rule, common)
        for obj, attr, value in ((route, "finish", self.clock.instant(99)),
                                 (step, "rule", common),
                                 (WaitFor(self.clock.duration(2)), "duration", self.clock.duration(3)),
                                 (route.sample(route.start), "status", "arrived")):
            with self.assertRaises(FrozenInstanceError):
                setattr(obj, attr, value)

    def test_missing_rule_is_explicit_and_unused_default_does_not_control_waits(self):
        self.assert_code("missing_rule", self.route, (MoveTo(self.point((1, 0))),))
        unused_clock = Clock(ident("unused"), ident("epoch"), 1)
        unused = SpeedRule(unused_clock, 99)
        route = self.route((WaitFor(self.clock.duration(2)),), rule=unused)
        self.assertEqual(route.duration.ticks, 2)
        self.assertEqual(RoutePlan.from_wire(route.to_wire()), route)

    def test_mixed_clock_identities_are_refused_in_rules_waits_and_queries(self):
        other = Clock(ident("other"), ident("epoch"), 1)
        for step in (MoveTo(self.point((1, 0)), SpeedRule(other, 1)),
                     MoveTo(self.point((1, 0)), DurationRule(other.duration(1))),
                     WaitFor(other.duration(1))):
            self.assert_code("clock_mismatch", self.route, (step,))
        route = self.route((), max_steps=0)
        self.assert_code("clock_mismatch", route.sample, other.instant(10))

    def test_same_speed_clock_identity_with_conflicting_scale_or_epoch_is_refused(self):
        for other in (Clock(self.clock.id, self.clock.epoch, Fraction(1, 2)),
                      Clock(self.clock.id, ident("different-epoch"), self.clock.quantum_seconds)):
            steps = (MoveTo(self.point((1, 0)), SpeedRule(self.clock, 1)),
                     MoveTo(self.point((2, 0)), SpeedRule(other, 1)))
            self.assert_code("clock_conflict", self.route, steps)
        same = Clock(self.clock.id, self.clock.epoch, self.clock.quantum_seconds)
        route = self.route((MoveTo(self.point((1, 0)), SpeedRule(self.clock, 1)),
                            MoveTo(self.point((2, 0)), SpeedRule(same, 2))))
        self.assertEqual(route.duration.ticks, 6)

    def test_frame_dimension_and_units_still_require_explicit_conversion(self):
        invalid = ((self.point((1, 0), frame=ident("other")), "frame_mismatch"),
                   (self.point((1, 0, 0)), "dimension_mismatch"),
                   (self.point((1, 0), unit=Unit(ident("cm"), ident("length"), Fraction(1, 100))), "unit_mismatch"),
                   (self.point((1, 0), unit=Unit(self.unit.id, self.unit.dimension, 2)), "unit_conflict"))
        for point, code in invalid:
            self.assert_code(code, self.route, (MoveTo(point),), rule=self.duration_rule(1))

    def test_total_finish_is_checked_even_when_each_duration_is_valid(self):
        route = self.route((WaitFor(self.clock.duration(2)), WaitFor(self.clock.duration(1))),
                           start=INT64_MAX - 3)
        self.assertEqual(route.finish.ticks, INT64_MAX)
        self.assert_code("integer_range", self.route,
                         (WaitFor(self.clock.duration(2)), WaitFor(self.clock.duration(2))), start=INT64_MAX - 3)

    def test_private_large_differences_and_interior_portability_follow_segments(self):
        route = plan_route(self.point((INT64_MIN, 0)),
                           (MoveTo(self.point((INT64_MAX, 0))),), self.clock.instant(0), self.duration_rule(2))
        self.assertEqual(route.sample(self.clock.instant(1)).position.coordinates, (Fraction(-1, 2), 0))
        unrepresentable = plan_route(self.point((Fraction(1, INT64_MAX), 0)),
                                     (MoveTo(self.point((0, 0))),), self.clock.instant(0), self.duration_rule(2))
        self.assert_code("unrepresentable_position", unrepresentable.sample, self.clock.instant(1))
        self.assertEqual(unrepresentable.sample(unrepresentable.finish).status, "arrived")

    def test_runtime_construction_never_calls_global_export(self):
        with patch.object(RoutePlan, "to_wire", side_effect=AssertionError("Unexpected global export")):
            route = self.route((MoveTo(self.point((1, 0))), WaitFor(self.clock.duration(1))),
                               rule=self.duration_rule(2))
            self.assertEqual(route.sample(self.clock.instant(11)).position.coordinates, (Fraction(1, 2), 0))

    def test_global_export_budget_can_fail_while_runtime_route_remains_usable(self):
        steps = tuple(MoveTo(self.point((i, 0))) for i in range(1, 17))
        with patch.object(codec, "MAX_BYTES", 2_000):
            route = self.route(steps, rule=self.duration_rule(2))
            self.assert_code("json_size", route.to_wire)
            self.assertEqual(route.sample(self.clock.instant(41)).position.coordinates, (Fraction(31, 2), 0))
        self.assertEqual(RoutePlan.from_wire(route.to_wire()), route)

    def test_export_contains_only_definition_and_is_a_fresh_copy(self):
        route = self.route((MoveTo(self.point((2, 0))), WaitFor(self.clock.duration(3)),
                            MoveTo(self.point((2, 4)), SpeedRule(self.clock, 2))), rule=self.duration_rule(4))
        wire = route.to_wire()
        self.assertEqual(set(wire), {"schema", "version", "origin", "start", "rule", "steps"})
        self.assertIsNone(wire["steps"][0]["rule"])
        self.assertEqual(set(wire["steps"][1]), {"kind", "duration"})
        restored = RoutePlan.from_wire(codec.loads(codec.dumps(wire)))
        self.assertEqual(restored, route)
        self.assertIsNot(restored.segments, route.segments)
        self.assertEqual(restored.sample(self.clock.instant(18)), route.sample(self.clock.instant(18)))
        wire["steps"][0]["destination"]["coordinates"][0]["numerator"] = "99"
        wire["rule"]["duration"]["ticks"] = "99"
        self.assertEqual(route.steps[0].destination.coordinates, (2, 0))
        self.assertEqual(route.rule.duration.ticks, 4)

    def test_import_uses_host_budget_not_a_stored_resource_policy(self):
        route = self.route((WaitFor(self.clock.duration(1)),) * 3, max_steps=3)
        wire = route.to_wire()
        self.assert_code("route_budget_exceeded", RoutePlan.from_wire, wire, max_steps=2)
        self.assertEqual(RoutePlan.from_wire(wire, max_steps=3), route)
        wire["max_steps"] = 999
        self.assert_code("invalid_record", RoutePlan.from_wire, wire)

    def test_wire_rejects_unknown_fields_kinds_versions_and_malformed_rules(self):
        route = self.route((MoveTo(self.point((1, 0))),), rule=self.duration_rule(2))
        wire = route.to_wire()
        for extra in ("segments", "finish", "duration", "_ends", "samples"):
            changed = deepcopy(wire)
            changed[extra] = []
            self.assert_code("invalid_record", RoutePlan.from_wire, changed)
        for version in (True, "1", 0, 2):
            changed = deepcopy(wire)
            changed["version"] = version
            self.assert_code("unsupported_version", RoutePlan.from_wire, changed)
        for kind in ("teleport", True, [], None):
            changed = deepcopy(wire)
            changed["steps"][0]["kind"] = kind
            self.assert_code("invalid_step", RoutePlan.from_wire, changed)
        changed = deepcopy(wire)
        changed["steps"][0]["rule"] = {"schema": "unavailable.rule"}
        self.assert_code("unsupported_schema", RoutePlan.from_wire, changed)
        changed = deepcopy(wire)
        changed["steps"][0]["duration"] = self.clock.duration(2).to_wire()
        self.assert_code("invalid_record", RoutePlan.from_wire, changed)

    def test_plain_bounded_sequences_and_canonical_value_types_are_required(self):
        class OtherSteps(list):
            pass
        for steps in (iter(()), {}, "", None, OtherSteps()):
            self.assert_code("invalid_steps", self.route, steps)
        self.assert_code("invalid_step", self.route, ({"kind": "wait"},))
        self.assert_code("invalid_rule", self.route, (), rule={})
        class OtherPoint(Point):
            pass
        class OtherDuration(Duration):
            pass
        class OtherInstant(Instant):
            pass
        self.assert_code("invalid_point", MoveTo, OtherPoint(self.frame, (0, 0), self.unit))
        self.assert_code("invalid_duration", WaitFor, OtherDuration(self.clock.id, 0))
        route = self.route(())
        self.assert_code("invalid_time", route.sample, OtherInstant(self.clock.id, 0))

    def test_step_plan_and_sample_subclasses_cannot_silently_change_wire_identity(self):
        class OtherMove(MoveTo):
            pass
        class OtherWait(WaitFor):
            pass
        class OtherPlan(RoutePlan):
            pass
        class OtherSample(RouteSample):
            pass
        self.assert_code("invalid_step", OtherMove, self.origin)
        self.assert_code("invalid_step", OtherWait, self.clock.duration(1))
        self.assert_code("invalid_plan", OtherPlan, self.origin, (), self.clock.instant(0))
        self.assert_code("invalid_plan", OtherPlan.from_wire, self.route(()).to_wire())
        self.assert_code("invalid_sample", OtherSample, self.clock.instant(0), self.origin, 0, "pending", None, None)

    def test_sample_rejects_incoherent_status_progress_and_active_step(self):
        for progress, status, index, local in ((1, "pending", None, None), (0, "arrived", None, None),
                                               (0, "pending", 0, None), (1, "arrived", None, 1),
                                               (1, "moving", 0, 0), (0, "waiting", 0, 1),
                                               (0, "unknown", None, None), (-1, "pending", None, None)):
            self.assert_code("invalid_sample", RouteSample, self.clock.instant(0), self.origin,
                             progress, status, index, local)

    def test_import_requires_no_execution_physics_graphics_or_storage_service(self):
        code = (
            "import sys\nimport noyau.routes\n"
            "for name in ('noyau.commands', 'noyau.delivery', 'noyau.information', 'noyau.relations', "
            "'noyau.occupancy', 'noyau.motion', 'noyau.mechanics', 'noyau.graphics', 'tkinter', 'sqlite3'):\n"
            "    assert name not in sys.modules, name\n"
        )
        result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
