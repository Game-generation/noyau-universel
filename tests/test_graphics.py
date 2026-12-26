"""Useful whole-object placement and change-driven graphic model behaviour."""

from dataclasses import FrozenInstanceError
import math
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import graphics
from noyau.graphics import Box, Brick, Catalogue, GraphicInstance, Scene, box_brick, default_catalogue, snap


class GraphicsTests(unittest.TestCase):
    def scene(self):
        catalogue = Catalogue()
        catalogue.define(box_brick("large", (6, 3, 2)))
        catalogue.define(box_brick("small", (.5, .5, .5)))
        return Scene(catalogue)

    def test_large_whole_object_is_one_instance_one_box_and_an_analytic_footprint(self):
        scene = self.scene()
        instance = scene.place("large", id="whole", entity_id="physical-object-37")
        measure = scene.measure(instance.id)
        self.assertEqual(len(scene.instances()), 1)
        self.assertEqual(len(scene.world_boxes(instance.id)), 1)
        self.assertEqual(measure.size, (6, 3, 2))
        self.assertEqual(measure.footprint, (0, 0, 12, 6))
        self.assertEqual(measure.cell_count, 72)
        self.assertEqual(measure.bounding_volume, 36)
        self.assertEqual(instance.entity_id, "physical-object-37")
        self.assertFalse(hasattr(scene, "cells"))

    def test_envelope_contains_graphic_gaps_without_claiming_material_volume(self):
        scene = Scene()
        scene.place("opening", id="opening")
        boxes = scene.world_boxes("opening")
        self.assertEqual(len(boxes), 3)
        self.assertAlmostEqual(scene.measure("opening").bounding_volume, .24)
        visible_box_volume = sum(math.prod(box.size) for box in boxes)
        self.assertLess(visible_box_volume, scene.measure("opening").bounding_volume)

    def test_negative_and_non_aligned_footprints_intersect_cells_without_subdivision(self):
        scene = self.scene()
        scene.place("small", at=(-.25, -.25, 0), id="offset")
        self.assertEqual(scene.measure("offset").footprint, (-1, -1, 1, 1))
        self.assertEqual(scene.measure("offset").cell_count, 4)
        self.assertEqual(len(scene.world_boxes("offset")), 1)

    def test_quarter_turns_apply_after_local_scale_and_before_translation(self):
        catalogue = Catalogue()
        catalogue.define(Brick("offset", (Box((2, 1, 3), (1, 2, 3)),)))
        scene = Scene(catalogue)
        expected = (((12, 26, 42), (4, 3, 12)), ((1, 22, 42), (3, 4, 12)),
                    ((4, 11, 42), (4, 3, 12)), ((16, 14, 42), (3, 4, 12)))
        for turns, (at, size) in enumerate(expected):
            with self.subTest(turns=turns):
                obj = scene.place("offset", at=(10, 20, 30), turns=turns, scale=(2, 3, 4))
                self.assertEqual(scene.world_boxes(obj.id), (Box(size, at),))
                self.assertEqual(scene.measure(obj.id).bounding_volume, 144)

    def test_no_implicit_snap_changes_a_received_pose(self):
        scene = self.scene()
        obj = scene.place("small", at=(.13, .21, .03))
        self.assertEqual(obj.at, (.13, .21, .03))
        self.assertEqual(scene.world_boxes(obj.id)[0].at, (.13, .21, .03))
        scene.update(obj.id, at=(.17, .23, .09))
        self.assertEqual(scene.get(obj.id).at, (.17, .23, .09))

    def test_snap_is_a_separate_placement_tool_with_explicit_ties(self):
        for value, expected in ((.24, 0), (.25, .5), (-.25, 0), (-.26, -.5), (.75, 1)):
            self.assertEqual(snap(value), expected)
        self.assertEqual(snap(1.3, .25), 1.25)
        for value, step in ((math.inf, .5), (1, 0), (1, -.5), (1e308, 1e-300)):
            with self.assertRaises(ValueError):
                snap(value, step)
        with self.assertRaises(TypeError):
            snap(True)

    def test_unchanged_reads_return_the_same_derived_values_without_calculating(self):
        scene = self.scene()
        obj = scene.place("large")
        boxes, measures = scene.world_boxes(obj.id), scene.measure(obj.id)
        with patch.object(graphics, "_derive", side_effect=AssertionError("unexpected recalculation")):
            for _ in range(20):
                self.assertIs(scene.world_boxes(obj.id), boxes)
                self.assertIs(scene.measure(obj.id), measures)

    def test_one_pose_change_recalculates_only_that_instance(self):
        scene = self.scene()
        first, second = scene.place("large"), scene.place("small", at=(8, 0, 0))
        second_boxes, second_measures = scene.world_boxes(second.id), scene.measure(second.id)
        with patch.object(graphics, "_derive", wraps=graphics._derive) as derive:
            scene.update(first.id, at=(1, 2, 3))
            self.assertEqual(derive.call_count, 1)
            self.assertIs(scene.world_boxes(second.id), second_boxes)
            self.assertIs(scene.measure(second.id), second_measures)
            self.assertEqual(scene.measure(first.id).footprint, (2, 4, 14, 10))
            self.assertEqual(derive.call_count, 1)

    def test_visibility_changes_do_not_recalculate_world_geometry(self):
        scene = self.scene()
        obj = scene.place("large")
        boxes, measure, revision = scene.world_boxes(obj.id), scene.measure(obj.id), scene.revision
        with patch.object(graphics, "_derive", side_effect=AssertionError("visibility is not geometry")):
            hidden = scene.update(obj.id, visible=False)
            self.assertFalse(hidden.visible)
            self.assertEqual(scene.revision, revision + 1)
            self.assertIs(scene.world_boxes(obj.id), boxes)
            self.assertIs(scene.measure(obj.id), measure)

    def test_no_op_pose_or_definition_preserves_revision_and_identity(self):
        scene = self.scene()
        obj = scene.place("large")
        scene_revision, catalogue_revision = scene.revision, scene.catalogue.revision
        definition = scene.catalogue.get("large")
        self.assertIs(scene.update(obj.id, at=[0, 0, 0], turns=0, scale=[1, 1, 1]), obj)
        self.assertIs(scene.catalogue.define(box_brick("large", [6, 3, 2], "#7C9AAD")), definition)
        self.assertEqual((scene.revision, scene.catalogue.revision), (scene_revision, catalogue_revision))

    def test_definition_replacement_updates_only_its_consumers_when_needed(self):
        scene = self.scene()
        first, second, unrelated = scene.place("large"), scene.place("large", at=(10, 0, 0)), scene.place("small")
        preserved = scene.measure(unrelated.id)
        revision = scene.revision
        with patch.object(graphics, "_derive", wraps=graphics._derive) as derive:
            scene.catalogue.define(box_brick("large", (4, 3, 2), "#ffffff"))
            self.assertEqual(derive.call_count, 0)
            self.assertEqual(scene.measure(first.id).bounding_volume, 24)
            self.assertEqual(scene.world_boxes(second.id)[0].color, "#ffffff")
            self.assertIs(scene.measure(unrelated.id), preserved)
            self.assertEqual(derive.call_count, 2)
            scene.measure(first.id)
            self.assertEqual(derive.call_count, 2)
        self.assertEqual(scene.revision, revision)

    def test_an_unused_definition_does_not_invalidate_existing_instances(self):
        scene = self.scene()
        obj = scene.place("large")
        previous = scene.measure(obj.id)
        scene.catalogue.define(box_brick("unused", (7, 8, 9)))
        with patch.object(graphics, "_derive", side_effect=AssertionError("unrelated definition")):
            self.assertIs(scene.measure(obj.id), previous)

    def test_deletion_releases_derived_values_and_preserves_other_instances(self):
        scene = self.scene()
        first, second = scene.place("large"), scene.place("small")
        preserved = scene.measure(second.id)
        self.assertIs(scene.remove(first.id), first)
        self.assertNotIn(first.id, scene._cache)
        with self.assertRaises(KeyError):
            scene.measure(first.id)
        self.assertIs(scene.measure(second.id), preserved)
        self.assertEqual(scene.instances(), (second,))

    def test_auto_ids_avoid_manual_collisions_and_are_not_reused_after_deletion(self):
        scene = self.scene()
        scene.place("small", id="graphic-1")
        obj = scene.place("small")
        self.assertEqual(obj.id, "graphic-2")
        scene.remove(obj.id)
        self.assertEqual(scene.place("small").id, "graphic-3")
        with self.assertRaises(ValueError):
            scene.place("small", id="graphic-1")

    def test_failed_placement_or_update_does_not_publish_partial_values(self):
        scene = self.scene()
        with self.assertRaises(ValueError):
            scene.place("small", at=(1e308, 0, 0))
        self.assertEqual(scene.instances(), ())
        self.assertEqual(scene.revision, 0)
        first = scene.place("small")
        self.assertEqual(first.id, "graphic-1")
        before, revision = scene.world_boxes(first.id), scene.revision
        with self.assertRaises(ValueError):
            scene.update(first.id, at=(1e308, 0, 0))
        self.assertIs(scene.get(first.id), first)
        self.assertIs(scene.world_boxes(first.id), before)
        self.assertEqual(scene.revision, revision)

    def test_public_values_are_immutable_and_input_lists_are_copied(self):
        size, at = [1, 2, 3], [4, 5, 6]
        box = Box(size, at)
        parts = [box]
        brick = Brick("copy", parts)
        size[0], at[0] = 999, 999
        parts.clear()
        self.assertEqual((brick.parts[0].size, brick.parts[0].at), ((1, 2, 3), (4, 5, 6)))
        scene = Scene(Catalogue())
        scene.catalogue.define(brick)
        pose = [0, 0, 0]
        obj = scene.place("copy", pose)
        pose[0] = 999
        self.assertEqual(obj.at, (0, 0, 0))
        for value, field, replacement in ((box, "size", (1, 1, 1)), (brick, "parts", ()),
            (obj, "at", (3, 3, 3)), (scene.measure(obj.id), "cell_count", 0)):
            with self.assertRaises(FrozenInstanceError):
                setattr(value, field, replacement)

    def test_scene_and_catalogue_configuration_is_read_only_through_public_attributes(self):
        scene = self.scene()
        for obj, field, value in ((scene, "grid", 1), (scene, "revision", 9),
                                 (scene, "catalogue", Catalogue()), (scene.catalogue, "revision", 9)):
            with self.assertRaises(AttributeError):
                setattr(obj, field, value)

    def test_structural_limits_do_not_allocate_cells_or_advance_failed_revisions(self):
        scene = self.scene()
        with patch.object(graphics, "MAX_INSTANCES", 1):
            scene.place("large")
            with self.assertRaises(ValueError):
                scene.place("small")
            self.assertEqual(scene.revision, 1)
        catalogue = Catalogue()
        with patch.object(graphics, "MAX_BRICKS", 1):
            catalogue.define(box_brick("one", (1, 1, 1)))
            with self.assertRaises(ValueError):
                catalogue.define(box_brick("two", (1, 1, 1)))
            catalogue.define(box_brick("one", (2, 1, 1)))
            self.assertEqual(catalogue.names(), ("one",))
        with self.assertRaises(ValueError):
            Brick("many", [None] * (graphics.MAX_PARTS + 1))

    def test_invalid_nonfinite_and_nonpositive_values_have_explicit_errors(self):
        for number in (0, -1, math.nan, math.inf, -math.inf):
            with self.subTest(number=number), self.assertRaises(ValueError):
                Box((number, 1, 1))
        for number in (True, "1", object()):
            with self.subTest(number=number), self.assertRaises(TypeError):
                Box((number, 1, 1))
        for color in ("red", "#+00000", "# 00000", "#_00000"):
            with self.subTest(color=color), self.assertRaises(ValueError):
                Box((1, 1, 1), color=color)
        with self.assertRaises(TypeError):
            Box((1, 2))
        for turns in (-1, 4):
            with self.assertRaises(ValueError):
                GraphicInstance("id", "brick", turns=turns)
        with self.assertRaises(TypeError):
            GraphicInstance("id", "brick", turns=True)
        with self.assertRaises(ValueError):
            GraphicInstance("id", "brick", scale=(0, 1, 1))
        with self.assertRaises(ValueError):
            Scene(grid=0)
        with self.assertRaises(ValueError):
            Brick("", (Box((1, 1, 1)),))

    def test_missing_definitions_and_instances_do_not_appear_implicitly(self):
        scene = self.scene()
        for lookup in (lambda: scene.place("absent"), lambda: scene.get("absent"),
                       lambda: scene.remove("absent"), lambda: scene.catalogue.get("absent")):
            with self.assertRaises(KeyError):
                lookup()
        self.assertEqual(scene.revision, 0)
        self.assertEqual(scene.instances(), ())

    def test_floating_grid_boundary_and_tiny_details_keep_useful_footprints(self):
        catalogue = Catalogue()
        catalogue.define(box_brick("decimal", (.1 + .2, .3, 1)))
        catalogue.define(box_brick("tiny", (1e-12, 1e-12, 1e-12)))
        scene = Scene(catalogue, grid=.1)
        self.assertEqual(scene.measure(scene.place("decimal").id).footprint, (0, 0, 3, 3))
        self.assertEqual(scene.measure(scene.place("tiny").id).cell_count, 1)

    def test_each_default_catalogue_is_fresh_and_contains_a_small_usable_palette(self):
        first, second = default_catalogue(), default_catalogue()
        self.assertEqual(set(first.names()), {"tile", "block", "panel", "opening", "pipe", "cable", "marker"})
        first.define(box_brick("block", (9, 8, 7)))
        self.assertEqual(second.get("block").parts[0].size, (.5, .5, .5))
        self.assertEqual(len(second.get("opening").parts), 3)
        scene = Scene()
        self.assertEqual(scene.grid, .5)
        self.assertEqual(len(scene.instances()), 0)

    def test_import_needs_no_physics_time_renderer_or_external_dependency(self):
        code = '''
import sys
from noyau.graphics import Catalogue, Scene, box_brick
catalogue = Catalogue()
catalogue.define(box_brick("large", (6, 3, 2)))
scene = Scene(catalogue)
placed = scene.place("large")
assert scene.measure(placed.id).cell_count == 72
assert {name for name in sys.modules if name.startswith("noyau.")} == {"noyau.graphics"}
assert "tkinter" not in sys.modules and "PIL" not in sys.modules
'''
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
