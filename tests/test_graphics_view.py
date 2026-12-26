"""Practical presentation tests: retained drawing, visible picking and autonomy."""

from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from noyau.graphics import Scene, box_brick
from noyau.graphics_view import CanvasRenderer, RenderCache, Viewport


class FakeCanvas:
    def __init__(self):
        self.calls = []
        self.items = {}
        self.next_id = 1
        self.order = []

    def configure(self, **kw):
        self.calls.append(("configure", kw))

    def create_polygon(self, *points, **kw):
        identity = self.next_id
        self.next_id += 1
        self.items[identity] = {"points": points, **kw}
        self.order.append(identity)
        self.calls.append(("create", identity))
        return identity

    def coords(self, identity, *points):
        self.items[identity]["points"] = points
        self.calls.append(("coords", identity))

    def itemconfigure(self, identity, **kw):
        self.items[identity].update(kw)
        self.calls.append(("style", identity))

    def delete(self, identity):
        if identity == "all":
            raise AssertionError("A retained renderer must not clear the whole canvas")
        del self.items[identity]
        self.order.remove(identity)
        self.calls.append(("delete", identity))

    def tag_raise(self, identity):
        self.order.remove(identity)
        self.order.append(identity)
        self.calls.append(("raise", identity))


class GraphicsViewTests(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.view = Viewport(width=900, height=650, scale=40, origin=(400, 180))

    def block(self, identity="one", at=(0, 0, 0)):
        return self.scene.place("block", id=identity, at=at)

    def test_projection_and_ground_plane_inverse_are_practical_float_operations(self):
        self.assertEqual(self.view.project((2, 1, 3)), (440, 120))
        self.assertEqual(self.view.ground_point(440, 120, 3), (2, 1, 3))
        for point in ((-.3, 2.7, .1), (12, -4, 0)):
            x, y = self.view.project(point)
            restored = self.view.ground_point(x, y, point[2])
            for expected, actual in zip(point, restored):
                self.assertAlmostEqual(expected, actual)

    def test_viewport_rejects_nonfinite_values_and_invalid_shape(self):
        for kwargs in ({"scale": 0}, {"scale": float("nan")}, {"origin": (0, float("inf"))},
                       {"cut_height": float("nan")}, {"width": True}, {"height": 0},
                       {"origin": (1,)}, {"background": "red"}, {"background": "#12gh56"},
                       {"background": "#+00000"}, {"background": "# 00000"}, {"scale": 10 ** 400}):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, TypeError)):
                Viewport(**kwargs)
        with self.assertRaises(ValueError):
            self.view.project((1e308, -1e308, 0))
        with self.assertRaises(ValueError):
            Viewport(scale=.01).ground_point(1e308, 1e308)

    def test_large_brick_has_three_faces_without_cell_subdivision(self):
        self.scene.catalogue.define(box_brick("large", (6, 3, 2)))
        self.scene.place("large", id="whole")
        cache = RenderCache()
        result = cache.update(self.scene, self.view)
        self.assertEqual((result.projected_instances, result.polygons), (1, 3))
        self.assertEqual(self.scene.measure("whole").cell_count, 72)
        self.assertEqual(len(self.scene.instances()), 1)
        self.assertEqual({face.instance_id for face in result.faces}, {"whole"})

    def test_unchanged_view_does_not_scan_reproject_or_issue_draw_calls(self):
        self.block()
        canvas = FakeCanvas()
        renderer = CanvasRenderer(canvas)
        renderer.update(self.scene, self.view)
        faces = renderer.cache.faces
        canvas.calls.clear()
        with patch.object(Scene, "instances", side_effect=AssertionError("Unexpected scene scan")), \
             patch.object(Scene, "world_boxes", side_effect=AssertionError("Unexpected geometry calculation")):
            stats = renderer.update(self.scene, self.view)
        self.assertEqual((stats.projected_instances, stats.draw_calls), (0, 0))
        self.assertIs(renderer.cache.faces, faces)
        self.assertEqual(canvas.calls, [])

    def test_one_changed_instance_preserves_other_projected_faces_and_canvas_items(self):
        self.block("one")
        self.block("two", (2, 0, 0))
        canvas = FakeCanvas()
        renderer = CanvasRenderer(canvas)
        renderer.update(self.scene, self.view)
        old_faces = tuple(face for face in renderer.cache.faces if face.instance_id == "two")
        old_items = {key: value[0] for key, value in renderer._items.items()}
        self.scene.update("one", at=(.5, .5, 0))
        stats = renderer.update(self.scene, self.view)
        self.assertEqual(stats.projected_instances, 1)
        self.assertEqual((stats.created, stats.deleted), (0, 0))
        self.assertEqual(old_items, {key: value[0] for key, value in renderer._items.items()})
        new_faces = tuple(face for face in renderer.cache.faces if face.instance_id == "two")
        self.assertTrue(all(old is new for old, new in zip(old_faces, new_faces)))

    def test_definition_change_updates_only_its_consumers(self):
        self.block("one")
        self.block("two", (2, 0, 0))
        self.scene.place("panel", id="panel", at=(4, 0, 0))
        cache = RenderCache()
        cache.update(self.scene, self.view)
        self.scene.catalogue.define(box_brick("block", (.5, .5, .5), color="#f08050"))
        result = cache.update(self.scene, self.view)
        self.assertEqual(result.projected_instances, 2)
        self.assertEqual(set(result.changed), {"one", "two"})
        self.scene.catalogue.define(box_brick("unused", (1, 1, 1)))
        self.assertEqual(cache.update(self.scene, self.view).projected_instances, 0)

    def test_selected_outline_changes_without_reprojecting(self):
        self.block()
        canvas = FakeCanvas()
        renderer = CanvasRenderer(canvas)
        renderer.update(self.scene, self.view)
        canvas.calls.clear()
        stats = renderer.update(self.scene, self.view, selected="one")
        self.assertEqual(stats.projected_instances, 0)
        self.assertEqual(stats.created, 0)
        self.assertEqual(stats.updated, 3)
        self.assertTrue(all(call[0] == "style" for call in canvas.calls))

    def test_visibility_and_removal_release_only_their_canvas_items(self):
        self.block("one")
        self.block("two", (2, 0, 0))
        canvas = FakeCanvas()
        renderer = CanvasRenderer(canvas)
        renderer.update(self.scene, self.view)
        other_ids = {value[0] for key, value in renderer._items.items() if key[0] == "two"}
        self.scene.update("one", visible=False)
        result = renderer.update(self.scene, self.view)
        self.assertEqual((result.deleted, result.projected_instances), (3, 0))
        self.assertEqual(set(canvas.items), other_ids)
        self.scene.remove("two")
        self.assertEqual(renderer.update(self.scene, self.view).deleted, 3)
        self.assertFalse(canvas.items)
        self.scene.update("one", visible=True)
        self.assertEqual(renderer.update(self.scene, self.view).created, 3)

    def test_camera_and_cut_change_the_view_without_changing_scene(self):
        self.block()
        cache = RenderCache()
        cache.update(self.scene, self.view)
        before = self.scene.instances()
        revision = self.scene.revision
        cut = replace(self.view, cut_height=.25, scale=60, origin=(420, 200))
        result = cache.update(self.scene, cut)
        self.assertEqual(result.projected_instances, 1)
        self.assertEqual(self.scene.instances(), before)
        self.assertEqual(self.scene.revision, revision)
        top = next(face for face in result.faces if face.key[-1] == "top")
        self.assertEqual(top.points[0], tuple(round(v) for v in cut.project((0, 0, .25))))
        self.assertEqual(cache.update(self.scene, replace(cut, cut_height=0)).polygons, 0)

    def test_picking_uses_visible_polygons_not_their_bounding_rectangles(self):
        self.block()
        cache = RenderCache()
        cache.update(self.scene, self.view)
        top = next(face for face in cache.faces if face.key[-1] == "top")
        x = sum(point[0] for point in top.points) / 4
        y = sum(point[1] for point in top.points) / 4
        self.assertEqual(cache.pick(x, y), "one")
        self.assertIsNone(cache.pick(min(point[0] for point in top.points), min(point[1] for point in top.points)))
        self.assertIsNone(cache.pick(-1, -1))
        self.assertIsNone(cache.pick(1e308, 1e308))

    def test_overlapping_picking_matches_the_last_displayed_polygon(self):
        self.block("a")
        self.block("b")
        cache = RenderCache()
        cache.update(self.scene, self.view)
        top = next(face for face in reversed(cache.faces) if face.key[-1] == "top")
        x = sum(point[0] for point in top.points) / 4
        y = sum(point[1] for point in top.points) / 4
        self.assertEqual(cache.pick(x, y), top.instance_id)
        self.scene.update(top.instance_id, visible=False)
        cache.update(self.scene, self.view)
        self.assertNotEqual(cache.pick(x, y), top.instance_id)

    def test_two_views_do_not_consume_each_others_changes(self):
        self.block()
        first, second = RenderCache(), RenderCache()
        first.update(self.scene, self.view)
        second.update(self.scene, self.view)
        self.scene.update("one", at=(1, 1, 0))
        self.assertEqual(first.update(self.scene, self.view).projected_instances, 1)
        self.assertEqual(second.update(self.scene, self.view).projected_instances, 1)
        self.assertEqual(first.faces, second.faces)

    def test_replacing_scene_does_not_reuse_an_old_instances_projection(self):
        self.block()
        cache = RenderCache()
        first = cache.update(self.scene, self.view).faces
        other = Scene()
        other.place("block", id="one", at=(3, 0, 0))
        result = cache.update(other, self.view)
        self.assertEqual(result.projected_instances, 1)
        self.assertNotEqual(result.faces, first)

    def test_offscreen_faces_are_omitted_from_drawing_and_picking(self):
        self.block(at=(100, 0, 0))
        cache = RenderCache()
        self.assertEqual(cache.update(self.scene, self.view).polygons, 0)
        self.assertIsNone(cache.pick(450, 300))

    def test_failed_projection_does_not_publish_a_partial_drawing_plan(self):
        self.block()
        cache = RenderCache()
        cache.update(self.scene, self.view)
        before = cache.faces
        self.scene.update("one", at=(1, 0, 0))
        with patch.object(Viewport, "project", side_effect=ValueError("Finite projection limit")):
            with self.assertRaises(ValueError):
                cache.update(self.scene, self.view)
        self.assertIs(cache.faces, before)
        self.assertEqual(cache.update(self.scene, self.view).projected_instances, 1)

    def test_svg_has_the_same_order_and_escaped_instance_references(self):
        self.block('object<&"')
        cache = RenderCache()
        cache.update(self.scene, self.view)
        svg = cache.to_svg()
        document = ET.fromstring(svg)
        polygons = document.findall("{http://www.w3.org/2000/svg}polygon")
        self.assertEqual([element.attrib["data-instance"] for element in polygons],
                         [face.instance_id for face in cache.faces])
        self.assertIn("object&lt;&amp;&quot;", svg)

    def test_headless_export_needs_no_tk_or_other_families(self):
        code = '''
import sys
from noyau.graphics_tk import demo_scene, demo_viewport
from noyau.graphics_view import RenderCache
cache=RenderCache()
result=cache.update(demo_scene(), demo_viewport())
assert result.projected_instances==8
assert '<svg' in cache.to_svg()
assert 'tkinter' not in sys.modules
assert {m for m in sys.modules if m.startswith('noyau.')} <= {'noyau.graphics','noyau.graphics_view','noyau.graphics_tk'}
'''
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scene.svg"
            result = subprocess.run([sys.executable, "-B", "-S", "-m", "noyau.graphics_tk", "--svg", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(ET.parse(path).getroot().tag, "{http://www.w3.org/2000/svg}svg")


if __name__ == "__main__":
    unittest.main()
