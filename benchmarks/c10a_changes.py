"""Reproduce C10a invalidation counts; no FPS or native display claim.

Run from the checkout: python3 -B -S benchmarks/c10a_changes.py --count 1000
The canvas below only counts adapter calls. The real window has its own CI.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
import platform
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from noyau.graphics import MAX_INSTANCES, Scene, box_brick
from noyau.graphics_view import CanvasRenderer, Viewport


class CountingCanvas:
    def __init__(self):
        self.calls = 0
        self.next_id = 0

    def configure(self, **options):
        self.calls += 1

    def create_polygon(self, *coordinates, **options):
        self.calls += 1
        self.next_id += 1
        return self.next_id

    def coords(self, *args):
        self.calls += 1

    def itemconfigure(self, *args, **options):
        self.calls += 1

    def delete(self, identity):
        assert identity != "all", "A retained view must not clear the canvas"
        self.calls += 1

    def tag_raise(self, identity):
        self.calls += 1


def run(count):
    if not 2 <= count <= MAX_INSTANCES:
        raise ValueError(f"count must be between 2 and {MAX_INSTANCES}")
    scene = Scene()
    columns = 32
    for index in range(count):
        scene.place("block" if index % 2 == 0 else "panel", id=f"item-{index}",
                    at=(2 * (index % columns), 2 * (index // columns), 0))
    canvas = CountingCanvas()
    renderer = CanvasRenderer(canvas)
    view = Viewport(width=4096, height=4096, scale=16, origin=(2048, 120))
    results = {}

    def record(label, *, selected=None):
        before = canvas.calls
        stats = renderer.update(scene, view, selected)
        assert stats.draw_calls == canvas.calls - before
        results[label] = asdict(stats)
        return stats

    assert record("initial").projected_instances == count
    measurements = tuple(scene.measure(f"item-{i}") for i in range(count))
    unchanged = record("unchanged")
    assert unchanged.projected_instances == unchanged.draw_calls == 0
    scene.update("item-0", at=(.5, 0, 0))
    assert record("move_one").projected_instances == 1
    assert all(scene.measure(f"item-{i}") is measurements[i] for i in range(1, count))
    assert record("select_only", selected="item-0").projected_instances == 0
    scene.catalogue.define(box_brick("block", (.5, .5, .5), color="#c28466"))
    assert record("replace_shared_definition", selected="item-0").projected_instances == (count + 1) // 2
    view = replace(view, origin=(2058, 120))
    assert record("move_camera", selected="item-0").projected_instances == count
    stable = record("unchanged_again", selected="item-0")
    assert stable.projected_instances == stable.draw_calls == 0

    whole = Scene()
    whole.catalogue.define(box_brick("whole", (6, 3, 2)))
    whole.place("whole", id="whole")
    return {
        "increment": "C10a", "python": platform.python_version(),
        "machine": platform.machine(), "instance_count": count,
        "grid_step_metres": scene.grid,
        "canvas_kind": "counting adapter, no native display or GPU",
        "timing_benchmark": False, "chromebook_measured": False,
        "events": results,
        "other_measurements_reused_after_local_move": count - 1,
        "whole_object": {"instances": len(whole.instances()),
                         "boxes": len(whole.world_boxes("whole")),
                         **asdict(whole.measure("whole"))},
        "limits": ["changed scenes may scan references and sort cached faces",
                   "bounding volume is not material volume or mass"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000)
    args = parser.parse_args()
    print(json.dumps(run(args.count), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
