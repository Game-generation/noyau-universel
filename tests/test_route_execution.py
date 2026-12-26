"""Current route execution, local preparation and interruption semantics."""

from dataclasses import FrozenInstanceError
from fractions import Fraction
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.contracts import ContractError, INT64_MAX, StableId
from noyau.locomotion import DurationRule, MovePlan, SpeedRule
from noyau.route_execution import ExecutionPlan, ExecutionState, RouteExecution
from noyau.routes import MAX_ROUTE_STEPS, MoveTo, RoutePlan, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("execution-test", value)


class RouteExecutionTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"), Fraction(1))
        self.unit = Unit(ident("metre"), ident("length"))
        self.frame = ident("world")
        self.execution = RouteExecution(self.clock, self.point(0))

    def point(self, x, y=0):
        return Point(self.frame, (x, y), self.unit)

    def rule(self, ticks):
        return DurationRule(self.clock.duration(ticks))

    def begin_move(self, destination=10, ticks=10):
        return self.execution.start([MoveTo(self.point(destination))], self.rule(ticks))

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def assert_released(self, state, mode):
        self.assertEqual(state.mode, mode)
        self.assertIsNone(state.route)
        self.assertIsNone(state.elapsed)
        if mode in {"idle", "stopped"}:
            self.assertIsNone(state.progress)
            self.assertIsNone(state.phase)
            self.assertIsNone(state.arrived_at)

    def test_idle_defaults_read_only_properties_and_controlled_snapshots(self):
        state = self.execution.state
        self.assertEqual((state.now, state.position, state.revision),
                         (self.clock.instant(0), self.point(0), 0))
        self.assert_released(state, "idle")
        self.assertIs(self.execution.clock, self.clock)
        self.assertEqual(self.execution.max_steps, 256)
        for name, value in (("state", state), ("clock", self.clock), ("max_steps", 3)):
            with self.assertRaises(AttributeError):
                setattr(self.execution, name, value)
        with self.assertRaises(FrozenInstanceError):
            state.revision = 8
        self.assert_code("invalid_state", ExecutionState)
        self.assert_code("invalid_plan", ExecutionPlan)

    def test_constructor_checks_canonical_values_and_host_budget(self):
        self.assert_code("invalid_clock", RouteExecution, None, self.point(0))
        self.assert_code("invalid_point", RouteExecution, self.clock, (0, 0))
        self.assert_code("invalid_integer", RouteExecution, self.clock, self.point(0), max_steps=True)
        self.assert_code("integer_range", RouteExecution, self.clock, self.point(0), max_steps=MAX_ROUTE_STEPS + 1)
        other = Clock(ident("other"), ident("epoch"))
        self.assert_code("clock_mismatch", RouteExecution, self.clock, self.point(0), now=other.instant(0))
        execution = RouteExecution(self.clock, self.point(0), now=self.clock.instant(25), max_steps=0)
        self.assertEqual(execution.state.now.ticks, 25)
        self.assertEqual(execution.start([]).mode, "arrived")

    def test_move_wait_and_corner_follow_only_prescribed_steps(self):
        self.execution.start([MoveTo(self.point(2)), WaitFor(self.clock.duration(5)),
                              MoveTo(self.point(2, 2))], self.rule(2))
        route = self.execution.state.route
        for at, coordinates, phase, progress in (
                (1, (1, 0), "moving", Fraction(1, 9)),
                (2, (2, 0), "waiting", Fraction(2, 9)),
                (6, (2, 0), "waiting", Fraction(2, 3)),
                (7, (2, 0), "moving", Fraction(7, 9)),
                (8, (2, 1), "moving", Fraction(8, 9))):
            state = self.execution.advance(self.clock.instant(at))
            self.assertEqual(state.position.coordinates, coordinates)
            self.assertEqual((state.phase, state.progress, state.elapsed.ticks), (phase, progress, at))
            self.assertIs(state.route, route)
        state = self.execution.advance(self.clock.instant(12))
        self.assert_released(state, "arrived")
        self.assertEqual((state.position, state.progress, state.phase), (self.point(2, 2), 1, "arrived"))
        self.assertEqual((state.now.ticks, state.arrived_at.ticks), (12, 9))

    def test_pause_inside_move_preserves_progress_and_real_arrival_date(self):
        self.begin_move()
        state = self.execution.pause(at=self.clock.instant(4))
        route = state.route
        self.assertEqual((state.mode, state.position, state.elapsed.ticks), ("paused", self.point(4), 4))
        state = self.execution.advance(self.clock.instant(20))
        self.assertEqual((state.position, state.elapsed.ticks, state.progress), (self.point(4), 4, Fraction(2, 5)))
        self.assertIs(state.route, route)
        self.execution.resume()
        self.assertIs(self.execution.state.route, route)
        state = self.execution.advance(self.clock.instant(30))
        self.assertEqual((state.mode, state.position, state.now.ticks, state.arrived_at.ticks),
                         ("arrived", self.point(10), 30, 26))

    def test_pause_inside_wait_suspends_wait_and_following_move(self):
        self.execution.start([MoveTo(self.point(2)), WaitFor(self.clock.duration(5)),
                              MoveTo(self.point(4))], self.rule(2))
        state = self.execution.pause(at=self.clock.instant(4))
        self.assertEqual((state.phase, state.elapsed.ticks), ("waiting", 4))
        state = self.execution.resume(at=self.clock.instant(20))
        self.assertEqual((state.mode, state.phase, state.elapsed.ticks), ("running", "waiting", 4))
        self.assertEqual(self.execution.advance(self.clock.instant(22)).phase, "waiting")
        state = self.execution.advance(self.clock.instant(23))
        self.assertEqual((state.phase, state.position), ("moving", self.point(2)))
        state = self.execution.advance(self.clock.instant(28))
        self.assertEqual((state.arrived_at.ticks, state.now.ticks), (25, 28))

    def test_repeated_pauses_do_not_accumulate_progress_or_rebuild_route(self):
        self.begin_move()
        self.execution.pause(at=self.clock.instant(3))
        route = self.execution.state.route
        self.execution.pause(at=self.clock.instant(8))
        self.execution.resume(at=self.clock.instant(12))
        self.execution.pause(at=self.clock.instant(14))
        self.assertEqual(self.execution.state.elapsed.ticks, 5)
        self.execution.resume(at=self.clock.instant(20))
        self.assertIs(self.execution.state.route, route)
        state = self.execution.advance(self.clock.instant(100))
        self.assertEqual(state.arrived_at.ticks, 25)

    def test_stop_releases_route_and_refuses_resume_without_new_start(self):
        self.begin_move()
        state = self.execution.stop(at=self.clock.instant(3))
        self.assert_released(state, "stopped")
        self.assertEqual(state.position, self.point(3))
        self.assert_code("invalid_transition", self.execution.resume, at=self.clock.instant(20))
        self.assertIs(self.execution.state, state)
        restarted = self.execution.start([MoveTo(self.point(5))], self.rule(2))
        self.assertEqual((restarted.route.origin, restarted.route.start.ticks), (self.point(3), 3))

    def test_arrival_before_pause_or_stop_keeps_actual_arrival(self):
        for operation in ("pause", "stop"):
            with self.subTest(operation=operation):
                execution = RouteExecution(self.clock, self.point(0))
                execution.start([MoveTo(self.point(10))], self.rule(10))
                state = getattr(execution, operation)(at=self.clock.instant(15))
                self.assert_released(state, "arrived")
                self.assertEqual(state.arrived_at.ticks, 10)
                self.assertEqual(state.revision, 2)
                self.assertIs(getattr(execution, operation)(), state)

    def test_idle_pause_and_stop_only_advance_time_and_resume_is_invalid(self):
        state = self.execution.state
        self.assertIs(self.execution.pause(), state)
        self.assertIs(self.execution.stop(), state)
        self.assert_code("invalid_transition", self.execution.resume)
        state = self.execution.stop(at=self.clock.instant(10))
        self.assert_released(state, "idle")
        self.assertEqual((state.now.ticks, state.revision), (10, 1))

    def test_resume_of_running_or_arrived_is_an_ordinary_advance(self):
        self.begin_move()
        state = self.execution.resume(at=self.clock.instant(4))
        self.assertEqual((state.mode, state.position), ("running", self.point(4)))
        state = self.execution.resume(at=self.clock.instant(15))
        self.assertEqual((state.mode, state.arrived_at.ticks), ("arrived", 10))
        self.assertIs(self.execution.resume(), state)
        later = self.execution.resume(at=self.clock.instant(20))
        self.assertEqual((later.mode, later.arrived_at.ticks, later.now.ticks), ("arrived", 10, 20))

    def test_start_requires_no_active_route_and_rejection_does_not_publish_time(self):
        self.begin_move()
        before = self.execution.state
        self.assert_code("already_active", self.execution.start, [], at=self.clock.instant(4))
        self.assertIs(self.execution.state, before)
        self.execution.pause()
        before = self.execution.state
        self.assert_code("already_active", self.execution.start, [], at=self.clock.instant(100))
        self.assertIs(self.execution.state, before)

    def test_start_after_projected_arrival_publishes_one_complete_new_state(self):
        self.begin_move()
        state = self.execution.start([MoveTo(self.point(20))], self.rule(5), at=self.clock.instant(15))
        self.assertEqual((state.revision, state.now.ticks, state.route.origin, state.route.start.ticks),
                         (2, 15, self.point(10), 15))
        self.assertIsNone(state.arrived_at)
        self.assertEqual(self.execution.advance(self.clock.instant(30)).arrived_at.ticks, 20)

    def test_replace_begins_at_projected_position_with_one_revision(self):
        self.begin_move()
        state = self.execution.replace([MoveTo(self.point(4, 6))], self.rule(3), at=self.clock.instant(4))
        self.assertEqual((state.route.origin, state.route.start.ticks, state.elapsed.ticks, state.revision),
                         (self.point(4), 4, 0, 2))
        state = self.execution.advance(self.clock.instant(5))
        self.assertEqual(state.position, self.point(4, 2))

    def test_replace_preserves_pause_but_zero_duration_arrives_immediately(self):
        self.begin_move()
        self.execution.pause(at=self.clock.instant(4))
        state = self.execution.replace([MoveTo(self.point(6))], self.rule(2), at=self.clock.instant(20))
        self.assertEqual((state.mode, state.route.origin, state.route.start.ticks), ("paused", self.point(4), 20))
        self.assertEqual(self.execution.advance(self.clock.instant(25)).elapsed.ticks, 0)
        state = self.execution.replace([])
        self.assert_released(state, "arrived")
        self.assertEqual((state.position, state.arrived_at.ticks), (self.point(4), 25))

    def test_zero_steps_collapse_at_start_and_do_not_create_active_empty_state(self):
        state = self.execution.start([WaitFor(self.clock.duration(0)),
                                      MoveTo(self.point(0), self.rule(0))], at=self.clock.instant(7))
        self.assert_released(state, "arrived")
        self.assertEqual((state.now.ticks, state.arrived_at.ticks, state.revision), (7, 7, 1))

    def test_failed_replace_discards_both_projected_time_and_new_route(self):
        self.execution = RouteExecution(self.clock, self.point(0), max_steps=2)
        self.begin_move()
        before = self.execution.state
        for steps, rule, code in (
                ([MoveTo(self.point(12)), object()], self.rule(1), "invalid_step"),
                ([WaitFor(self.clock.duration(1))] * 3, None, "route_budget_exceeded"),
                ([MoveTo(self.point(20))], None, "missing_rule"),
                ([MoveTo(self.point(20))], self.rule(0), "zero_duration_motion")):
            with self.subTest(code=code):
                self.assert_code(code, self.execution.replace, steps, rule, at=self.clock.instant(5))
                self.assertIs(self.execution.state, before)

    def test_prepare_is_pure_and_commit_installs_the_complete_candidate(self):
        self.begin_move()
        before = self.execution.state
        plan = self.execution.prepare_pause(at=self.clock.instant(4), expected_revision=1)
        self.assertIs(plan.before, before)
        self.assertIs(self.execution.state, before)
        self.assertEqual(plan.operation, "pause")
        self.assertEqual((plan.after.mode, plan.after.position, plan.after.now.ticks, plan.after.revision),
                         ("paused", self.point(4), 4, 2))
        with self.assertRaises(FrozenInstanceError):
            plan.operation = "stop"
        self.assertIs(self.execution.commit(plan), plan.after)
        self.assertIs(self.execution.state, plan.after)

    def test_immediate_same_plan_repetition_has_no_second_effect_then_becomes_stale(self):
        plan = self.execution.prepare_start([MoveTo(self.point(10))], self.rule(10))
        result = self.execution.commit(plan)
        self.assertIs(self.execution.commit(plan), result)
        self.assertEqual(result.revision, 1)
        self.execution.pause()
        before = self.execution.state
        self.assert_code("stale_plan", self.execution.commit, plan)
        self.assertIs(self.execution.state, before)

    def test_same_source_competing_plans_are_not_deduplicated_by_equal_values(self):
        first = self.execution.prepare_start([MoveTo(self.point(10))], self.rule(10))
        second = self.execution.prepare_start([MoveTo(self.point(10))], self.rule(10))
        self.assertEqual(first.after, second.after)
        self.assertIsNot(first.after, second.after)
        self.execution.commit(first)
        self.assert_code("stale_plan", self.execution.commit, second)

    def test_noop_plan_keeps_identity_and_is_stale_after_a_real_change(self):
        before = self.execution.state
        plan = self.execution.prepare_advance(self.clock.instant(0))
        self.assertIs(plan.before, plan.after)
        self.assertIs(self.execution.commit(plan), before)
        self.assertIs(self.execution.commit(plan), before)
        self.execution.advance(self.clock.instant(1))
        self.assert_code("stale_plan", self.execution.commit, plan)

    def test_plan_from_other_controller_is_foreign_even_when_states_match(self):
        other = RouteExecution(self.clock, self.point(0))
        plan = other.prepare_advance(self.clock.instant(1))
        self.assert_code("foreign_plan", self.execution.commit, plan)
        self.assert_code("invalid_plan", self.execution.commit, None)
        self.assertEqual(self.execution.state.revision, 0)

    def test_expected_revision_checked_before_any_projection_or_route_work(self):
        self.begin_move()
        before = self.execution.state
        with patch.object(RoutePlan, "sample", side_effect=AssertionError("unexpected projection")), \
                patch("noyau.route_execution.plan_route", side_effect=AssertionError("unexpected planning")):
            self.assert_code("revision_conflict", self.execution.prepare_replace, object(), at=object(),
                             expected_revision=0)
            self.assert_code("revision_conflict", self.execution.prepare_advance, object(), expected_revision=0)
            self.assert_code("invalid_integer", self.execution.pause, expected_revision=True)
        self.assertIs(self.execution.state, before)

    def test_time_is_monotone_and_requires_exact_same_clock_identity(self):
        self.execution.advance(self.clock.instant(5))
        before = self.execution.state
        other = Clock(ident("other"), ident("epoch"))
        self.assert_code("time_reversal", self.execution.advance, self.clock.instant(4))
        self.assert_code("clock_mismatch", self.execution.advance, other.instant(5))
        self.assert_code("invalid_time", self.execution.advance, None)
        self.assert_code("invalid_time", self.execution.advance, 5)
        self.assertIs(self.execution.state, before)

    def test_full_effective_speed_clock_must_match_controller_even_across_replacements(self):
        self.begin_move()
        before = self.execution.state
        for clock in (Clock(self.clock.id, self.clock.epoch, Fraction(1, 2)),
                      Clock(self.clock.id, ident("other-epoch"), self.clock.quantum_seconds)):
            self.assert_code("clock_conflict", self.execution.replace,
                             [MoveTo(self.point(20), SpeedRule(clock, 1))], at=self.clock.instant(5))
            self.assertIs(self.execution.state, before)
        same = Clock(self.clock.id, self.clock.epoch, self.clock.quantum_seconds)
        self.assertEqual(self.execution.replace([MoveTo(self.point(20))], SpeedRule(same, 1)).mode, "running")

    def test_unused_default_speed_clock_does_not_constrain_explicit_steps_or_waits(self):
        other = Clock(ident("unused"), ident("other-epoch"), Fraction(1, 2))
        unused = SpeedRule(other, 99)
        state = self.execution.start([MoveTo(self.point(2), self.rule(2)), WaitFor(self.clock.duration(1))],
                                     unused)
        self.assertEqual(state.route.duration.ticks, 3)
        logical = Clock(ident("logical"), ident("logical-epoch"))
        execution = RouteExecution(logical, self.point(0))
        state = execution.start([WaitFor(logical.duration(3))])
        self.assertEqual(state.phase, "waiting")

    def test_sparse_advance_uses_one_segment_and_passive_reads_do_no_work(self):
        self.execution.start([MoveTo(self.point(index)) for index in range(1, 101)], self.rule(2))
        calls = []
        original = MovePlan.sample

        def sample(segment, at):
            calls.append(segment)
            return original(segment, at)

        with patch.object(MovePlan, "sample", sample), \
                patch.object(codec, "dumps", side_effect=AssertionError("unexpected export")):
            state = self.execution.advance(self.clock.instant(137))
            self.assertEqual(state.position.coordinates, (Fraction(137, 2), 0))
            for _ in range(100):
                self.assertIs(self.execution.state, state)
        self.assertEqual(len(calls), 1)

    def test_dense_and_sparse_advance_have_same_current_physical_facts(self):
        sparse = RouteExecution(self.clock, self.point(0))
        steps = [MoveTo(self.point(4)), WaitFor(self.clock.duration(3)), MoveTo(self.point(4, 4))]
        self.execution.start(steps, self.rule(4))
        sparse.start(steps, self.rule(4))
        for tick in range(1, 31):
            self.execution.advance(self.clock.instant(tick))
        sparse.advance(self.clock.instant(30))
        for field in ("now", "position", "mode", "route", "elapsed", "progress", "phase", "arrived_at"):
            self.assertEqual(getattr(self.execution.state, field), getattr(sparse.state, field))
        self.assertEqual(self.execution.state.arrived_at.ticks, 11)

    def test_unrepresentable_interior_refuses_commands_atomically_but_exact_endpoint_works(self):
        self.execution.start([MoveTo(self.point(Fraction(1, INT64_MAX)))], self.rule(2))
        before = self.execution.state
        for operation in (self.execution.advance, self.execution.pause, self.execution.stop):
            if operation == self.execution.advance:
                self.assert_code("unrepresentable_position", operation, self.clock.instant(1))
            else:
                self.assert_code("unrepresentable_position", operation, at=self.clock.instant(1))
            self.assertIs(self.execution.state, before)
        self.assertEqual(self.execution.advance(self.clock.instant(2)).position,
                         self.point(Fraction(1, INT64_MAX)))

    def test_paused_time_can_reach_limit_but_unrepresentable_resume_is_atomic(self):
        self.begin_move()
        self.execution.pause(at=self.clock.instant(1))
        before = self.execution.state
        self.assert_code("integer_range", self.execution.resume, at=self.clock.instant(INT64_MAX))
        self.assertIs(self.execution.state, before)
        before = self.execution.advance(self.clock.instant(INT64_MAX))
        self.assertEqual(before.mode, "paused")
        self.assert_code("integer_range", self.execution.resume)
        self.assertIs(self.execution.state, before)
        state = self.execution.stop()
        self.assert_released(state, "stopped")
        self.assertEqual((state.now.ticks, state.position), (INT64_MAX, self.point(1)))

    def test_new_route_date_overflow_does_not_publish_advance(self):
        before = self.execution.state
        self.assert_code("integer_range", self.execution.start, [WaitFor(self.clock.duration(2))],
                         at=self.clock.instant(INT64_MAX - 1))
        self.assertIs(self.execution.state, before)

    def test_minimal_execution_does_not_import_optional_adapters(self):
        source = """
import sys
from noyau.route_execution import RouteExecution
assert 'noyau.route_execution_state' not in sys.modules
assert 'noyau.graphics' not in sys.modules
assert 'noyau.stocks' not in sys.modules
"""
        result = subprocess.run([sys.executable, "-c", source], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
