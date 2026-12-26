"""Prepared whole-object interactions and their optional graphic projection."""

from dataclasses import replace
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau.graphics import GraphicInstance, Scene, ScenePatch, box_brick
from noyau.graphics_interactions import GraphicInteractionPlan, GraphicInteractions
from noyau.graphics_placement import GraphicPlacement, PlacementBatch, StalePlacementError
from noyau.graphics_view import RenderCache, Viewport
from noyau.interactions import Capability, InteractionProfile, RuleDecision
from noyau.occupancy import Bounds, OccupancyIndex, Occupant, OverlapPolicy


class GraphicInteractionTests(unittest.TestCase):
    def controller(self, *, index=None, scene=None, policy=OverlapPolicy()):
        if scene is None:
            scene = Scene()
            scene.place("block", id="actor")
            scene.place("block", at=(1, 0, 0), id="target")
        if index is None:
            index = OccupancyIndex(Bounds((-10, -10, -10), (20, 20, 20)))
        placement = GraphicPlacement(scene, index, policy=policy)
        profiles = {"actor": InteractionProfile(can_displace=True, can_replace=True, can_penetrate=True)}
        if any(item.id == "target" for item in index.items()) or any(item.id == "target" for item in scene.instances()):
            profiles["target"] = self.target_profile()
        return GraphicInteractions(placement, profiles)

    def target_profile(self, **changes):
        return replace(InteractionProfile(displace=Capability(True, 2),
                                          replace=Capability(True, 2),
                                          penetrate=Capability(True, 2)), **changes)

    def state(self, controller):
        scene, placement = controller.scene, controller.placement
        return (scene.instances(), scene.revision, tuple(scene._cache.items()), scene._next_id,
                placement._index, placement._next_id, controller._world, controller._stamp)

    def unchanged(self, controller, before):
        self.assertEqual(self.state(controller), before)
        self.assertIs(controller.placement._index, before[4])
        self.assertIs(controller._world, before[6])

    def test_preparation_does_not_change_any_representation_then_batch_is_published_once(self):
        controller = self.controller()
        before = self.state(controller)
        plan = controller.prepare_translation("actor", (1, 0, 0), mode="displace", effort=2)
        self.assertTrue(plan.accepted)
        self.unchanged(controller, before)
        world = controller.commit(plan)
        self.assertIs(world, controller.world)
        self.assertEqual(controller.scene.revision, before[1] + 1)
        self.assertEqual(controller.scene.get("actor").at, (1, 0, 0))
        self.assertEqual(controller.scene.get("target").at, (2, 0, 0))
        self.assertEqual(controller.world.index.get("target").parts[0].lower, (2, 0, 0))
        self.assertEqual(controller.scene._next_id, before[3])

    def test_failure_after_second_effect_preserves_all_objects(self):
        controller = self.controller()
        controller.placement.place("block", at=(2, 0, 0), id="secondary")
        controller.synchronize()
        before = self.state(controller)
        result = controller.translate("actor", (1, 0, 0), mode="displace", effort=2)
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "secondary_contact")
        self.unchanged(controller, before)

    def test_threshold_refusal_and_disabled_actor_or_target_have_no_effect(self):
        for variant in ("threshold", "actor", "target"):
            with self.subTest(variant=variant):
                controller = self.controller()
                if variant == "actor":
                    controller.set_profile("actor", replace(controller.profile("actor"), can_displace=False))
                if variant == "target":
                    controller.set_profile("target", self.target_profile(displace=Capability(False, 0)))
                before = self.state(controller)
                result = controller.translate("actor", (1, 0, 0), mode="displace", effort=1 if variant == "threshold" else 100)
                self.assertFalse(result.accepted)
                self.unchanged(controller, before)

    def test_crossed_thin_wall_is_detected_with_a_free_destination(self):
        scene = Scene()
        scene.catalogue.define(box_brick("thin", (.01, 1, 1)))
        scene.place("block", id="actor")
        scene.place("thin", at=(2, 0, 0), id="wall")
        controller = self.controller(scene=scene)
        before = self.state(controller)
        self.assertTrue(controller.placement.index.check(Occupant("actor", (Bounds.from_size((.5, .5, .5), at=(4, 0, 0)),))).allowed)
        result = controller.translate("actor", (4, 0, 0))
        self.assertFalse(result.accepted)
        self.assertEqual(tuple(contact.id for contact in result.motion.contacts), ("wall",))
        self.unchanged(controller, before)

    def test_penetration_keeps_both_objects_and_does_not_allow_a_third_target(self):
        controller = self.controller()
        controller.placement.place("block", at=(3, 0, 0), id="other")
        controller.synchronize()
        result = controller.translate("actor", (1, 0, 0), mode="penetrate", effort=2)
        self.assertTrue(result.accepted)
        self.assertEqual(controller.scene.get("target").at, (1, 0, 0))
        self.assertEqual(set(item.id for item in controller.world.index.items()), {"actor", "target", "other"})
        before = self.state(controller)
        result = controller.translate("actor", (3, 0, 0), mode="penetrate", effort=100)
        self.assertFalse(result.accepted)
        self.unchanged(controller, before)

    def test_explicit_replacement_can_keep_identity_and_change_brick(self):
        controller = self.controller()
        replacement = GraphicInstance("target", "marker", (1, 2, 0), entity_id="changed-state")
        result = controller.translate("actor", (2, 0, 0), mode="replace", effort=2,
                                      replacements={"target": (replacement,)})
        self.assertTrue(result.accepted)
        self.assertEqual(controller.scene.get("target"), replacement)
        self.assertEqual(controller.world.profile("target"), self.target_profile())
        self.assertEqual(len(controller.scene.instances()), 2)
        self.assertIn("target", {change.source_id for change in result.changes})

    def test_replacement_new_ids_preserves_provenance_and_uses_explicit_profiles(self):
        controller = self.controller()
        parts = (GraphicInstance("piece-1", "block", (1, 2, 0)),
                 GraphicInstance("piece-2", "block", (2, 2, 0)))
        supplied = InteractionProfile(can_move=False)
        result = controller.translate("actor", (2, 0, 0), mode="replace", effort=2,
                                      replacements={"target": parts}, replacement_profiles={"piece-1": supplied})
        self.assertTrue(result.accepted)
        self.assertEqual({item.id for item in controller.scene.instances()}, {"actor", "piece-1", "piece-2"})
        self.assertEqual(controller.profile("piece-1"), supplied)
        self.assertEqual(controller.profile("piece-2"), InteractionProfile())
        with self.assertRaises(KeyError):
            controller.profile("target")
        self.assertEqual({c.source_id for c in result.changes if c.role == "replace"}, {"target"})

    def test_missing_replacement_cannot_destroy_target(self):
        controller = self.controller()
        before = self.state(controller)
        result = controller.translate("actor", (2, 0, 0), mode="replace", effort=2)
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "replacement_required")
        self.unchanged(controller, before)

    def test_invalid_second_graphic_replacement_does_not_publish_first(self):
        controller = self.controller()
        before = self.state(controller)
        with self.assertRaises(KeyError):
            controller.translate("actor", (2, 0, 0), mode="replace", effort=2,
                                 replacements={"target": (GraphicInstance("valid", "block", (1, 2, 0)),
                                                           GraphicInstance("invalid", "missing", (2, 2, 0)))})
        self.unchanged(controller, before)

    def test_scene_admission_failure_preserves_prepared_occupation(self):
        controller = self.controller()
        before = self.state(controller)
        with patch.object(Scene, "prepare_patch", side_effect=ValueError("graphic admission")):
            with self.assertRaises(ValueError):
                controller.translate("actor", (1, 0, 0), mode="displace", effort=2)
        self.unchanged(controller, before)

    def test_profile_edit_invalidates_prepared_plan_without_geometry_work(self):
        controller = self.controller()
        plan = controller.prepare_translation("actor", (1, 0, 0), mode="displace", effort=2)
        index = controller.world.index
        with patch.object(Scene, "preview_boxes", side_effect=AssertionError("No geometry work")):
            controller.set_profile("target", self.target_profile(displace=Capability(True, 3)))
        self.assertIs(controller.world.index, index)
        before = self.state(controller)
        with self.assertRaises(ValueError):
            controller.commit(plan)
        self.unchanged(controller, before)

    def test_external_pose_or_catalogue_edit_invalidates_prepared_plan(self):
        for edit in ("pose", "colour"):
            with self.subTest(edit=edit):
                controller = self.controller()
                plan = controller.prepare_translation("actor", (1, 0, 0), mode="displace", effort=2)
                if edit == "pose":
                    controller.scene.update("target", at=(4, 0, 0))
                else:
                    controller.scene.catalogue.define(box_brick("block", (.5, .5, .5), color="#ffcc00"))
                with self.assertRaises(StalePlacementError):
                    controller.commit(plan)
                controller.synchronize()
                before = self.state(controller)
                with self.assertRaises((ValueError, StalePlacementError)):
                    controller.commit(plan)
                self.unchanged(controller, before)

    def test_ordinary_placement_requires_explicit_synchronization(self):
        controller = self.controller()
        controller.placement.place("block", at=(5, 0, 0), id="added")
        with self.assertRaises(StalePlacementError):
            controller.translate("actor", (0, 1, 0))
        self.assertTrue(controller.synchronize())
        self.assertEqual(controller.profile("added"), InteractionProfile())
        self.assertEqual(controller.profile("target"), self.target_profile())
        self.assertTrue(controller.translate("actor", (0, 1, 0)).accepted)
        with patch.object(Scene, "instances", side_effect=AssertionError("No unchanged scan")):
            self.assertFalse(controller.synchronize())

    def test_independent_obstacle_can_move_without_becoming_a_graphic_object(self):
        scene = Scene()
        scene.place("block", id="actor")
        index = OccupancyIndex(Bounds((-10, -10, -10), (20, 20, 20)))
        index = index.with_occupant(Occupant("target", (Bounds.from_size((.5, .5, .5), at=(1, 0, 0)),)))
        controller = self.controller(scene=scene, index=index)
        self.assertTrue(controller.translate("actor", (1, 0, 0), mode="displace", effort=2).accepted)
        self.assertEqual(len(controller.scene.instances()), 1)
        self.assertEqual(controller.world.index.get("target").parts[0].lower, (2, 0, 0))

    def test_unrepresentable_graphic_translation_is_rejected_without_epsilon(self):
        scene = Scene()
        scene.place("block", at=(.2, 0, 0), id="actor")
        controller = self.controller(scene=scene)
        before = self.state(controller)
        with self.assertRaisesRegex(ValueError, "graphic_translation_unrepresentable"):
            controller.translate("actor", (.1, 0, 0))
        self.unchanged(controller, before)

    def test_rule_failure_and_reentrancy_do_not_publish_any_interaction(self):
        for provider in (lambda context: (_ for _ in ()).throw(RuntimeError("rule failure")),
                         lambda context: True):
            controller = self.controller()
            controller.set_profile("target", self.target_profile(displace=Capability(True, 0, "custom/v1")))
            before = self.state(controller)
            with self.assertRaises((TypeError, RuntimeError)):
                controller.translate("actor", (1, 0, 0), mode="displace", rules={"custom/v1": provider})
            self.unchanged(controller, before)
        def reenter(context):
            controller.set_profile("actor", InteractionProfile())
            return RuleDecision(True, "allowed")
        with self.assertRaisesRegex(RuntimeError, "reentrant"):
            controller.translate("actor", (1, 0, 0), mode="displace", rules={"custom/v1": reenter})
        self.unchanged(controller, before)

    def test_external_callback_side_effect_is_detected_not_silently_overwritten(self):
        controller = self.controller()
        controller.set_profile("target", self.target_profile(displace=Capability(True, 0, "custom/v1")))
        index = controller.world.index
        def provider(context):
            controller.scene.catalogue.define(box_brick("block", (.5, .5, .5), color="#ffcc00"))
            return RuleDecision(True, "allowed")
        with self.assertRaises(StalePlacementError):
            controller.translate("actor", (1, 0, 0), mode="displace", rules={"custom/v1": provider})
        self.assertIs(controller.placement._index, index)
        self.assertEqual(controller.scene.get("actor").at, (0, 0, 0))
        self.assertEqual(controller.scene.get("target").at, (1, 0, 0))
        self.assertEqual(controller.scene.catalogue.get("block").parts[0].color, "#ffcc00")
        controller.synchronize()
        self.assertIs(controller.world.index, index)

    def test_global_overlap_policy_does_not_enable_object_interactions(self):
        controller = self.controller(policy=OverlapPolicy(allow_all=True))
        before = self.state(controller)
        result = controller.translate("actor", (1, 0, 0))
        self.assertFalse(result.accepted)
        self.unchanged(controller, before)

    def test_unknown_region_and_budget_refuse_without_effect(self):
        for delta, budget in (((100, 0, 0), None), ((1, 0, 0), 0)):
            controller = self.controller()
            before = self.state(controller)
            result = controller.translate("actor", delta, mode="penetrate", effort=100, max_pair_tests=budget)
            self.assertFalse(result.accepted)
            self.assertIn(result.reason, ("unknown_region", "budget_exhausted"))
            self.unchanged(controller, before)

    def test_explicit_displacement_uses_target_delta_and_keeps_other_caches(self):
        controller = self.controller()
        controller.placement.place("panel", at=(8, 8, 0), id="other")
        controller.synchronize()
        original = controller.world.index.get("other")
        measures = controller.scene.measure("other")
        boxes = controller.scene.world_boxes("other")
        result = controller.translate("actor", (2, 0, 0), mode="displace", effort=2,
                                      displacements={"target": (3, 0, 0)})
        self.assertTrue(result.accepted)
        self.assertEqual(controller.scene.get("target").at, (4, 0, 0))
        self.assertIs(controller.world.index.get("other"), original)
        self.assertIs(controller.scene.measure("other"), measures)
        self.assertIs(controller.scene.world_boxes("other"), boxes)

    def test_camera_and_cut_do_not_change_interaction_profiles_or_geometry(self):
        controller = self.controller()
        before = self.state(controller)
        cache = RenderCache()
        cache.update(controller.scene, Viewport(cut_height=.2))
        cache.update(controller.scene, Viewport(scale=60, cut_height=-1))
        self.unchanged(controller, before)

    def test_unchanged_translation_reuses_world_without_preparing_graphic_patch(self):
        controller = self.controller()
        before = self.state(controller)
        with patch.object(Scene, "prepare_patch", side_effect=AssertionError("No patch for an unchanged result")):
            self.assertTrue(controller.translate("actor", (0, 0, 0)).accepted)
        self.unchanged(controller, before)

    def test_non_emitted_plan_values_are_rejected_without_state_change(self):
        controller = self.controller()
        before = self.state(controller)
        for operation, value in ((controller.commit, GraphicInteractionPlan()),
                                 (controller.placement.commit_batch, PlacementBatch()),
                                 (controller.scene.commit_patch, ScenePatch())):
            with self.assertRaises(ValueError):
                operation(value)
            self.unchanged(controller, before)

    def test_graphic_adapter_does_not_import_window_or_clock(self):
        code = "import sys; import noyau.graphics_interactions; assert 'tkinter' not in sys.modules; assert 'noyau.temporal' not in sys.modules; assert 'noyau.graphics_view' not in sys.modules"
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class PreparedSceneTests(unittest.TestCase):
    def snapshot(self, scene):
        return scene.instances(), scene.revision, tuple(scene._cache.items()), scene._next_id

    def test_patch_failure_on_later_item_has_no_partial_effect(self):
        scene = Scene()
        scene.place("block", id="old")
        before = self.snapshot(scene)
        with self.assertRaises(KeyError):
            scene.prepare_patch(upserts=(GraphicInstance("new", "block", (1, 0, 0)),
                                         GraphicInstance("bad", "missing")), removals=("old",))
        self.assertEqual(self.snapshot(scene), before)

    def test_patch_publishes_all_items_with_one_revision_and_keeps_unchanged_cache(self):
        scene = Scene()
        scene.place("block", id="a")
        scene.place("panel", (8, 0, 0), id="other")
        cached = scene.world_boxes("other")
        before = self.snapshot(scene)
        prepared = scene.prepare_patch(upserts=(GraphicInstance("a", "block", (1, 0, 0)),
                                                GraphicInstance("b", "block", (2, 0, 0))))
        self.assertEqual(self.snapshot(scene), before)
        self.assertTrue(scene.commit_patch(prepared))
        self.assertEqual(scene.revision, before[1] + 1)
        self.assertIs(scene.world_boxes("other"), cached)
        self.assertEqual(scene._next_id, before[3])

    def test_patch_is_stale_after_catalogue_change(self):
        scene = Scene()
        scene.place("block", id="a")
        prepared = scene.prepare_patch(upserts=(GraphicInstance("a", "block", (1, 0, 0)),))
        scene.catalogue.define(box_brick("block", (.5, .5, .5), color="#00ff00"))
        before = self.snapshot(scene)
        with self.assertRaises(RuntimeError):
            scene.commit_patch(prepared)
        self.assertEqual(self.snapshot(scene), before)

    def test_mismatched_scene_index_patch_is_rejected(self):
        scene = Scene()
        scene.place("block", id="a")
        placement = GraphicPlacement(scene, OccupancyIndex(Bounds((-10, -10, -10), (10, 10, 10))))
        before = self.snapshot(scene)
        with self.assertRaisesRegex(ValueError, "graphic_translation_unrepresentable"):
            placement.prepare_batch(placement.index, upserts=(GraphicInstance("a", "block", (1, 0, 0)),))
        self.assertEqual(self.snapshot(scene), before)


if __name__ == "__main__":
    unittest.main()
