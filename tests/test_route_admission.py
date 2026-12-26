"""C04c.4: route admission, whole-object projection and local atomicity."""

from fractions import Fraction
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau.contracts import ContractError, StableId
from noyau.interactions import Capability, InteractionProfile, InteractionWorld
from noyau.locomotion import DurationRule, SpeedRule
from noyau.occupancy import Bounds, OccupancyIndex, Occupant
from noyau.route_admission import SpatialAnchor, SpatialExecutionPlan, SpatialRouteExecution
from noyau.route_execution import RouteExecution
from noyau.route_execution_state import export_execution, restore_execution
from noyau.routes import MoveTo, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("admission-test", value)


class RouteAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"), Fraction(1, 120))
        self.unit = Unit(ident("metre"), ident("length"))
        self.frame = ident("coordinates")

    def p(self, x, y=0, z=None):
        return Point(self.frame, (x, y) if z is None else (x, y, z), self.unit)

    def occupant(self, identity, lower, upper):
        return Occupant(identity, (Bounds(lower, upper),))

    def make(self, obstacles=(), *, profile=None, position=None, actor=None,
             known=None, max_steps=256, max_pair_tests=100000, bucket_size=4):
        position = self.p(0) if position is None else position
        actor = self.occupant("mobile", (0, 0, 0), (1, 1, 1)) if actor is None else actor
        known = Bounds((-20, -20, -20), (20, 20, 20)) if known is None else known
        index = OccupancyIndex(known, bucket_size=bucket_size, max_pair_tests=max_pair_tests)
        for item in (actor, *obstacles):
            index = index.with_occupant(item)
        world = InteractionWorld(index, None if profile is None else {"mobile": profile})
        controller = RouteExecution(self.clock, position, max_steps=max_steps)
        return SpatialRouteExecution(controller, world, "mobile", metre=self.unit)

    def rule(self, ticks):
        return DurationRule(self.clock.duration(ticks))

    def start(self, execution, *points, ticks=10):
        plan = execution.start([MoveTo(p) for p in points], self.rule(ticks))
        self.assertTrue(plan.accepted)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_thin_wall_is_not_tunnelled_by_late_advance(self):
        wall = self.occupant("wall", (4, -1, -1), (4.03125, 2, 2))
        e = self.make([wall])
        self.start(e, self.p(10))
        before = e.state
        plan = e.advance(self.clock.instant(100))
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")
        self.assertEqual(plan.checks[0].motion.contacts[0].id, "wall")
        self.assertIs(e.state, before)
        self.assertEqual(e.state.execution.now.ticks, 0)

    def test_actual_corner_not_chord(self):
        # The direct diagonal would collide; the supplied L route does not.
        wall = self.occupant("middle", (2, 2, 0), (3, 3, 1))
        e = self.make([wall])
        self.start(e, self.p(5), self.p(5, 5))
        before = e.state
        plan = e.prepare_advance(self.clock.instant(20))
        self.assertTrue(plan.accepted)
        self.assertIs(e.state, before)
        self.assertEqual([c.portion.destination for c in plan.checks], [self.p(5), self.p(5, 5)])
        e.commit(plan)
        self.assertEqual(e.state.position, self.p(5, 5))
        self.assertEqual(e.state.world.index.get("mobile").parts[0].lower, (5, 5, 0))

    def test_refusal_second_segment_keeps_everything(self):
        wall = self.occupant("second", (5, 3, 0), (6, 4, 1))
        e = self.make([wall])
        self.start(e, self.p(5), self.p(5, 5))
        before = e.state
        plan = e.advance(self.clock.instant(20))
        self.assertEqual([c.reason for c in plan.checks], ["allowed", "blocked_contact"])
        self.assertIsNone(plan.after)
        self.assertIs(e.state, before)
        self.assert_code("refused_plan", e.commit, plan)

    def test_closed_loop_still_checks_actual_traversal(self):
        e = self.make([self.occupant("wall", (2, 0, 0), (3, 1, 1))])
        self.start(e, self.p(4), self.p(0))
        before = e.state
        self.assertEqual(e.advance(self.clock.instant(20)).reason, "blocked_contact")
        self.assertIs(e.state, before)

    def test_closed_loop_reuses_original_occupation_when_free(self):
        e = self.make()
        self.start(e, self.p(4), self.p(0))
        world = e.state.world
        plan = e.advance(self.clock.instant(20))
        self.assertTrue(plan.accepted)
        self.assertEqual(len(plan.checks), 2)
        self.assertIs(e.state.world, world)
        self.assertEqual(e.state.execution.arrived_at, self.clock.instant(20))

    def test_pause_resume_and_actual_portion_dates(self):
        e = self.make()
        self.start(e, self.p(10), ticks=10)
        plan = e.pause(at=self.clock.instant(3))
        self.assertTrue(plan.accepted)
        self.assertEqual(e.state.position, self.p(3))
        self.assertEqual(e.state.execution.elapsed.ticks, 3)
        world = e.state.world
        self.assertTrue(e.resume(at=self.clock.instant(20), max_pair_tests=0).accepted)
        self.assertIs(e.state.world, world)
        plan = e.advance(self.clock.instant(40))
        c = plan.checks[0].portion
        self.assertEqual((c.start.ticks, c.finish.ticks), (20, 27))
        self.assertEqual((c.origin, c.destination), (self.p(3), self.p(10)))
        self.assertEqual(e.state.execution.arrived_at.ticks, 27)
        self.assertEqual(e.state.execution.now.ticks, 40)

    def test_waits_and_zero_steps_need_no_geometry(self):
        e = self.make()
        self.assertTrue(e.start([WaitFor(self.clock.duration(0)),
                                 WaitFor(self.clock.duration(5)),
                                 MoveTo(self.p(0), self.rule(0))]).accepted)
        world = e.state.world
        with patch("noyau.route_admission._sweep_rational_parts", side_effect=AssertionError):
            plan = e.advance(self.clock.instant(100), max_pair_tests=0)
        self.assertTrue(plan.accepted)
        self.assertEqual(len(plan.checks), 1)
        self.assertEqual(plan.checks[0].reason, "stationary")
        self.assertIs(e.state.world, world)
        self.assertEqual(e.state.execution.arrived_at.ticks, 5)

    def test_replace_checks_old_path_not_new_future_path(self):
        e = self.make([self.occupant("wall", (4, 0, 0), (5, 1, 1))])
        self.start(e, self.p(10))
        before = e.state
        p = e.replace([MoveTo(self.p(0))], self.rule(3), at=self.clock.instant(6))
        self.assertEqual(p.reason, "blocked_contact")
        self.assertIs(e.state, before)
        p = e.replace([MoveTo(self.p(0))], self.rule(3), at=self.clock.instant(2))
        self.assertTrue(p.accepted)
        self.assertEqual(e.state.position, self.p(2))
        self.assertEqual(e.state.execution.route.origin, self.p(2))
        self.assertTrue(e.advance(self.clock.instant(5)).accepted)
        self.assertEqual(e.state.position, self.p(0))

    def test_future_stop_checks_path_even_when_route_would_be_discarded(self):
        e = self.make([self.occupant("wall", (2, 0, 0), (3, 1, 1))])
        self.start(e, self.p(8))
        before = e.state
        self.assertEqual(e.stop(at=self.clock.instant(20)).reason, "blocked_contact")
        self.assertIs(e.state, before)
        self.assertTrue(e.stop().accepted)
        self.assertEqual(e.state.execution.mode, "stopped")

    def test_unknown_region_never_free(self):
        e = self.make(known=Bounds((-2, -2, -2), (5, 5, 5)))
        self.start(e, self.p(8))
        before = e.state
        p = e.advance(self.clock.instant(10))
        self.assertFalse(p.accepted)
        self.assertEqual(p.reason, "unknown_region")
        self.assertIs(e.state, before)

    def test_shared_pair_budget_across_two_portions(self):
        # Candidate near each segment, but never actually intersecting.
        obs = self.occupant("near", (2, 2, 0), (3, 3, 1))
        e = self.make([obs], bucket_size=20)
        self.start(e, self.p(5), self.p(5, 5))
        full = e.prepare_advance(self.clock.instant(20))
        self.assertTrue(full.accepted)
        self.assertGreater(full.pair_tests, 1)
        self.assertEqual(full.pair_tests, sum(
            (c.motion.pair_tests if c.motion else 0) + (c.endpoint.pair_tests if c.endpoint else 0)
            for c in full.checks))
        before = e.state
        short = e.advance(self.clock.instant(20), max_pair_tests=full.pair_tests - 1)
        self.assertEqual(short.reason, "budget_exhausted")
        self.assertLessEqual(short.pair_tests, full.pair_tests - 1)
        self.assertIs(e.state, before)

    def test_portion_limit_and_empty_budget(self):
        e = self.make()
        self.start(e, self.p(1), self.p(2))
        before = e.state
        p = e.advance(self.clock.instant(20), max_portions=1)
        self.assertEqual((p.reason, p.pair_tests, p.checks), ("portion_budget_exhausted", 0, ()))
        self.assertIs(e.state, before)
        self.assertTrue(e.advance(self.clock.instant(20), max_portions=2, max_pair_tests=0).accepted)

    def test_blocking_profile_does_not_infer_displacement_or_penetration(self):
        actor_profile = InteractionProfile(can_displace=True, can_penetrate=True)
        target = self.occupant("target", (3, 0, 0), (4, 1, 1))
        e = self.make([target], profile=actor_profile)
        e.set_world(e.state.world.with_profile("target", InteractionProfile(
            displace=Capability(True), penetrate=Capability(True))))
        self.start(e, self.p(5))
        self.assertEqual(e.advance(self.clock.instant(10)).reason, "blocked_contact")

    def test_movement_disabled_but_wait_allowed(self):
        e = self.make(profile=InteractionProfile(can_move=False))
        self.assertTrue(e.start([WaitFor(self.clock.duration(2)), MoveTo(self.p(4))], self.rule(4)).accepted)
        self.assertTrue(e.advance(self.clock.instant(2)).accepted)
        before = e.state
        self.assertEqual(e.advance(self.clock.instant(3)).reason, "movement_disabled")
        self.assertIs(e.state, before)

    def test_stale_foreign_and_idempotent_preparations(self):
        e = self.make()
        self.start(e, self.p(8))
        a = e.prepare_advance(self.clock.instant(1))
        b = e.prepare_advance(self.clock.instant(2))
        self.assertIs(e.commit(a), e.commit(a))
        self.assert_code("stale_plan", e.commit, b)
        self.assert_code("foreign_plan", self.make().commit, a)
        self.assert_code("invalid_plan", SpatialExecutionPlan)

    def test_world_change_invalidates_prepared_plan(self):
        e = self.make()
        self.start(e, self.p(8))
        a = e.prepare_advance(self.clock.instant(10))
        changed = e.state.world.with_occupant(self.occupant("new", (4, 0, 0), (5, 1, 1)))
        before = e.state
        e.set_world(changed)
        self.assertEqual(e.state.position, before.position)
        self.assertIs(e.state.execution, before.execution)
        self.assert_code("stale_plan", e.commit, a)
        self.assertEqual(e.advance(self.clock.instant(10)).reason, "blocked_contact")

    def test_world_cannot_change_attached_pose(self):
        e = self.make()
        before = e.state
        changed = before.world.with_occupant(self.occupant("mobile", (1, 0, 0), (2, 1, 1)))
        self.assert_code("pose_mismatch", e.set_world, changed)
        self.assertIs(e.state, before)
        self.assert_code("revision_conflict", e.advance, self.clock.instant(1), expected_revision=1)

    def test_detached_controller_and_checkpoint_reattachment(self):
        e = self.make()
        self.start(e, self.p(1), ticks=3)
        e.advance(self.clock.instant(1))
        anchor = e.anchor
        old_plan = e.prepare_advance(self.clock.instant(3))
        detached = e.detached_execution()
        wire = export_execution(detached)
        detached.advance(self.clock.instant(3))
        self.assertEqual(e.state.position, self.p(Fraction(1, 3)))
        restored = SpatialRouteExecution(restore_execution(wire), e.state.world,
                                         "mobile", metre=self.unit, anchor=anchor)
        self.assert_code("foreign_plan", restored.commit, old_plan)
        self.assertTrue(restored.advance(self.clock.instant(3)).accepted)
        self.assertTrue(e.commit(old_plan))
        self.assertEqual(restored.state.position, e.state.position)
        self.assertEqual(restored.state.world.index.get("mobile"), e.state.world.index.get("mobile"))

    def test_fractional_updates_do_not_accumulate_metric_rounding(self):
        direct, split = self.make(), self.make()
        for e in (direct, split):
            self.start(e, self.p(7), ticks=21)
        direct.advance(self.clock.instant(21))
        for tick in range(1, 22):
            p = split.advance(self.clock.instant(tick))
            self.assertTrue(p.accepted, p.reason)
            part = split.state.world.index.get("mobile").parts[0]
            x = Fraction(tick, 3)
            self.assertLessEqual(Fraction(part.lower[0]), x)
            self.assertGreaterEqual(Fraction(part.upper[0]), x + 1)
        self.assertEqual(direct.state.position, split.state.position)
        self.assertEqual(direct.state.world.index.get("mobile"), split.state.world.index.get("mobile"))

    def test_exact_contact_is_allowed(self):
        e = self.make([self.occupant("wall", (4, 0, 0), (5, 1, 1))])
        self.start(e, self.p(3))
        p = e.advance(self.clock.instant(10))
        self.assertTrue(p.accepted, p.reason)
        self.assertEqual(e.state.world.index.get("mobile").parts[0].upper[0], 4)

    def test_three_dimensions_and_noncorner_anchor(self):
        actor = self.occupant("mobile", (2, 3, 4), (3, 4, 5))
        e = self.make(position=self.p(10, 10, 10), actor=actor)
        self.start(e, self.p(11, 12, 13))
        self.assertTrue(e.advance(self.clock.instant(10)).accepted)
        self.assertEqual(e.state.world.index.get("mobile").parts[0].lower, (3, 5, 7))

    def test_incompatible_explicit_anchor(self):
        e = self.make()
        anchor = SpatialAnchor(self.p(1), e.anchor.occupant)
        self.assert_code("pose_mismatch", SpatialRouteExecution, e.detached_execution(),
                         e.state.world, "mobile", metre=self.unit, anchor=anchor)
        self.assert_code("unit_mismatch", SpatialRouteExecution, e.detached_execution(),
                         e.state.world, "mobile", metre=Unit(ident("other"), ident("length")))

    def test_only_final_coverage_rebuilt_not_each_waypoint(self):
        obstacles = [self.occupant("fixed-" + str(i), (i, 12, 0), (i+0.5, 13, 1))
                     for i in range(-10, 10)]
        e = self.make(obstacles)
        self.start(e, self.p(2), self.p(2, 2), self.p(4, 2))
        before = e.state.world.index
        self.assertTrue(e.advance(self.clock.instant(30)).accepted)
        after = e.state.world.index
        self.assertEqual(after.stats()["coverage_computations"], before.stats()["coverage_computations"] + 1)
        for obj in obstacles:
            self.assertIs(after.get(obj.id), before.get(obj.id))

    def test_large_time_jump_has_one_portion_not_one_per_tick(self):
        e = self.make()
        self.start(e, self.p(1), ticks=1_000_000_000)
        p = e.advance(self.clock.instant(1_000_000_002))
        self.assertTrue(p.accepted)
        self.assertEqual(len(p.checks), 1)
        self.assertEqual(e.state.execution.arrived_at.ticks, 1_000_000_000)

    def test_isolated_import_has_no_graphics_or_other_domain(self):
        result = subprocess.run([sys.executable, "-c",
            "import sys; import noyau.route_admission; "
            "assert not any(x in sys.modules for x in ('tkinter','noyau.graphics','noyau.mechanics','noyau.stocks','noyau.relations'))"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
