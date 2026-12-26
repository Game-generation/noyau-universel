"""Checked graphics placement: atomic refusals and explicit occupation meaning."""

import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau.graphics import Scene, box_brick
from noyau.graphics_placement import GraphicPlacement, StalePlacementError
from noyau.graphics_view import RenderCache, Viewport
from noyau.occupancy import Bounds, OccupancyIndex, Occupant, OverlapPolicy


class GraphicPlacementTests(unittest.TestCase):
    def scene(self, *, grid=.5):
        scene = Scene(grid=grid)
        scene.catalogue.define(box_brick("large", (6, 3, 2)))
        return scene

    def controller(self, scene=None, **options):
        return GraphicPlacement(self.scene() if scene is None else scene,
                                OccupancyIndex(Bounds((-8, -8, -4), (24, 24, 16)),
                                               tolerance=1e-9, **options))

    def snapshot(self, placement):
        return (placement.scene.instances(), placement.scene.revision, placement.index,
                placement.scene._next_id, placement._next_id,
                tuple(placement.scene._cache.items()))

    def unchanged(self, placement, before):
        self.assertEqual(self.snapshot(placement), before)
        self.assertIs(placement.index, before[2])

    def test_preview_uses_the_future_pose_without_mutating_scene_or_caches(self):
        scene = self.scene()
        scene.place("block", id="old")
        before = (scene.instances(), scene.revision, scene._next_id, tuple(scene._cache.items()))
        boxes = scene.preview_boxes("large", (5, 6, 0), turns=1, scale=(1, 2, 1))
        self.assertEqual((scene.instances(), scene.revision, scene._next_id, tuple(scene._cache.items())), before)
        item = scene.place("large", (5, 6, 0), turns=1, scale=(1, 2, 1))
        self.assertEqual(boxes, scene.world_boxes(item.id))
        with self.assertRaises(ValueError):
            scene.preview_boxes("large", scale=(0, 1, 1))

    def test_large_object_has_one_occupation_and_one_shape(self):
        placement = self.controller()
        result = placement.place("large", id="whole")
        self.assertTrue(result.accepted)
        self.assertTrue(result.decision.allowed)
        self.assertEqual(len(placement.scene.instances()), 1)
        self.assertEqual(len(placement.index.get("whole").parts), 1)
        self.assertEqual(placement.scene.measure("whole").cell_count, 72)

    def test_rejected_placement_preserves_ids_revisions_and_caches(self):
        placement = self.controller()
        placement.place("large", id="whole")
        before = self.snapshot(placement)
        result = placement.place("block", (1, 1, 0))
        self.assertFalse(result.accepted)
        self.assertIsNone(result.instance)
        self.assertEqual(result.decision.conflicts, ("whole",))
        self.unchanged(placement, before)
        accepted = placement.place("block", (7, 0, 0))
        self.assertEqual(accepted.instance.id, "placement-1")

    def test_rejected_move_keeps_the_old_pose_and_derived_objects(self):
        placement = self.controller()
        placement.place("large", id="whole")
        placement.place("block", (7, 0, 0), id="moving")
        original = placement.scene.get("moving")
        measure = placement.scene.measure("moving")
        boxes = placement.scene.world_boxes("moving")
        before = self.snapshot(placement)
        result = placement.update("moving", at=(1, 1, 0))
        self.assertFalse(result.accepted)
        self.assertIs(result.instance, original)
        self.unchanged(placement, before)
        self.assertIs(placement.scene.measure("moving"), measure)
        self.assertIs(placement.scene.world_boxes("moving"), boxes)

    def test_rejected_rotation_preserves_both_representations(self):
        placement = self.controller()
        placement.place("large", (6, 5.5, 0), id="rotating")
        placement.place("block", (4, 8, 0), id="blocker")
        before = self.snapshot(placement)
        result = placement.update("rotating", turns=1)
        self.assertFalse(result.accepted)
        self.assertEqual(result.decision.conflicts, ("blocker",))
        self.unchanged(placement, before)
        placement.remove("blocker")
        self.assertTrue(placement.update("rotating", turns=1).accepted)

    def test_known_region_is_not_overridden_by_allowing_overlap(self):
        placement = self.controller()
        for policy in (OverlapPolicy(), OverlapPolicy(allow_all=True)):
            before = self.snapshot(placement)
            result = placement.place("block", (30, 0, 0), policy=policy)
            self.assertFalse(result.accepted)
            self.assertEqual(result.decision.reason, "unknown_region")
            self.assertFalse(result.decision.overlap.known)
            self.unchanged(placement, before)

    def test_budget_exhaustion_cannot_publish_even_when_overlap_is_allowed(self):
        placement = self.controller(max_pair_tests=1)
        placement.place("block", id="a")
        placement.place("block", (.75, 0, 0), id="b")
        before = self.snapshot(placement)
        result = placement.place("large", policy=OverlapPolicy(allow_all=True))
        self.assertFalse(result.accepted)
        self.assertEqual(result.decision.reason, "budget_exhausted")
        self.unchanged(placement, before)

    def test_capacity_failure_happens_before_scene_publication(self):
        placement = self.controller(max_items=1)
        placement.place("block", id="one")
        before = self.snapshot(placement)
        with self.assertRaises(ValueError):
            placement.place("block", (4, 0, 0))
        self.unchanged(placement, before)

    def test_failed_scene_admission_does_not_publish_prepared_index(self):
        placement = self.controller()
        before = self.snapshot(placement)
        with patch.object(Scene, "place", side_effect=ValueError("scene admission")):
            with self.assertRaises(ValueError):
                placement.place("block", (1, 0, 0))
        self.unchanged(placement, before)
        placement.place("block", id="existing")
        before = self.snapshot(placement)
        with patch.object(Scene, "update", side_effect=ValueError("scene admission")):
            with self.assertRaises(ValueError):
                placement.update("existing", at=(2, 0, 0))
        self.unchanged(placement, before)

    def test_removal_releases_the_occupation(self):
        placement = self.controller()
        placement.place("large", id="whole")
        self.assertFalse(placement.place("block", (1, 1, 0)).accepted)
        removed = placement.remove("whole")
        self.assertEqual(removed.id, "whole")
        with self.assertRaises(KeyError):
            placement.index.get("whole")
        self.assertTrue(placement.place("block", (1, 1, 0)).accepted)

    def test_hidden_instances_remain_occupied(self):
        placement = self.controller()
        placement.place("large", id="whole")
        index = placement.index
        result = placement.update("whole", visible=False)
        self.assertTrue(result.accepted)
        self.assertIsNone(result.decision)
        self.assertIs(placement.index, index)
        self.assertFalse(placement.place("block", (1, 1, 0)).accepted)

    def test_camera_and_cut_do_not_change_occupation(self):
        placement = self.controller()
        placement.place("large", id="whole")
        before = self.snapshot(placement)
        cache = RenderCache()
        cache.update(placement.scene, Viewport(cut_height=1))
        cache.update(placement.scene, Viewport(cut_height=-1, scale=70))
        self.unchanged(placement, before)
        self.assertFalse(placement.place("block", (1, 1, 0)).accepted)

    def test_colour_edit_requires_sync_but_retains_geometric_index(self):
        placement = self.controller()
        placement.place("large", id="whole")
        index = placement.index
        original = index.get("whole")
        placement.scene.catalogue.define(box_brick("large", (6, 3, 2), color="#ffcc00"))
        with self.assertRaises(StalePlacementError):
            _ = placement.index
        with self.assertRaises(StalePlacementError):
            placement.place("block", (1, 1, 0))
        with patch.object(Scene, "preview_boxes", side_effect=AssertionError("Colour must not change occupation")):
            self.assertFalse(placement.synchronize())
        self.assertIs(placement.index, index)
        self.assertIs(placement.index.get("whole"), original)
        self.assertFalse(placement.place("block", (1, 1, 0)).accepted)

    def test_external_visibility_changes_require_sync_and_never_clear_space(self):
        placement = self.controller()
        placement.place("large", id="whole")
        index = placement.index
        placement.scene.update("whole", visible=False)
        with self.assertRaises(StalePlacementError):
            placement.update("whole", at=(4, 0, 0))
        self.assertFalse(placement.synchronize())
        self.assertIs(placement.index, index)
        self.assertFalse(placement.place("block", (1, 1, 0)).accepted)

    def test_external_pose_and_definition_changes_are_adopted_explicitly(self):
        placement = self.controller()
        placement.place("block", id="changed")
        placement.place("panel", (8, 0, 0), id="other")
        other = placement.index.get("other")
        placement.scene.update("changed", at=(3, 0, 0))
        with self.assertRaises(StalePlacementError):
            _ = placement.index
        original = Scene.preview_boxes
        calls = []
        def preview(scene, brick, *args, **kwargs):
            calls.append(brick)
            return original(scene, brick, *args, **kwargs)
        with patch.object(Scene, "preview_boxes", autospec=True, side_effect=preview):
            self.assertTrue(placement.synchronize())
        self.assertEqual(calls, ["block"])
        self.assertIs(placement.index.get("other"), other)
        self.assertFalse(placement.place("block", (3, 0, 0)).accepted)
        placement.scene.catalogue.define(box_brick("block", (2, .5, .5)))
        self.assertTrue(placement.synchronize())
        self.assertFalse(placement.place("block", (4, 0, 0)).accepted)

    def test_failed_synchronization_keeps_old_snapshot_and_remains_stale(self):
        placement = self.controller()
        placement.place("block", id="one")
        old = placement.index
        placement.scene.update("one", at=(100, 0, 0))
        with self.assertRaises(ValueError):
            placement.synchronize()
        self.assertIs(placement._index, old)
        with self.assertRaises(StalePlacementError):
            _ = placement.index
        placement.scene.update("one", at=(0, 0, 0))
        self.assertFalse(placement.synchronize())
        self.assertIs(placement.index, old)

    def test_noop_does_not_scan_or_recalculate(self):
        placement = self.controller()
        placement.place("block", id="one")
        before = self.snapshot(placement)
        with patch.object(Scene, "instances", side_effect=AssertionError("No scene scan")), \
             patch.object(Scene, "preview_boxes", side_effect=AssertionError("No geometry work")):
            self.assertIs(placement.index, before[2])
            self.assertFalse(placement.synchronize())
            result = placement.update("one", at=(0, 0, 0), visible=True)
            self.assertTrue(result.accepted)
            self.assertIsNone(result.decision)
        self.unchanged(placement, before)

    def test_local_edit_reuses_other_occupations_and_scene_measurements(self):
        placement = self.controller()
        placement.place("block", id="one")
        placement.place("panel", (8, 0, 0), id="other")
        old = placement.index.get("other")
        measure = placement.scene.measure("other")
        with patch.object(Scene, "instances", side_effect=AssertionError("No scene scan for adapter edit")):
            self.assertTrue(placement.update("one", at=(1, 0, 0)).accepted)
        self.assertIs(placement.index.get("other"), old)
        self.assertIs(placement.scene.measure("other"), measure)

    def test_grid_size_does_not_change_occupation_decisions(self):
        records = []
        for grid in (.5, 1):
            placement = self.controller(self.scene(grid=grid))
            placement.place("large", at=(.25, .25, 0), id="whole")
            cases = [placement.place("block", at=at, id=f"probe-{i}")
                     for i, at in enumerate(((1, 1, 0), (6.25, .25, 0), (-1, 0, 0), (23.9, 0, 0)))]
            records.append([(r.accepted, r.decision.reason, r.decision.conflicts) for r in cases])
        self.assertEqual(records[0], records[1])

    def test_graphic_opening_keeps_its_hole_in_this_explicit_profile(self):
        scene = self.scene()
        scene.catalogue.define(box_brick("fine", (.2, .05, .5)))
        placement = self.controller(scene)
        placement.place("opening", id="opening")
        self.assertTrue(placement.place("fine", at=(.3, .02, .1), id="inside").accepted)
        result = placement.update("inside", at=(.05, .02, .1))
        self.assertFalse(result.accepted)
        self.assertEqual(result.decision.conflicts, ("opening",))

    def test_category_policy_is_explicit_and_mapping_is_copied(self):
        scene = self.scene()
        categories = {"large": "support", "block": "fitting"}
        placement = GraphicPlacement(scene, OccupancyIndex(Bounds((-8, -8, -4), (24, 24, 16))),
                                     categories=categories, policy=OverlapPolicy(allowed_pairs=(("fitting", "support"),)))
        categories["block"] = "support"
        placement.place("large", id="whole")
        result = placement.place("block", (1, 1, 0), id="fit")
        self.assertTrue(result.accepted)
        self.assertEqual(placement.index.get("fit").category, "fitting")
        self.assertFalse(placement.place("block", (1, 1, 0)).accepted)
        with self.assertRaises(TypeError):
            placement.categories["block"] = "anything"

    def test_noop_or_visibility_does_not_rejudge_existing_overlap(self):
        placement = self.controller()
        placement.place("large", id="whole")
        placement.place("block", (1, 1, 0), id="inside", policy=OverlapPolicy(allow_all=True))
        index = placement.index
        self.assertTrue(placement.update("inside").accepted)
        self.assertTrue(placement.update("inside", visible=False).accepted)
        self.assertIs(placement.index, index)

    def test_independent_obstacles_are_preserved_and_ids_do_not_collide(self):
        scene = self.scene()
        index = OccupancyIndex(Bounds((-8, -8, -4), (24, 24, 16)), frame="room")
        obstacle = Occupant("hidden-obstacle", (Bounds.from_size((2, 2, 2)),), frame="room")
        placement = GraphicPlacement(scene, index.with_occupant(obstacle))
        self.assertFalse(placement.place("block", (1, 1, 0)).accepted)
        before = self.snapshot(placement)
        with self.assertRaises(ValueError):
            placement.place("block", (4, 0, 0), id="hidden-obstacle")
        with self.assertRaises(KeyError):
            placement.remove("hidden-obstacle")
        self.unchanged(placement, before)
        accepted = placement.place("block", (4, 0, 0), id="graphic")
        self.assertTrue(accepted.accepted)
        self.assertEqual(placement.index.get("graphic").frame, "room")
        self.assertIs(placement.index.get("hidden-obstacle"), obstacle)

    def test_invalid_inputs_fail_without_publishing(self):
        placement = self.controller()
        placement.place("block", id="one")
        for action in (lambda: placement.place("block", scale=(0, 1, 1)),
                       lambda: placement.place("block", id="one"),
                       lambda: placement.place("absent"),
                       lambda: placement.update("one", visible="false"),
                       lambda: placement.update("one", policy=False),
                       lambda: placement.update("one", at=(float("nan"), 0, 0))):
            before = self.snapshot(placement)
            with self.assertRaises((ValueError, TypeError, KeyError)):
                action()
            self.unchanged(placement, before)

    def test_adapter_import_does_not_load_tk_rendering_or_other_families(self):
        code = '''
import sys
from noyau.graphics import Scene
from noyau.occupancy import Bounds, OccupancyIndex
from noyau.graphics_placement import GraphicPlacement
p=GraphicPlacement(Scene(),OccupancyIndex(Bounds((-8,-8,-4),(24,24,16))))
assert p.place('block').accepted
assert 'tkinter' not in sys.modules
assert {m for m in sys.modules if m.startswith('noyau.')} <= {'noyau.graphics','noyau.occupancy','noyau.graphics_placement'}
'''
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
