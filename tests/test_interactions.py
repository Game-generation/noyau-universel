"""Capabilities, shared game rules and all-or-nothing interaction plans."""

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import subprocess
import sys
import unittest

from noyau.interactions import (
    Capability, DEFAULT_PROFILE, InteractionPlan, InteractionProfile,
    InteractionWorld, RuleDecision,
)
from noyau.occupancy import Bounds, OccupancyIndex, Occupant


def body(identity, at=(0, 0, 0), size=(1, 1, 1), **kwargs):
    return Occupant(identity, (Bounds.from_size(size, at),), **kwargs)


def actor_profile(**kwargs):
    return InteractionProfile(can_displace=True, can_replace=True, can_penetrate=True, **kwargs)


def target_profile(resistance=2, **kwargs):
    accepted = Capability(True, resistance)
    return InteractionProfile(displace=accepted, replace=accepted, penetrate=accepted, **kwargs)


def world(extra=(), *, index_kwargs=None, actor=actor_profile(), target=target_profile()):
    index = OccupancyIndex(Bounds((-20, -20, -20), (20, 20, 20)), **(index_kwargs or {}))
    for item in (body("actor"), body("target", (2, 0, 0)), *extra):
        index = index.with_occupant(item)
    return InteractionWorld(index, {"actor": actor, "target": target})


class InteractionTests(unittest.TestCase):
    def test_default_profile_is_movable_but_does_not_authorize_interactions(self):
        initial = world(actor=DEFAULT_PROFILE, target=DEFAULT_PROFILE)
        clear = initial.prepare_translation("actor", (0, 2, 0))
        self.assertTrue(clear.accepted)
        self.assertEqual(clear.changes[0].role, "move")
        self.assertEqual(clear.result.index.get("actor").parts[0].lower, (0, 2, 0))
        blocked = initial.prepare_translation("actor", (4, 0, 0))
        self.assertFalse(blocked.accepted)
        self.assertEqual(blocked.reason, "blocked_contact")
        for mode in ("displace", "replace", "penetrate"):
            data = {"target": (body("substitute", (2, 2, 0)),)} if mode == "replace" else None
            result = initial.prepare_translation("actor", (4, 0, 0), mode=mode, replacements=data)
            self.assertEqual(result.reason, "actor_capability_disabled")

    def test_movement_and_displacement_acceptance_are_different_permissions(self):
        initial = world(target=target_profile(can_move=False))
        self.assertEqual(initial.prepare_translation("target", (0, 2, 0)).reason, "movement_disabled")
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2)
        self.assertTrue(plan.accepted)
        self.assertEqual(plan.result.index.get("target").parts[0].lower, (5, 0, 0))

    def test_disabled_target_response_cannot_be_overridden_by_rule(self):
        calls = []
        initial = world(target=InteractionProfile(penetrate=Capability(False, 0, "permissive/v1")))
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="penetrate", effort=100,
                                           rules={"permissive/v1": lambda c: calls.append(c) or RuleDecision(True, "yes")})
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "target_capability_disabled")
        self.assertEqual(calls, [])
        self.assertEqual(initial.index.get("actor").parts[0].lower, (0, 0, 0))

    def test_one_default_formula_has_the_same_threshold_for_every_mode_and_name(self):
        for mode in ("displace", "replace", "penetrate"):
            for identity in ("generic-part", "another-domain"):
                index = OccupancyIndex(Bounds((-20, -20, -20), (20, 20, 20)))
                index = index.with_occupant(body("actor")).with_occupant(body(identity, (2, 0, 0)))
                initial = InteractionWorld(index, {"actor": actor_profile(), identity: target_profile(5)})
                data = {identity: (body("substitute", (2, 3, 0)),)} if mode == "replace" else None
                for effort, expected in ((4.999, False), (5, True), (6, True)):
                    with self.subTest(mode=mode, identity=identity, effort=effort):
                        plan = initial.prepare_translation("actor", (3, 0, 0), mode=mode,
                                                           effort=effort, replacements=data)
                        self.assertEqual(plan.accepted, expected)
                        self.assertEqual(plan.evaluations[0].rule, "threshold/v1")
                        self.assertEqual(plan.evaluations[0].resistance, 5)
                        self.assertEqual(plan.evaluations[0].effort_scale, "game-effort/v1")

    def test_custom_rule_receives_immutable_parameters_and_named_scale(self):
        seen = []
        def weighted(context):
            seen.append(context)
            multiplier = dict(context.actor_profile.parameters)["multiplier"]
            return RuleDecision(context.effort * multiplier >= context.resistance, "weighted_score")
        initial = world(actor=actor_profile(parameters=(("multiplier", 3),)),
                        target=InteractionProfile(penetrate=Capability(True, 5, "weighted/v1")))
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="penetrate", effort=2,
                                           rules={"weighted/v1": weighted})
        self.assertTrue(plan.accepted)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].delta, (3, 0, 0))
        self.assertEqual(plan.evaluations[0].rule, "weighted/v1")
        with self.assertRaises(FrozenInstanceError):
            seen[0].effort = 10
        with self.assertRaises(FrozenInstanceError):
            seen[0].target_profile.penetrate.enabled = False

    def test_rule_errors_and_wrong_return_values_do_not_publish_any_effect(self):
        initial = world(target=InteractionProfile(penetrate=Capability(True, 0, "custom/v1")))
        before_index, before_profiles = initial.index, initial.profiles
        def crash(_):
            raise RuntimeError("provider failure")
        for provider, error in ((crash, RuntimeError), (lambda _: True, TypeError),
                                (lambda _: {"allowed": True}, TypeError)):
            with self.subTest(provider=provider):
                with self.assertRaises(error):
                    initial.prepare_translation("actor", (3, 0, 0), mode="penetrate", rules={"custom/v1": provider})
                self.assertIs(initial.index, before_index)
                self.assertIs(initial.profiles, before_profiles)

    def test_missing_custom_rule_is_an_explicit_refusal(self):
        initial = world(target=InteractionProfile(penetrate=Capability(True, 0, "missing/v1")))
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="penetrate")
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "missing_rule")

    def test_default_rule_identity_cannot_silently_change_formula(self):
        initial = world()
        with self.assertRaisesRegex(ValueError, "reserved"):
            initial.prepare_translation("actor", (3, 0, 0), mode="penetrate",
                                        rules={"threshold/v1": lambda _: RuleDecision(True, "different")})

    def test_effort_scale_mismatch_has_no_implicit_conversion(self):
        initial = world()
        with self.assertRaisesRegex(ValueError, "scale mismatch"):
            initial.prepare_translation("actor", (3, 0, 0), mode="penetrate", effort_scale="newtons")
        alternate = InteractionWorld(initial.index, initial.profiles, effort_scale="strength/v2")
        plan = alternate.prepare_translation("actor", (3, 0, 0), mode="penetrate", effort=2,
                                             effort_scale="strength/v2")
        self.assertTrue(plan.accepted)
        self.assertEqual(plan.evaluations[0].effort_scale, "strength/v2")

    def test_thin_barrier_is_detected_even_when_destination_is_clear(self):
        initial = world().without("target").with_occupant(body("thin", (2, 0, 0), (.001, 1, 1)))
        plan = initial.prepare_translation("actor", (5, 0, 0))
        self.assertFalse(plan.accepted)
        self.assertEqual(tuple(contact.id for contact in plan.motion.contacts), ("thin",))
        self.assertTrue(initial.index.check(body("actor", (5, 0, 0))).allowed)

    def test_final_rounded_shapes_are_checked_in_addition_to_exact_sweep(self):
        index = OccupancyIndex(Bounds((-20, -20, -20), (20, 20, 20)), tolerance=.1)
        index = index.with_occupant(body("actor")).with_occupant(body("target", (1, 0, 0)))
        initial = InteractionWorld(index)
        plan = initial.prepare_translation("actor", (.1, 0, 0))
        self.assertEqual(plan.motion.contacts, ())
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "final_overlap")
        self.assertIsNone(plan.result)
        self.assertIs(initial.index, index)

    def test_penetration_cannot_authorize_an_unexamined_rounded_endpoint_pair(self):
        index = OccupancyIndex(Bounds((-20, -20, -20), (20, 20, 20)), tolerance=.1)
        index = index.with_occupant(body("actor")).with_occupant(body("target", (1, 0, 0)))
        initial = InteractionWorld(index, {"actor": actor_profile(), "target": target_profile(0)})
        plan = initial.prepare_translation("actor", (.1, 0, 0), mode="penetrate", effort=100)
        self.assertEqual(plan.motion.contacts, ())
        self.assertEqual(plan.evaluations, ())
        self.assertEqual(plan.reason, "final_overlap")

    def test_final_endpoint_validation_consumes_the_shared_budget(self):
        initial = world()
        complete = initial.prepare_translation("actor", (2, 0, 0), mode="penetrate", effort=2)
        self.assertTrue(complete.accepted)
        self.assertGreater(complete.pair_tests, complete.motion.pair_tests)
        insufficient = initial.prepare_translation("actor", (2, 0, 0), mode="penetrate", effort=2,
                                                    max_pair_tests=complete.motion.pair_tests)
        self.assertEqual(insufficient.reason, "budget_exhausted")
        self.assertEqual(insufficient.pair_tests, complete.motion.pair_tests)
        self.assertIsNone(insufficient.result)

    def test_penetration_keeps_both_objects_and_has_pair_local_scope(self):
        initial = world()
        target = initial.index.get("target")
        plan = initial.prepare_translation("actor", (2, 0, 0), mode="penetrate", effort=2)
        self.assertTrue(plan.accepted)
        after = initial.commit(plan)
        self.assertEqual(len(after.index), 2)
        self.assertIs(after.index.get("target"), target)
        self.assertEqual(after.index.get("actor").parts, target.parts)
        self.assertEqual(after.prepare_translation("actor", (1, 0, 0)).reason, "blocked_contact")
        self.assertTrue(after.prepare_translation("actor", (1, 0, 0), mode="penetrate", effort=2).accepted)
        other = initial.with_occupant(body("unapproved", (4, 0, 0)))
        refused = other.prepare_translation("actor", (5, 0, 0), mode="penetrate", effort=200)
        self.assertEqual(refused.reason, "target_capability_disabled")
        self.assertEqual(other.index.get("actor").parts[0].lower, (0, 0, 0))

    def test_initial_overlap_requires_authorized_penetration(self):
        initial = world().with_occupant(body("actor", (2.5, 0, 0)))
        self.assertEqual(initial.prepare_translation("actor", (2, 0, 0), mode="displace", effort=2).reason,
                         "initial_overlap")
        plan = initial.prepare_translation("actor", (2, 0, 0), mode="penetrate", effort=2)
        self.assertTrue(plan.accepted)
        self.assertTrue(plan.motion.contacts[0].initial_overlap)

    def test_displacement_prepares_all_participants_in_one_next_snapshot(self):
        initial = world()
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2)
        self.assertTrue(plan.accepted)
        self.assertEqual(initial.index.get("actor").parts[0].lower, (0, 0, 0))
        self.assertEqual(initial.index.get("target").parts[0].lower, (2, 0, 0))
        self.assertEqual([(change.source_id, change.role) for change in plan.changes],
                         [("actor", "move"), ("target", "displace")])
        after = initial.commit(plan)
        self.assertEqual(after.index.get("actor").parts[0].lower, (3, 0, 0))
        self.assertEqual(after.index.get("target").parts[0].lower, (5, 0, 0))
        self.assertEqual(after.revision, initial.revision + 1)

    def test_explicit_target_displacement_and_relative_paths_are_checked(self):
        initial = world()
        safe = initial.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2,
                                           displacements={"target": (4, 0, 0)})
        self.assertTrue(safe.accepted)
        self.assertEqual(safe.result.index.get("target").parts[0].lower, (6, 0, 0))
        crossing = initial.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2,
                                               displacements={"target": (-3, 0, 0)})
        self.assertFalse(crossing.accepted)
        self.assertEqual(crossing.reason, "secondary_contact")

    def test_secondary_obstacle_refuses_whole_displacement_without_implicit_cascade(self):
        initial = world((body("third", (5, 0, 0)),)).with_profile("third", target_profile())
        before = initial.index
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="displace", effort=100)
        self.assertFalse(plan.accepted)
        self.assertEqual(plan.reason, "secondary_contact")
        self.assertIs(initial.index, before)
        self.assertIsNone(plan.result)
        self.assertEqual(plan.changes, ())
        self.assertEqual(tuple(contact.id for contact in plan.motion.contacts), ("target",))

    def test_unknown_secondary_destination_is_never_authorized_by_rule(self):
        initial = world()
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="displace", effort=100,
                                           displacements={"target": (30, 0, 0)})
        self.assertEqual(plan.reason, "unknown_region")
        self.assertIsNone(plan.result)

    def test_replacement_requires_explicit_nonempty_substitutes(self):
        initial = world()
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2)
        self.assertEqual(plan.reason, "replacement_required")
        with self.assertRaisesRegex(ValueError, "nonempty"):
            initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                        replacements={"target": ()})
        self.assertEqual(len(initial.index), 2)

    def test_replacement_new_identity_and_provenance_are_explicit(self):
        initial = world()
        substitute = body("substitute", (2, 2, 0))
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                           replacements={"target": (substitute,)})
        self.assertTrue(plan.accepted)
        after = initial.commit(plan)
        self.assertEqual({item.id for item in after.index.items()}, {"actor", "substitute"})
        self.assertEqual(after.profile("substitute"), DEFAULT_PROFILE)
        removed = [change for change in plan.changes if change.after is None]
        added = [change for change in plan.changes if change.before is None]
        self.assertEqual(removed[0].before.id, "target")
        self.assertEqual(added[0].after.id, "substitute")
        self.assertEqual(added[0].source_id, "target")
        self.assertEqual(removed[0].source_id, "target")

    def test_replacement_may_keep_identity_and_profile_or_choose_new_profile(self):
        initial = world()
        substitute = body("target", (2, 2, 0))
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                           replacements={"target": (substitute,)})
        self.assertTrue(plan.accepted)
        self.assertEqual(plan.result.profile("target"), initial.profile("target"))
        effects = [change for change in plan.changes if change.role == "replace"]
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0].before.id, effects[0].after.id)
        chosen = InteractionProfile(can_move=False)
        overridden = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                                 replacements={"target": (substitute,)},
                                                 replacement_profiles={"target": chosen})
        self.assertEqual(overridden.result.profile("target"), chosen)

    def test_replacement_identity_collisions_are_refused(self):
        initial = world()
        for items in ((body("actor", (2, 2, 0)),),
                      (body("fresh", (2, 2, 0)), body("fresh", (2, 4, 0)))):
            with self.subTest(items=items):
                plan = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                                   replacements={"target": items})
                self.assertEqual(plan.reason, "replacement_identity_conflict")
                self.assertIsNone(plan.result)

    def test_second_invalid_replacement_does_not_publish_first(self):
        initial = world((body("second", (4, 0, 0)),)).with_profile("second", target_profile())
        before_index = initial.index
        plan = initial.prepare_translation("actor", (6, 0, 0), mode="replace", effort=2,
                                           replacements={"target": (body("first-new", (2, 2, 0)),),
                                                         "second": (body("second-new", (30, 2, 0)),)})
        self.assertEqual(plan.reason, "unknown_region")
        self.assertIs(initial.index, before_index)
        self.assertEqual({item.id for item in initial.index.items()}, {"actor", "target", "second"})
        self.assertEqual(plan.changes, ())

    def test_substitute_geometry_and_actor_path_are_both_validated(self):
        initial = world((body("wall", (2, 4, 0)),))
        overlap = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                              replacements={"target": (body("new", (2, 4, 0)),)})
        self.assertEqual(overlap.reason, "replacement_overlap")
        path = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                           replacements={"target": (body("new", (2, 0, 0)),)})
        self.assertEqual(path.reason, "secondary_contact")

    def test_replacement_cannot_modify_unencountered_objects(self):
        initial = world()
        with self.assertRaisesRegex(ValueError, "not encountered"):
            initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                        replacements={"remote": (body("new", (2, 2, 0)),)})
        with self.assertRaisesRegex(ValueError, "not supplied"):
            initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                        replacements={"target": (body("new", (2, 2, 0)),)},
                                        replacement_profiles={"remote": DEFAULT_PROFILE})
        with self.assertRaisesRegex(ValueError, "not encountered"):
            initial.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2,
                                        displacements={"remote": (2, 0, 0)})

    def test_final_capacity_is_checked_after_removing_replaced_objects(self):
        initial = world(index_kwargs={"max_items": 2})
        accepted = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                               replacements={"target": (body("new", (2, 2, 0)),)})
        self.assertTrue(accepted.accepted)
        rejected = initial.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                               replacements={"target": (body("new", (2, 2, 0)),
                                                                         body("extra", (2, 4, 0)))})
        self.assertEqual(rejected.reason, "capacity_exceeded")
        self.assertEqual(len(initial.index), 2)

    def test_shared_budget_includes_secondary_queries_and_relative_pairs(self):
        initial = world((body("second", (4, 0, 0)),)).with_profile("second", target_profile())
        complete = initial.prepare_translation("actor", (6, 0, 0), mode="displace", effort=2)
        self.assertTrue(complete.accepted)
        self.assertGreater(complete.pair_tests, complete.motion.pair_tests)
        limited = initial.prepare_translation("actor", (6, 0, 0), mode="displace", effort=2,
                                              max_pair_tests=complete.pair_tests - 1)
        self.assertFalse(limited.accepted)
        self.assertEqual(limited.reason, "budget_exhausted")
        self.assertLessEqual(limited.pair_tests, complete.pair_tests - 1)
        self.assertIsNone(limited.result)

    def test_unknown_and_incomplete_primary_search_never_invoke_permissive_rule(self):
        calls = []
        initial = world(target=InteractionProfile(penetrate=Capability(True, 0, "yes/v1")))
        provider = lambda context: calls.append(context) or RuleDecision(True, "yes")
        unknown = initial.prepare_translation("actor", (30, 0, 0), mode="penetrate", rules={"yes/v1": provider})
        limited = initial.prepare_translation("actor", (3, 0, 0), mode="penetrate",
                                              rules={"yes/v1": provider}, max_pair_tests=0)
        self.assertEqual(unknown.reason, "unknown_region")
        self.assertEqual(limited.reason, "budget_exhausted")
        self.assertEqual(calls, [])

    def test_target_count_limit_is_independent_of_effort(self):
        initial = world()
        plan = initial.prepare_translation("actor", (3, 0, 0), mode="penetrate", effort=1e9, max_targets=0)
        self.assertEqual(plan.reason, "target_limit")

    def test_old_plan_after_pose_or_profile_change_is_stale(self):
        initial = world()
        plan = initial.prepare_translation("actor", (0, 2, 0))
        profile_changed = initial.with_profile("actor", InteractionProfile(can_move=False))
        geometry_changed = initial.with_occupant(body("target", (4, 0, 0)))
        for modified in (profile_changed, geometry_changed, initial.commit(plan)):
            with self.subTest(modified=modified):
                with self.assertRaisesRegex(ValueError, "stale_plan"):
                    modified.commit(plan)
        self.assertIs(initial.with_profile("actor", initial.profile("actor")), initial)
        self.assertIs(initial.commit(plan), plan.result)

    def test_refused_or_unissued_plans_cannot_be_committed(self):
        initial = world()
        with self.assertRaisesRegex(ValueError, "refused_plan"):
            initial.commit(initial.prepare_translation("actor", (3, 0, 0)))
        with self.assertRaisesRegex(ValueError, "stale_plan"):
            initial.commit(InteractionPlan())
        with self.assertRaises(TypeError):
            initial.commit(None)

    def test_snapshots_and_profile_inputs_are_immutable_and_old_records_are_reused(self):
        parameter_list = [["factor", 2]]
        profile = actor_profile(parameters=parameter_list)
        initial = world((body("far", (10, 10, 10)),), actor=profile)
        parameter_list[0][1] = 100
        self.assertEqual(initial.profile("actor").parameters, (("factor", 2),))
        plan = initial.prepare_translation("actor", (0, 2, 0))
        self.assertIs(plan.result.index.get("far"), initial.index.get("far"))
        with self.assertRaises(TypeError):
            initial.profiles["actor"] = DEFAULT_PROFILE
        with self.assertRaises(FrozenInstanceError):
            initial.revision = 8
        with self.assertRaises(FrozenInstanceError):
            plan.accepted = False

    def test_zero_translation_reuses_snapshot_without_effects(self):
        initial = world()
        plan = initial.prepare_translation("actor", (0, 0, 0))
        self.assertTrue(plan.accepted)
        self.assertIs(plan.result, initial)
        self.assertEqual(plan.changes, ())

    def test_validation_rejects_noncanonical_values_and_unknown_modes(self):
        for invalid in (True, "2", float("inf"), float("nan"), -1):
            with self.subTest(invalid=invalid):
                with self.assertRaises((TypeError, ValueError)):
                    Capability(True, invalid)
        for invalid in (1, None, "true"):
            with self.assertRaises(TypeError):
                InteractionProfile(can_move=invalid)
        with self.assertRaises(ValueError):
            InteractionProfile(parameters=(("x", 1), ("x", 2)))
        initial = world()
        for kwargs in ({"mode": "unknown"}, {"max_pair_tests": True}, {"max_targets": 257},
                       {"max_pair_tests": initial.index.max_pair_tests + 1}, {"effort": float("inf")},
                       {"rules": {"named/v1": 1}}, {"displacements": {"target": (1, 0, 0)}}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises((TypeError, ValueError)):
                    initial.prepare_translation("actor", (3, 0, 0), **kwargs)

    def test_profile_registry_rejects_unknown_object_identities(self):
        initial = world()
        with self.assertRaises(KeyError):
            InteractionWorld(initial.index, {"missing": DEFAULT_PROFILE})
        with self.assertRaises(KeyError):
            initial.with_profile("missing", DEFAULT_PROFILE)
        with self.assertRaises(TypeError):
            initial.with_profile("actor", {})

    def test_fixture_vectors_are_reproduced_without_graphics(self):
        data = json.loads((Path(__file__).parent / "fixtures/c02d-vectors.json").read_text())
        self.assertEqual(data["profile"], "c02d-interactions/v1")
        for vector in data["vectors"]:
            with self.subTest(vector=vector["id"]):
                index = OccupancyIndex(Bounds((-20, -20, -20), (20, 20, 20)))
                profiles = {}
                for item in vector["objects"]:
                    index = index.with_occupant(body(item["id"], item["at"], item.get("size", (1, 1, 1))))
                    values = dict(item.get("profile", {}))
                    for mode in ("displace", "replace", "penetrate"):
                        if mode in values:
                            values[mode] = Capability(**values[mode])
                    profiles[item["id"]] = InteractionProfile(**values)
                initial = InteractionWorld(index, profiles)
                operation = dict(vector["operation"])
                if "replacements" in operation:
                    operation["replacements"] = {key: tuple(body(item["id"], item["at"], item.get("size", (1, 1, 1)))
                                                           for item in items)
                                                  for key, items in operation["replacements"].items()}
                plan = initial.prepare_translation(**operation)
                expected = vector["expected"]
                self.assertEqual(plan.accepted, expected["accepted"])
                self.assertEqual(plan.reason, expected["reason"])
                actual_world = plan.result if plan.accepted else initial
                poses = {item.id: list(item.parts[0].lower) for item in actual_world.index.items()}
                self.assertEqual(poses, expected["positions"])

    def test_import_loads_no_graphics_clock_or_other_simulation_family(self):
        script = """
import sys
from noyau.interactions import InteractionWorld
loaded = {name for name in sys.modules if name.startswith('noyau.')}
assert loaded == {'noyau.occupancy', 'noyau.motion', 'noyau.interactions'}, loaded
assert 'tkinter' not in sys.modules
"""
        result = subprocess.run([sys.executable, "-B", "-S", "-c", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
