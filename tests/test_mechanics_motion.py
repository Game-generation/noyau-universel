"""Constrained mechanical steps: independent outcomes and failure atomicity."""

from dataclasses import FrozenInstanceError
from fractions import Fraction
import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

from noyau.interactions import Capability, InteractionProfile, InteractionWorld
from noyau.mechanics import BodyState, Force, Impulse, UniformAcceleration
from noyau.mechanics_motion import MechanicalPlan, MechanicalWorld, SupportPlane
from noyau.occupancy import Bounds, Occupant, OccupancyIndex


GRAVITY = UniformAcceleration("gravity", (0, 0, -4))


def make_world(*, at=(0, 0, 2), size=(1, 1, 1), mass=2, velocity=(0, 0, 0),
               support=None, obstacles=(), profile=None, bounds=None, tolerance=0.0):
    index = OccupancyIndex(bounds or Bounds((-32, -32, -32), (32, 32, 32)),
                           tolerance=tolerance)
    index = index.with_occupant(Occupant("body", (Bounds.from_size(size, at=at),)))
    for occupant in obstacles:
        index = index.with_occupant(occupant)
    interactions = InteractionWorld(index, None if profile is None else {"body": profile})
    return MechanicalWorld(interactions, (BodyState("body", mass, velocity),), support=support)


def obstacle(identity, at, size=(1, 1, 1)):
    return Occupant(identity, (Bounds.from_size(size, at=at),))


def lower(world):
    return world.interactions.index.get("body").parts[0].lower


class MechanicalMotionTests(unittest.TestCase):
    def test_inertia_without_hidden_gravity(self):
        world = make_world(velocity=(2, -1, 0))
        plan = world.prepare_step("body", .5, max_step=.5)
        result = world.commit(plan)
        self.assertEqual(lower(result), (1, -.5, 2))
        self.assertIs(result.body("body"), world.body("body"))
        self.assertIsNone(plan.reaction)
        self.assertFalse(plan.resting)
        self.assertEqual(lower(world), (0, 0, 2))

    def test_force_mass_and_velocity_are_si_not_interaction_effort(self):
        world = make_world()
        plan = world.prepare_step("body", .5, forces=(Force("actuator", (6, 0, 0)),),
                                  max_step=.5)
        self.assertTrue(plan.accepted)
        self.assertEqual(plan.result.body("body").velocity, (1.5, 0, 0))
        self.assertEqual(lower(plan.result), (.75, 0, 2))
        self.assertEqual(plan.step.net_force, (6, 0, 0))
        self.assertEqual(plan.segments[0].interaction.evaluations, ())

    def test_explicit_uniform_gravity_falls(self):
        world = make_world()
        plan = world.prepare_step("body", .5, accelerations=(GRAVITY,), max_step=.5)
        self.assertEqual(lower(plan.result), (0, 0, 1))
        self.assertEqual(plan.result.body("body").velocity, (0, 0, -2))
        self.assertIsNone(plan.reaction)
        self.assertEqual(plan.step.accelerations, (GRAVITY,))

    def test_arriving_exactly_at_end_cancels_normal_velocity(self):
        world = make_world(at=(0, 0, .25), support=SupportPlane("ground", 0))
        plan = world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertEqual(lower(plan.result), (0, 0, 0))
        self.assertEqual(plan.result.body("body").velocity, (0, 0, 0))
        self.assertEqual([(s.kind, s.fraction) for s in plan.segments], [("arrival", 1)])
        self.assertEqual(plan.reaction, Impulse("ground", (0, 0, 2)))
        self.assertTrue(plan.resting)

    def test_contact_then_slide_keeps_full_tangential_travel(self):
        world = make_world(velocity=(2, 1, -4), support=SupportPlane("ground", 0))
        plan = world.prepare_step("body", 1, max_step=1)
        self.assertEqual([(s.kind, s.delta, s.fraction) for s in plan.segments],
                         [("arrival", (1, .5, -2), .5), ("slide", (1, .5, 0), .5)])
        self.assertEqual(lower(plan.result), (2, 1, 0))
        self.assertEqual(plan.result.body("body").velocity, (2, 1, 0))
        self.assertEqual(plan.reaction, Impulse("ground", (0, 0, 8)))
        self.assertFalse(plan.resting)

    def test_obstacle_in_second_segment_refuses_every_effect(self):
        wall = obstacle("wall", (2.5, 0, 0), (.25, 2, .5))
        world = make_world(velocity=(2, 0, -4), support=SupportPlane("ground", 0),
                           obstacles=(wall,))
        original_index, original_body = world.interactions.index, world.body("body")
        plan = world.prepare_step("body", 1, max_step=1)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")
        self.assertEqual(len(plan.segments), 2)
        self.assertTrue(plan.segments[0].interaction.accepted)
        self.assertFalse(plan.segments[1].interaction.accepted)
        self.assertIsNone(plan.result)
        self.assertIsNone(plan.reaction)
        self.assertIs(world.interactions.index, original_index)
        self.assertIs(world.body("body"), original_body)
        self.assertEqual(lower(world), (0, 0, 2))
        with self.assertRaisesRegex(ValueError, "refused_plan"):
            world.commit(plan)

    def test_thin_wall_is_checked_on_linear_path(self):
        wall = obstacle("wall", (2, 0, 1), (.001, 2, 3))
        world = make_world(velocity=(5, 0, 0), obstacles=(wall,))
        plan = world.prepare_step("body", 1, max_step=1)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")
        self.assertEqual(lower(world), (0, 0, 2))

    def test_normal_obstacle_does_not_become_support(self):
        floor = obstacle("finite-platform", (-2, -2, -.5), (4, 4, .5))
        world = make_world(at=(0, 0, .25), velocity=(0, 0, -2), obstacles=(floor,))
        plan = world.prepare_step("body", .5, max_step=.5)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")
        self.assertIsNone(plan.reaction)
        self.assertEqual(world.body("body").velocity, (0, 0, -2))

    def test_penetration_capability_does_not_change_physical_block_mode(self):
        profile = InteractionProfile(can_penetrate=True)
        wall = obstacle("wall", (2, 0, 2))
        world = make_world(velocity=(4, 0, 0), profile=profile, obstacles=(wall,))
        interaction = world.interactions.with_profile(
            "wall", InteractionProfile(penetrate=Capability(True, 0)))
        world = world.with_interactions(interaction)
        plan = world.prepare_step("body", 1, max_step=1)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")
        self.assertEqual(plan.segments[0].interaction.evaluations, ())

    def test_stationary_body_is_validated_once_then_reuses_clearance(self):
        world = make_world(at=(0, 0, 0), support=SupportPlane("ground", 0))
        first = world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertTrue(first.accepted)
        self.assertEqual(len(first.segments), 1)
        self.assertIs(first.result.interactions.index, world.interactions.index)
        self.assertEqual(first.result.interactions.index.stats()["coverage_computations"],
                         world.interactions.index.stats()["coverage_computations"])
        checked = world.commit(first)
        with patch("noyau.interactions.sweep_translation", side_effect=AssertionError("queried")):
            second = checked.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertTrue(second.resting)
        self.assertEqual(second.segments, ())
        self.assertEqual(second.pair_tests, 0)
        self.assertIs(second.result, checked)
        self.assertEqual(second.reaction, Impulse("ground", (0, 0, 2)))
        self.assertEqual(second.step.accelerations, (GRAVITY,))

    def test_initial_overlap_cannot_enter_stationary_clearance_cache(self):
        world = make_world(at=(0, 0, 0), support=SupportPlane("ground", 0),
                           obstacles=(obstacle("overlap", (.5, .5, .5)),))
        plan = world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")
        self.assertIsNone(plan.result)

    def test_movement_disabled_even_at_rest(self):
        world = make_world(at=(0, 0, 0), profile=InteractionProfile(can_move=False),
                           support=SupportPlane("ground", 0))
        plan = world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "movement_disabled")
        self.assertEqual(plan.segments, ())

    def test_removing_support_allows_fall(self):
        world = make_world(at=(0, 0, 0), support=SupportPlane("ground", 0))
        world = world.commit(world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25))
        unsupported = world.with_support(None)
        plan = unsupported.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertEqual(lower(plan.result), (0, 0, -.25))
        self.assertEqual(plan.result.body("body").velocity, (0, 0, -1))
        self.assertFalse(plan.resting)
        self.assertIsNone(plan.reaction)
        self.assertEqual(lower(world), (0, 0, 0))

    def test_upward_impulse_lifts_from_support(self):
        world = make_world(at=(0, 0, 0), support=SupportPlane("ground", 0))
        plan = world.prepare_step("body", .5, impulses=(Impulse("jump", (0, 0, 8)),),
                                  accelerations=(GRAVITY,), max_step=.5)
        self.assertEqual(plan.result.body("body").velocity, (0, 0, 2))
        self.assertEqual(lower(plan.result), (0, 0, 1))
        self.assertIsNone(plan.reaction)
        self.assertFalse(plan.resting)

    def test_tangential_force_wakes_supported_body(self):
        world = make_world(at=(0, 0, 0), support=SupportPlane("ground", 0))
        world = world.commit(world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25))
        plan = world.prepare_step("body", .5, forces=(Force("push", (8, 0, 0)),),
                                  accelerations=(GRAVITY,), max_step=.5)
        self.assertEqual(lower(plan.result), (1, 0, 0))
        self.assertEqual(plan.result.body("body").velocity, (2, 0, 0))
        self.assertFalse(plan.resting)

    def test_upward_acceleration_does_not_announce_stable_rest_after_impact(self):
        world = make_world(at=(0, 0, .5), velocity=(0, 0, -2),
                           support=SupportPlane("ground", 0))
        plan = world.prepare_step("body", 1, accelerations=(UniformAcceleration("up", (0, 0, 1)),),
                                  max_step=1)
        self.assertEqual(lower(plan.result), (0, 0, 0))
        self.assertEqual(plan.result.body("body").velocity, (0, 0, 0))
        self.assertFalse(plan.resting)

    def test_departure_below_plane_refuses_even_within_tolerance(self):
        world = make_world(at=(0, 0, -1e-12), support=SupportPlane("ground", 0, tolerance=1e-9))
        plan = world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "initial_below_support")
        self.assertEqual(plan.pair_tests, 0)

    def test_small_nonnegative_gap_is_explicit_contact_band(self):
        gap = 1e-10
        world = make_world(at=(0, 0, gap), support=SupportPlane("ground", 0, tolerance=1e-9))
        plan = world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertTrue(plan.resting)
        self.assertEqual(lower(plan.result)[2], gap)
        self.assertIs(plan.result.interactions.index, world.interactions.index)

    def test_landing_rounds_towards_free_half_space_without_reshaping(self):
        world = make_world(at=(0, 0, 1.1), velocity=(0, 0, -2),
                           support=SupportPlane("ground", -.3))
        plan = world.prepare_step("body", 1, max_step=1)
        landed = lower(plan.result)[2]
        self.assertGreaterEqual(Fraction(landed), Fraction(-.3))
        self.assertLessEqual(Fraction(landed) - Fraction(-.3), Fraction(1e-9))
        self.assertEqual(plan.result.body("body").velocity, (0, 0, 0))
        self.assertEqual(plan.segments[0].delta[2], -1.4)
        self.assertEqual(len(plan.result.interactions.index.get("body").parts), 1)

    def test_unrepresentable_exact_landing_raises_without_changes(self):
        world = make_world(at=(0, 0, 1.1), velocity=(0, 0, -2),
                           support=SupportPlane("ground", -.3, tolerance=0))
        index, body = world.interactions.index, world.body("body")
        with self.assertRaisesRegex(ValueError, "within tolerance"):
            world.prepare_step("body", 1, max_step=1)
        self.assertIs(world.interactions.index, index)
        self.assertIs(world.body("body"), body)

    def test_gap_and_normal_force_use_bottom_of_whole_union(self):
        world = make_world(at=(0, 0, 2), velocity=(0, 0, -4), support=SupportPlane("ground", 0))
        union = Occupant("body", (Bounds.from_size((1, 1, 1), at=(0, 0, 2)),
                                  Bounds.from_size((1, 1, .5), at=(2, 0, .5))))
        world = world.with_interactions(world.interactions.with_occupant(union))
        plan = world.prepare_step("body", 1, max_step=1)
        shapes = plan.result.interactions.index.get("body").parts
        self.assertEqual([part.lower[2] for part in shapes], [1.5, 0])
        self.assertEqual(plan.reaction.vector, (0, 0, 8))

    def test_plane_does_not_make_unknown_space_known(self):
        world = make_world(at=(0, 0, .25), velocity=(5, 0, -1),
                           bounds=Bounds((-1, -1, -1), (3, 3, 3)),
                           support=SupportPlane("ground", 0))
        plan = world.prepare_step("body", 1, max_step=1)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "unknown_region")
        self.assertIsNone(plan.result)

    def test_budget_is_shared_by_arrival_and_slide(self):
        # A nearby obstacle is a broad candidate, without intersecting the path.
        near = obstacle("near", (2.5, 1.5, 0), (.25, .25, .5))
        world = make_world(velocity=(2, 0, -4), support=SupportPlane("ground", 0), obstacles=(near,))
        full = world.prepare_step("body", 1, max_step=1)
        self.assertTrue(full.accepted)
        self.assertGreater(full.pair_tests, 0)
        self.assertEqual(full.pair_tests, sum(s.interaction.pair_tests for s in full.segments))
        exact = world.prepare_step("body", 1, max_step=1, max_pair_tests=full.pair_tests)
        self.assertTrue(exact.accepted)
        short = world.prepare_step("body", 1, max_step=1, max_pair_tests=full.pair_tests - 1)
        self.assertFalse(short.accepted)
        self.assertEqual(short.reason, "budget_exhausted")
        self.assertLessEqual(short.pair_tests, full.pair_tests - 1)
        self.assertIsNone(short.result)
        self.assertEqual(lower(world), (0, 0, 2))

    def test_geometry_change_invalidates_clearance(self):
        world = make_world(at=(0, 0, 0), support=SupportPlane("ground", 0))
        world = world.commit(world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25))
        changed = world.with_interactions(world.interactions.with_occupant(obstacle("new", (.5, .5, .5))))
        plan = changed.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")

    def test_support_change_and_body_change_stale_a_plan(self):
        world = make_world(support=SupportPlane("ground", 0))
        plan = world.prepare_step("body", .25, accelerations=(GRAVITY,), max_step=.25)
        for changed in (world.with_support(None), world.with_body(BodyState("body", 3)),
                        world.with_interactions(world.interactions.with_profile(
                            "body", InteractionProfile(can_move=False)))):
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(ValueError, "stale_plan"):
                    changed.commit(plan)
        raised_plane = world.with_support(SupportPlane("new-plane", 4))
        refused = raised_plane.prepare_step("body", .25, max_step=.25)
        self.assertEqual(refused.reason, "initial_below_support")
        self.assertEqual(lower(raised_plane), (0, 0, 2))

    def test_other_attached_body_is_frozen_during_this_operation(self):
        other = obstacle("other", (3, 0, 2))
        world = make_world(velocity=(4, 0, 0), obstacles=(other,))
        other_body = BodyState("other", 8, (100, 0, 0))
        world = world.with_body(other_body)
        plan = world.prepare_step("body", 1, max_step=1)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "blocked_contact")
        self.assertIs(world.body("other"), other_body)
        self.assertIs(world.interactions.index.get("other"), other)

    def test_detachment_and_external_deletion_are_explicit(self):
        world = make_world()
        removed = world.interactions.without("body")
        with self.assertRaises(KeyError):
            world.with_interactions(removed)
        detached = world.without_body("body")
        self.assertIs(detached.interactions, world.interactions)
        self.assertEqual(detached.bodies, {})
        adopted = detached.with_interactions(removed)
        self.assertEqual(adopted.bodies, {})

    def test_plan_and_values_are_immutable_local_objects(self):
        world = make_world()
        plan = world.prepare_step("body", .25, max_step=.25)
        with self.assertRaises(FrozenInstanceError):
            world.support = SupportPlane("ground", 0)
        with self.assertRaises(TypeError):
            world.bodies["body"] = BodyState("body", 3)
        with self.assertRaises(FrozenInstanceError):
            plan.accepted = False
        with self.assertRaises(TypeError):
            world.commit({"accepted": True})
        unsealed = object.__new__(MechanicalPlan)
        with self.assertRaisesRegex(ValueError, "stale_plan"):
            world.commit(unsealed)

    def test_invalid_support_bodies_frames_and_budgets_are_rejected(self):
        world = make_world()
        for value in (True, "0", math.nan, math.inf):
            with self.subTest(value=value):
                with self.assertRaises((ValueError, TypeError)):
                    SupportPlane("ground", value)
        with self.assertRaises(ValueError):
            SupportPlane("ground", 0, tolerance=-1)
        with self.assertRaises(ValueError):
            world.with_support(SupportPlane("ground", 0, frame="elsewhere"))
        with self.assertRaises(ValueError):
            world.with_body(BodyState("body", 2, frame="elsewhere"))
        with self.assertRaises(ValueError):
            MechanicalWorld(world.interactions, [world.body("body"), world.body("body")])
        with self.assertRaises(ValueError):
            MechanicalWorld(world.interactions, {"wrong": world.body("body")})
        with self.assertRaises(KeyError):
            world.with_body(BodyState("missing", 2))
        for value in (True, -1, world.interactions.index.max_pair_tests + 1):
            with self.subTest(budget=value):
                with self.assertRaises((ValueError, TypeError)):
                    world.prepare_step("body", .25, max_step=.25, max_pair_tests=value)

    def test_overflowing_reaction_cannot_publish(self):
        world = make_world(at=(0, 0, 0), mass=1e308, velocity=(0, 0, -1e308),
                           support=SupportPlane("ground", 0))
        with self.assertRaisesRegex(ValueError, "reaction impulse"):
            world.prepare_step("body", 1e-308, max_step=1)
        self.assertEqual(lower(world), (0, 0, 0))
        self.assertEqual(world.body("body").velocity, (0, 0, -1e308))

    def test_large_object_stays_one_occupant_and_unchanged_objects_are_reused(self):
        distant = tuple(obstacle(f"fixed-{i}", (i * .5, 10, 0), (.25, .25, .25))
                        for i in range(20))
        world = make_world(size=(6, 3, 2), velocity=(1, 0, 0), obstacles=distant)
        plan = world.prepare_step("body", .5, max_step=.5)
        result = world.commit(plan)
        self.assertEqual(len(result.interactions.index.items()), 21)
        self.assertEqual(len(result.interactions.index.get("body").parts), 1)
        for item in distant:
            self.assertIs(result.interactions.index.get(item.id), item)
        self.assertEqual(result.interactions.index.stats()["coverage_computations"],
                         world.interactions.index.stats()["coverage_computations"] + 1)

    def test_constant_load_substeps_approach_reference_then_settle(self):
        # Independent analytic free-fall reference, used only while above the
        # plane. Euler's position error decreases under subdivision.
        errors = []
        for count in (4, 8, 16, 32):
            world = make_world(at=(0, 0, 10), support=SupportPlane("ground", 0))
            dt = 1 / count
            for _ in range(count):
                plan = world.prepare_step("body", dt, accelerations=(GRAVITY,), max_step=dt)
                self.assertTrue(plan.accepted)
                world = world.commit(plan)
            self.assertAlmostEqual(world.body("body").velocity[2], -4)
            errors.append(abs(lower(world)[2] - 8))
        for coarse, fine in zip(errors, errors[1:]):
            self.assertAlmostEqual(coarse, 2 * fine)

    def test_handwritten_conformance_vectors(self):
        path = Path(__file__).parent / "fixtures" / "c04b-vectors.json"
        data = json.loads(path.read_text())
        self.assertEqual(data["model"], "horizontal-support/block/v1")
        for vector in data["vectors"]:
            with self.subTest(vector=vector["name"]):
                support = None if vector["support"] is None else SupportPlane(**vector["support"])
                world = make_world(at=vector["at"], velocity=vector["velocity"],
                                   mass=vector["mass"], support=support,
                                   obstacles=tuple(obstacle(item["id"], item["at"], item["size"])
                                                   for item in vector.get("obstacles", ())))
                loads = tuple(UniformAcceleration(item["source"], item["vector"])
                              for item in vector.get("accelerations", ()))
                plan = world.prepare_step("body", vector["seconds"], accelerations=loads,
                                          max_step=vector["seconds"])
                expected = vector["expected"]
                self.assertEqual(plan.accepted, expected["accepted"])
                self.assertEqual(plan.reason, expected["reason"])
                self.assertEqual(plan.resting, expected["resting"])
                if plan.accepted:
                    self.assertEqual(lower(plan.result), tuple(expected["at"]))
                    self.assertEqual(plan.result.body("body").velocity, tuple(expected["velocity"]))
                    reaction = None if plan.reaction is None else list(plan.reaction.vector)
                    self.assertEqual(reaction, expected["reaction"])
                else:
                    self.assertIsNone(plan.result)
                    self.assertEqual(lower(world), tuple(vector["at"]))


if __name__ == "__main__":
    unittest.main()
