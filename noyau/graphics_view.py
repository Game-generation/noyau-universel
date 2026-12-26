"""A small CPU drawing convention for placed graphic bricks.

Projection is orthographic oblique, with X/Y on the ground and Z up. Finite
floats and pixel rounding are intentional presentation choices. The fixed
painter order is suitable for separated blocks; it is not an exact hidden-
surface solver for intersecting volumes. Picking uses the displayed polygons
in precisely that order. Nothing in this module advances a simulation.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
import math


def _number(value, name):
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except OverflowError:
        raise ValueError(f"{name} must be a finite number") from None
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


@dataclass(frozen=True, slots=True)
class Viewport:
    width: int = 1000
    height: int = 620
    scale: float = 48.0
    origin: tuple[float, float] = (500.0, 180.0)
    cut_height: float | None = None
    background: str = "#17212b"

    def __post_init__(self):
        if type(self.width) is not int or type(self.height) is not int or not (1 <= self.width <= 16384 and 1 <= self.height <= 16384):
            raise ValueError("Viewport dimensions must be integers between 1 and 16384")
        scale = _number(self.scale, "scale")
        if not 0 < scale <= 4096:
            raise ValueError("scale must be greater than zero and at most 4096 pixels per metre")
        if type(self.origin) not in (tuple, list) or len(self.origin) != 2:
            raise ValueError("origin requires two coordinates")
        origin = tuple(_number(value, "origin") for value in self.origin)
        if any(abs(value) > 1e9 for value in origin):
            raise ValueError("origin is outside the supported display range")
        if self.cut_height is not None:
            object.__setattr__(self, "cut_height", _number(self.cut_height, "cut_height"))
        _color(self.background)
        object.__setattr__(self, "scale", scale)
        object.__setattr__(self, "origin", origin)

    def project(self, point):
        x, y, z = (_number(value, "point coordinate") for value in point)
        result = (self.origin[0] + (x - y) * self.scale,
                  self.origin[1] + (x + y) * self.scale / 2 - z * self.scale)
        if not all(math.isfinite(value) for value in result):
            raise ValueError("Projected coordinates exceed the finite display range")
        return result

    def ground_point(self, x, y, z=0.0):
        """Invert the projection on a chosen horizontal placement plane."""
        u = (_number(x, "x") - self.origin[0]) / self.scale
        v = (_number(y, "y") - self.origin[1]) / self.scale + _number(z, "z")
        result = (v + u / 2, v - u / 2, float(z))
        if not all(math.isfinite(value) for value in result):
            raise ValueError("Placement coordinates exceed the finite display range")
        return result


def _color(value):
    if type(value) is not str or len(value) != 7 or not value.startswith("#") or any(character not in "0123456789abcdefABCDEF" for character in value[1:]):
        raise ValueError("Colors require #RRGGBB")
    return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))


def _shade(color, factor):
    return "#" + "".join(f"{min(255, max(0, round(channel * factor))):02x}" for channel in _color(color))


@dataclass(frozen=True, slots=True)
class Face:
    key: tuple[str, int, str]
    instance_id: str
    points: tuple[tuple[int, int], ...]
    depth: float
    fill: str


@dataclass(frozen=True, slots=True)
class RenderUpdate:
    faces: tuple[Face, ...]
    changed: tuple[str, ...]
    removed: tuple[str, ...]
    projected_instances: int
    polygons: int
    unchanged: bool


def _project_box(instance_id, index, box, view):
    x0, y0, z0 = box.at
    dx, dy, dz = box.size
    x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz
    if view.cut_height is not None:
        z1 = min(z1, view.cut_height)
    if z1 <= z0:
        return ()
    vertices = (
        ("x", ((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)), .72),
        ("y", ((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)), .86),
        ("top", ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)), 1.0),
    )
    result = []
    for side, world, shade in vertices:
        points = tuple(tuple(round(value) for value in view.project(point)) for point in world)
        xs, ys = zip(*points)
        if max(xs) < 0 or min(xs) > view.width or max(ys) < 0 or min(ys) > view.height:
            continue
        if sum(points[i][0] * points[(i + 1) % 4][1] - points[(i + 1) % 4][0] * points[i][1] for i in range(4)) == 0:
            continue
        # A normalized mean has the same order as the depth sum, while avoiding
        # an unnecessary overflow from adding twelve large finite coordinates.
        depth = sum(sum(coordinate / 12 for coordinate in point) for point in world)
        if not math.isfinite(depth):
            raise ValueError("Face depth exceeds the finite display range")
        result.append(Face((instance_id, index, side), instance_id, points, depth, _shade(box.color, shade)))
    return tuple(result)


def _inside(x, y, points):
    """Boundary-inclusive polygon hit test, using the actual rounded picture."""
    inside = False
    previous = points[-1]
    for current in points:
        x1, y1 = previous
        x2, y2 = current
        cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
        if abs(cross) <= 1e-8 and min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2):
            return True
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
        previous = current
    return inside


class RenderCache:
    """Cache projections by immutable instance and definition, not by frame.

    An unchanged scene/view does not even scan instances. On a changed scene,
    cheap reference/signature checks may scan the current instances. Only the
    changed ones are reprojected. Reordering cached faces is allowed when the
    picture changes. Each consumer owns its cache; there is no destructive
    global 'consume dirty flags' operation.
    """

    def __init__(self):
        self._scene = None
        self._state = None
        self._entries = {}
        self._faces = ()
        self.viewport = None

    @property
    def faces(self):
        return self._faces

    def update(self, scene, viewport):
        if type(viewport) is not Viewport:
            raise TypeError("viewport must be a Viewport")
        state = (scene.revision, scene.catalogue.revision, viewport)
        if scene is self._scene and state == self._state:
            return RenderUpdate(self._faces, (), (), 0, len(self._faces), True)
        reset = scene is not self._scene or viewport != self.viewport
        instances = scene.instances()
        current_ids = {item.id for item in instances}
        removed = tuple(sorted(set(self._entries) - current_ids))
        changed, projected, entries = [], 0, {}
        for item in instances:
            definition = scene.catalogue.get(item.brick)
            signature = (item, definition)
            old = self._entries.get(item.id)
            if not reset and old is not None and old[0] == signature:
                entries[item.id] = old
                continue
            changed.append(item.id)
            faces = ()
            if item.visible:
                projected += 1
                faces = tuple(face for index, box in enumerate(scene.world_boxes(item.id))
                              for face in _project_box(item.id, index, box, viewport))
            entries[item.id] = (signature, faces)
        if reset or changed or removed:
            self._faces = tuple(sorted((face for _, faces in entries.values() for face in faces),
                                       key=lambda face: (face.depth, face.key)))
        self._entries, self._scene, self._state, self.viewport = entries, scene, state, viewport
        return RenderUpdate(self._faces, tuple(changed), removed, projected, len(self._faces), False)

    def pick(self, x, y):
        x, y = _number(x, "x"), _number(y, "y")
        if self.viewport is None or not 0 <= x <= self.viewport.width or not 0 <= y <= self.viewport.height:
            return None
        return next((face.instance_id for face in reversed(self._faces) if _inside(x, y, face.points)), None)

    def to_svg(self, selected=None):
        if self.viewport is None:
            raise ValueError("Call update before exporting a view")
        view = self.viewport
        lines = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{view.width}" height="{view.height}" viewBox="0 0 {view.width} {view.height}">',
                 '<title>Briques graphiques — profil C10a</title>',
                 '<desc>Projection de lecture ; aucune simulation ni subdivision en cellules.</desc>',
                 f'<rect width="100%" height="100%" fill="{view.background}"/>']
        for face in self._faces:
            points = " ".join(f"{x},{y}" for x, y in face.points)
            outline = "#f3bd5a" if face.instance_id == selected else "#14212b"
            width = 2 if face.instance_id == selected else 1
            lines.append(f'<polygon data-instance="{escape(face.instance_id, quote=True)}" points="{points}" fill="{face.fill}" stroke="{outline}" stroke-width="{width}"/>')
        return "\n".join(lines + ["</svg>", ""])


@dataclass(frozen=True, slots=True)
class CanvasUpdate:
    projected_instances: int
    polygons: int
    created: int = 0
    updated: int = 0
    deleted: int = 0
    reordered: int = 0
    draw_calls: int = 0


class CanvasRenderer:
    """Retained polygons on a Tk-compatible Canvas; no periodic redraw loop."""

    def __init__(self, canvas):
        self.canvas = canvas
        self.cache = RenderCache()
        self._items = {}
        self._order = ()
        self._selected = None
        self._background = None

    def update(self, scene, viewport, selected=None):
        update = self.cache.update(scene, viewport)
        if update.unchanged and selected == self._selected:
            return CanvasUpdate(0, update.polygons)
        created = updated = deleted = reordered = calls = 0
        if viewport.background != self._background:
            self.canvas.configure(background=viewport.background)
            self._background = viewport.background
            calls += 1
        keys = {face.key for face in update.faces}
        for key in tuple(self._items):
            if key not in keys:
                self.canvas.delete(self._items.pop(key)[0])
                deleted += 1
                calls += 1
        for face in update.faces:
            outline = "#f3bd5a" if face.instance_id == selected else "#14212b"
            width = 2 if face.instance_id == selected else 1
            old = self._items.get(face.key)
            coordinates = tuple(number for point in face.points for number in point)
            if old is None:
                item_id = self.canvas.create_polygon(*coordinates, fill=face.fill, outline=outline,
                                                     width=width, tags=("noyau-graphic",))
                created += 1
                calls += 1
            else:
                item_id, previous = old
                dirty = False
                if face.points != previous.points:
                    self.canvas.coords(item_id, *coordinates)
                    dirty = True
                    calls += 1
                if face.fill != previous.fill or ((face.instance_id == selected) != (face.instance_id == self._selected)):
                    self.canvas.itemconfigure(item_id, fill=face.fill, outline=outline, width=width)
                    dirty = True
                    calls += 1
                updated += int(dirty)
            self._items[face.key] = (item_id, face)
        order = tuple(face.key for face in update.faces)
        if order != self._order:
            for key in order:
                self.canvas.tag_raise(self._items[key][0])
                reordered += 1
                calls += 1
        self._order, self._selected = order, selected
        return CanvasUpdate(update.projected_instances, update.polygons, created, updated, deleted, reordered, calls)
