"""Optional current-state exchange, strict consistency and resumable time."""

from copy import deepcopy
from fractions import Fraction
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.contracts import ContractError, INT64_MAX, StableId
from noyau.locomotion import DurationRule, SpeedRule
from noyau.route_execution import RouteExecution
from noyau.route_execution_state import export_execution, restore_execution
from noyau.routes import MoveTo, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("execution-state-test", value)


class RouteExecutionStateTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"), Fraction(1))
        self.unit = Unit(ident("metre"), ident("length"))
        self.frame = ident("world")
        self.execution = RouteExecution(self.clock, self.point(0))

    def point(self, x, y=0):
        return Point(self.frame, (x, y), self.unit)

    def rule(self, ticks):
        return DurationRule(self.clock.duration(ticks))

    def moving(self):
        self.execution.start([MoveTo(self.point(10))], self.rule(10))
        self.execution.advance(self.clock.instant(3))
        return self.execution

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def roundtrip(self, execution=None, **options):
        execution = self.execution if execution is None else execution
        return restore_execution(codec.loads(codec.dumps(export_execution(execution))), **options)

    def test_idle_wire_has_only_minimal_current_fields_and_is_fresh(self):
        before = self.execution.state
        first = export_execution(self.execution)
        second = export_execution(self.execution)
        self.assertEqual(set(first), {"schema", "version", "clock", "now", "revision", "mode",
                                      "position", "route", "elapsed", "arrived_at"})
        self.assertEqual((first["schema"], first["version"], first["revision"]),
                         ("noyau.route_execution", 1, "0"))
        self.assertIsNone(first["route"])
        self.assertIsNone(first["elapsed"])
        self.assertIsNone(first["arrived_at"])
        self.assertIs(self.execution.state, before)
        first["position"]["coordinates"][0]["numerator"] = "99"
        first["clock"]["epoch"]["value"] = "changed"
        self.assertEqual(export_execution(self.execution), second)
        self.assertEqual(self.roundtrip().state, before)

    def test_running_roundtrip_and_future_commands_are_equivalent(self):
        self.moving()
        restored = self.roundtrip()
        self.assertEqual(restored.state, self.execution.state)
        self.assertIsNot(restored.state, self.execution.state)
        self.assertIsNot(restored.state.route, self.execution.state.route)
        for operation, tick in (("pause", 5), ("advance", 12), ("resume", 20), ("advance", 30)):
            for execution in (self.execution, restored):
                if operation == "advance":
                    execution.advance(self.clock.instant(tick))
                else:
                    getattr(execution, operation)(at=self.clock.instant(tick))
            self.assertEqual(export_execution(restored), export_execution(self.execution))
        self.assertEqual(restored.state.arrived_at.ticks, 25)

    def test_paused_wait_roundtrip_keeps_remaining_work_and_derived_progress(self):
        self.execution.start([MoveTo(self.point(2)), WaitFor(self.clock.duration(5)),
                              MoveTo(self.point(4))], self.rule(2))
        self.execution.pause(at=self.clock.instant(4))
        self.execution.advance(self.clock.instant(20))
        restored = self.roundtrip()
        self.assertEqual((restored.state.phase, restored.state.progress, restored.state.elapsed.ticks),
                         ("waiting", Fraction(4, 9), 4))
        for execution in (self.execution, restored):
            execution.resume()
            execution.advance(self.clock.instant(23))
        self.assertEqual(restored.state, self.execution.state)
        self.assertEqual((restored.state.position, restored.state.phase), (self.point(2), "moving"))
        self.assertEqual(restored.advance(self.clock.instant(100)).arrived_at.ticks, 25)

    def test_stopped_and_arrived_export_release_route_and_roundtrip_current_position(self):
        self.moving()
        self.execution.stop()
        stopped = export_execution(self.execution)
        self.assertEqual((stopped["mode"], stopped["route"], stopped["elapsed"], stopped["arrived_at"]),
                         ("stopped", None, None, None))
        self.assertEqual(self.roundtrip().state.position, self.point(3))
        self.execution.start([MoveTo(self.point(10))], self.rule(7))
        self.execution.advance(self.clock.instant(20))
        arrived = export_execution(self.execution)
        self.assertEqual((arrived["mode"], arrived["route"], arrived["elapsed"]), ("arrived", None, None))
        self.assertEqual(arrived["arrived_at"], self.clock.instant(10).to_wire())
        restored = self.roundtrip()
        self.assertEqual((restored.state.progress, restored.state.phase), (1, "arrived"))
        self.assertEqual(restored.advance(self.clock.instant(50)).arrived_at.ticks, 10)

    def test_restored_instance_has_no_old_prepared_token(self):
        self.moving()
        plan = self.execution.prepare_pause()
        restored = self.roundtrip()
        before = restored.state
        self.assert_code("foreign_plan", restored.commit, plan)
        self.assertIs(restored.state, before)
        self.assertEqual(restored.pause().mode, "paused")
        self.assertEqual(self.execution.state.mode, "running")

    def test_host_selects_step_budget_and_file_cannot_set_it(self):
        self.execution = RouteExecution(self.clock, self.point(0), max_steps=3)
        self.execution.start([WaitFor(self.clock.duration(1))] * 3)
        wire = export_execution(self.execution)
        self.assert_code("route_budget_exceeded", restore_execution, wire, max_steps=2)
        restored = restore_execution(wire, max_steps=3)
        self.assertEqual(restored.max_steps, 3)
        self.assertEqual(restored.state, self.execution.state)
        for name in ("max_steps", "budget", "history", "progress", "phase", "token"):
            altered = deepcopy(wire)
            altered[name] = 3
            self.assert_code("invalid_record", restore_execution, altered)
        self.assert_code("invalid_integer", restore_execution, wire, max_steps=True)

    def test_export_budget_failure_leaves_execution_and_prepared_plans_usable(self):
        self.moving()
        before = self.execution.state
        plan = self.execution.prepare_pause()
        with patch.object(codec, "MAX_BYTES", 100):
            self.assert_code("json_size", export_execution, self.execution)
            self.assertIs(self.execution.state, before)
            self.assertIs(self.execution.commit(plan), plan.after)
        self.assertEqual(self.execution.state.mode, "paused")
        self.assertEqual(self.roundtrip().state, self.execution.state)

    def test_wire_requires_exact_fields_schema_and_integer_version(self):
        wire = export_execution(self.execution)
        for version in (True, "1", 0, 2):
            changed = deepcopy(wire)
            changed["version"] = version
            self.assert_code("unsupported_version", restore_execution, changed)
        for schema in ("noyau.route_plan", True, None, []):
            changed = deepcopy(wire)
            changed["schema"] = schema
            self.assert_code("unsupported_schema", restore_execution, changed)
        for field in wire:
            changed = deepcopy(wire)
            del changed[field]
            self.assert_code("invalid_record", restore_execution, changed)
        self.assert_code("invalid_record", restore_execution, [])
        self.assert_code("invalid_execution", export_execution, None)

    def test_revision_requires_a_bounded_canonical_decimal_string(self):
        wire = export_execution(self.execution)
        for value, code in ((True, "invalid_integer"), (1, "invalid_integer"), ("01", "invalid_integer"),
                            ("+1", "invalid_integer"), ("-0", "invalid_integer"),
                            ("-1", "integer_range"), (str(INT64_MAX + 1), "integer_range")):
            changed = deepcopy(wire)
            changed["revision"] = value
            self.assert_code(code, restore_execution, changed)

    def test_mode_is_exact_and_all_inactive_cross_fields_are_checked(self):
        idle = export_execution(self.execution)
        for mode in ("pending", "", True, [], None):
            changed = deepcopy(idle)
            changed["mode"] = mode
            self.assert_code("invalid_state", restore_execution, changed)
        self.moving()
        active = export_execution(self.execution)
        for mode in ("idle", "stopped", "arrived"):
            changed = deepcopy(active)
            changed["mode"] = mode
            self.assert_code("invalid_state", restore_execution, changed)
        for mode in ("idle", "stopped"):
            changed = deepcopy(idle)
            changed["mode"] = mode
            changed["elapsed"] = self.clock.duration(0).to_wire()
            self.assert_code("invalid_state", restore_execution, changed)
            changed["elapsed"] = None
            changed["arrived_at"] = self.clock.instant(0).to_wire()
            self.assert_code("invalid_state", restore_execution, changed)

    def test_active_position_must_match_exact_route_sample_including_context(self):
        self.moving()
        wire = export_execution(self.execution)
        for point in (self.point(4), Point(ident("other-frame"), (3, 0), self.unit),
                      Point(self.frame, (3, 0), Unit(self.unit.id, self.unit.dimension, 2))):
            changed = deepcopy(wire)
            changed["position"] = point.to_wire()
            self.assert_code("invalid_state", restore_execution, changed)

    def test_active_elapsed_is_unfinished_and_cannot_precede_its_virtual_time(self):
        self.moving()
        wire = export_execution(self.execution)
        for ticks in (10, 11):
            changed = deepcopy(wire)
            changed["elapsed"] = self.clock.duration(ticks).to_wire()
            self.assert_code("invalid_state", restore_execution, changed)
        changed = deepcopy(wire)
        changed["now"] = self.clock.instant(2).to_wire()
        self.assert_code("invalid_state", restore_execution, changed)
        changed = deepcopy(wire)
        changed["route"]["start"] = self.clock.instant(4).to_wire()
        self.assert_code("invalid_state", restore_execution, changed)

    def test_active_state_requires_route_elapsed_and_no_arrival(self):
        self.moving()
        wire = export_execution(self.execution)
        for field in ("route", "elapsed"):
            changed = deepcopy(wire)
            changed[field] = None
            self.assert_code("invalid_state", restore_execution, changed)
        wire["arrived_at"] = self.clock.instant(1).to_wire()
        self.assert_code("invalid_state", restore_execution, wire)

    def test_active_zero_duration_route_is_not_a_valid_checkpoint(self):
        self.execution.start([])
        wire = export_execution(self.execution)
        wire.update(mode="running", route={"schema": "noyau.route_plan", "version": 1,
                    "origin": self.point(0).to_wire(), "start": self.clock.instant(0).to_wire(),
                    "rule": None, "steps": []}, elapsed=self.clock.duration(0).to_wire(), arrived_at=None)
        self.assert_code("invalid_state", restore_execution, wire)

    def test_now_elapsed_and_arrival_require_controller_clock_identity(self):
        other = Clock(ident("other"), ident("epoch"), Fraction(1))
        self.moving()
        wire = export_execution(self.execution)
        changed = deepcopy(wire)
        changed["now"] = other.instant(3).to_wire()
        self.assert_code("clock_mismatch", restore_execution, changed)
        changed = deepcopy(wire)
        changed["elapsed"] = other.duration(3).to_wire()
        self.assert_code("clock_mismatch", restore_execution, changed)
        self.execution.advance(self.clock.instant(20))
        wire = export_execution(self.execution)
        wire["arrived_at"] = other.instant(10).to_wire()
        self.assert_code("clock_mismatch", restore_execution, wire)

    def test_effective_speed_clock_cannot_redefine_checkpoint_clock(self):
        self.execution.start([MoveTo(self.point(10))], SpeedRule(self.clock, 1))
        wire = export_execution(self.execution)
        for other in (Clock(self.clock.id, ident("other-epoch"), Fraction(1)),
                      Clock(self.clock.id, self.clock.epoch, Fraction(1, 2))):
            changed = deepcopy(wire)
            changed["route"]["rule"]["clock"] = other.to_wire()
            self.assert_code("clock_conflict", restore_execution, changed)
        unused = SpeedRule(Clock(ident("unused"), ident("unused-epoch"), Fraction(1)), 1)
        self.execution.replace([MoveTo(self.point(10), self.rule(10))], unused)
        self.assertEqual(self.roundtrip().state, self.execution.state)

    def test_arrived_requires_a_nonfuture_arrival_and_retains_it_on_restore(self):
        self.execution.start([])
        wire = export_execution(self.execution)
        changed = deepcopy(wire)
        changed["arrived_at"] = None
        self.assert_code("invalid_state", restore_execution, changed)
        changed = deepcopy(wire)
        changed["arrived_at"] = self.clock.instant(1).to_wire()
        self.assert_code("invalid_state", restore_execution, changed)
        self.assertEqual(self.roundtrip().state.arrived_at, self.clock.instant(0))

    def test_running_checkpoint_must_still_fit_time_but_paused_one_can_be_blocked(self):
        self.moving()
        self.execution.pause()
        self.execution.advance(self.clock.instant(INT64_MAX))
        wire = export_execution(self.execution)
        restored = restore_execution(wire)
        before = restored.state
        self.assertEqual((before.mode, before.now.ticks), ("paused", INT64_MAX))
        self.assert_code("integer_range", restored.resume)
        self.assertIs(restored.state, before)
        self.assertEqual(restored.stop().mode, "stopped")
        wire["mode"] = "running"
        self.assert_code("integer_range", restore_execution, wire)

    def test_revision_limit_allows_noops_and_rejects_changes_without_publication(self):
        wire = export_execution(self.execution)
        wire["revision"] = str(INT64_MAX)
        execution = restore_execution(wire)
        before = execution.state
        self.assertIs(execution.advance(before.now), before)
        self.assertIs(execution.pause(), before)
        self.assertIs(execution.stop(), before)
        self.assert_code("integer_range", execution.advance, self.clock.instant(1))
        self.assert_code("integer_range", execution.start, [])
        self.assertIs(execution.state, before)
        self.moving()
        wire = export_execution(self.execution)
        wire["revision"] = str(INT64_MAX)
        execution = restore_execution(wire)
        before = execution.state
        self.assertIs(execution.advance(before.now), before)
        self.assert_code("integer_range", execution.pause, at=self.clock.instant(5))
        self.assertIs(execution.state, before)

    def test_validation_establishes_current_consistency_without_claiming_history(self):
        wire = export_execution(self.execution)
        wire.update(mode="stopped", revision="123", now=self.clock.instant(50).to_wire(),
                    position=self.point(99, 77).to_wire())
        restored = restore_execution(wire)
        self.assertEqual((restored.state.position, restored.state.revision, restored.state.mode),
                         (self.point(99, 77), 123, "stopped"))
        self.assertIsNone(restored.state.route)

    def test_snapshot_may_be_abandoned_by_constructing_an_idle_position_owner(self):
        self.moving()
        abandoned = RouteExecution(self.clock, self.execution.state.position, now=self.execution.state.now)
        self.assertEqual(abandoned.state.position, self.execution.state.position)
        self.assertEqual((abandoned.state.mode, abandoned.state.revision, abandoned.state.route),
                         ("idle", 0, None))
        self.assertEqual(export_execution(abandoned)["route"], None)


if __name__ == "__main__":
    unittest.main()
