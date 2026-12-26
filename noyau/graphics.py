"""Practical graphic definitions and placements for the G1 presentation profile.

Coordinates are finite floating-point metres: X/Y on the ground, Z upwards.
The optional half-metre construction grid addresses an object's footprint; it
never subdivides the object. This module owns presentation data, not a physical
world, resources, an animation clock or authoritative simulation quantities.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from types import MappingProxyType


MAX_PARTS = 128
MAX_BRICKS = 1024
MAX_INSTANCES = 10_000
_COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")


def _name(value: str, field: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not value or len(value) > 128 or value.strip() != value or not value.isprintable():
        raise ValueError(f"{field} must contain 1..128 printable characters without outer spaces")
    return value


def _number(value: float, field: str, *, positive: bool = False) -> float:
    if type(value) not in (int, float):
        raise TypeError(f"{field} must be an int or float, not a boolean or numeric string")
    try:
        value = float(value)
    except OverflowError:
        raise ValueError(f"{field} must be finite") from None
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(f"{field} must be {'positive and ' if positive else ''}finite")
    return value


def _triple(value, field: str, *, positive: bool = False) -> tuple[float, float, float]:
    if type(value) not in (tuple, list) or len(value) != 3:
        raise TypeError(f"{field} requires three coordinates in a tuple or list")
    return tuple(_number(item, field, positive=positive) for item in value)


def _turns(value: int) -> int:
    if type(value) is not int:
        raise TypeError("turns must be an integer from 0 to 3")
    if not 0 <= value <= 3:
        raise ValueError("turns must be 0, 1, 2 or 3")
    return value


def snap(value: float, step: float = .5) -> float:
    """Snap a placement-tool coordinate; exact half-step ties go towards +infinity.

    Scene placement never calls this implicitly: received simulation poses and
    visual details may be finer than the construction grid.
    """
    value = _number(value, "coordinate")
    step = _number(step, "step", positive=True)
    ratio = value / step
    if not math.isfinite(ratio):
        raise ValueError("coordinate/step is outside the finite placement range")
    return _number(math.floor(ratio + .5) * step, "snapped coordinate")


@dataclass(frozen=True, slots=True)
class Box:
    """One visible rectangular volume, with its lower local or world corner."""

    size: tuple[float, float, float]
    at: tuple[float, float, float] = (0, 0, 0)
    color: str = "#7c9aad"

    def __post_init__(self):
        size = _triple(self.size, "size", positive=True)
        at = _triple(self.at, "at")
        if not isinstance(self.color, str) or not _COLOR.fullmatch(self.color):
            raise ValueError("color must be a #RRGGBB hexadecimal colour")
        for origin, length in zip(at, size):
            upper = origin + length
            if not math.isfinite(upper) or upper <= origin:
                raise ValueError("box bounds must remain finite and distinguishable at this position")
        object.__setattr__(self, "size", size)
        object.__setattr__(self, "at", at)
        object.__setattr__(self, "color", self.color.lower())


@dataclass(frozen=True, slots=True)
class Brick:
    """A reusable graphic definition made of a few visible volumes.

    Parts describe appearance only: a three-part doorway is not automatically
    three physical objects, and a one-part box may represent a large assembly.
    The anchor is the local origin; rotation preserves that anchor.
    """

    name: str
    parts: tuple[Box, ...]

    def __post_init__(self):
        _name(self.name, "brick name")
        if type(self.parts) not in (tuple, list) or not 1 <= len(self.parts) <= MAX_PARTS:
            raise ValueError(f"a brick requires 1..{MAX_PARTS} boxes in a tuple or list")
        if any(type(part) is not Box for part in self.parts):
            raise TypeError("brick parts must be Box values")
        object.__setattr__(self, "parts", tuple(self.parts))


def box_brick(name: str, size, color: str = "#7c9aad") -> Brick:
    """Build a whole graphic object from dimensions, without creating grid cells."""
    return Brick(name, (Box(size, color=color),))


class Catalogue:
    """Named immutable definitions; replacement invalidates only their consumers."""

    __slots__ = ("_definitions", "_revision")

    def __init__(self):
        self._definitions: dict[str, Brick] = {}
        self._revision = 0

    @property
    def revision(self) -> int:
        return self._revision

    def define(self, brick: Brick) -> Brick:
        if type(brick) is not Brick:
            raise TypeError("define expects a Brick")
        previous = self._definitions.get(brick.name)
        if previous == brick:
            return previous
        if previous is None and len(self._definitions) >= MAX_BRICKS:
            raise ValueError(f"the catalogue is limited to {MAX_BRICKS} definitions")
        self._definitions[brick.name] = brick
        self._revision += 1
        return brick

    def get(self, name: str) -> Brick:
        return self._definitions[_name(name, "brick name")]

    def names(self) -> tuple[str, ...]:
        return tuple(self._definitions)


def default_catalogue() -> Catalogue:
    """Return a fresh practical palette; its parts have no physical behaviour."""
    catalogue = Catalogue()
    for name, size, color in (
        ("tile", (.5, .5, .05), "#849391"),
        ("block", (.5, .5, .5), "#94a9bb"),
        ("panel", (1, .08, 1.5), "#c2c9c4"),
        ("pipe", (1, .08, .08), "#57b9c9"),
        ("cable", (1, .025, .025), "#e8b65b"),
        ("marker", (.2, .2, .8), "#df8b75"),
    ):
        catalogue.define(box_brick(name, size, color))
    catalogue.define(Brick("opening", (
        Box((.12, .12, 2), color="#c2c9c4"),
        Box((.12, .12, 2), at=(.88, 0, 0), color="#c2c9c4"),
        Box((.76, .12, .12), at=(.12, 0, 1.88), color="#c2c9c4"),
    )))
    return catalogue


@dataclass(frozen=True, slots=True)
class GraphicInstance:
    """Placement of a definition; entity_id is an optional opaque host reference."""

    id: str
    brick: str
    at: tuple[float, float, float] = (0, 0, 0)
    turns: int = 0
    scale: tuple[float, float, float] = (1, 1, 1)
    visible: bool = True
    entity_id: str | None = None

    def __post_init__(self):
        _name(self.id, "instance id")
        _name(self.brick, "brick name")
        object.__setattr__(self, "at", _triple(self.at, "at"))
        object.__setattr__(self, "scale", _triple(self.scale, "scale", positive=True))
        _turns(self.turns)
        if type(self.visible) is not bool:
            raise TypeError("visible must be a boolean")
        if self.entity_id is not None:
            _name(self.entity_id, "entity_id")


@dataclass(frozen=True, slots=True)
class Measurements:
    """Derived envelope, not a material volume, mass or occupancy permission.

    Footprint is (minimum_x, minimum_y, exclusive_maximum_x, exclusive_maximum_y)
    in construction-grid indices. It is an interval, never an allocated grid.
    """

    size: tuple[float, float, float]
    bounding_volume: float
    footprint: tuple[int, int, int, int]
    cell_count: int


@dataclass(frozen=True, slots=True)
class _Derived:
    definition: Brick
    pose: tuple
    boxes: tuple[Box, ...]
    measures: Measurements


def _grid_index(value: float, step: float, *, upper: bool) -> int:
    ratio = value / step
    if not math.isfinite(ratio):
        raise ValueError("bounds/grid is outside the finite placement range")
    # Avoid a phantom extra cell after ordinary floating-point arithmetic at
    # a boundary. This is a presentation convention, not an exact geometry law.
    nearest = round(ratio)
    if abs(ratio - nearest) <= 4 * math.ulp(ratio):
        ratio = nearest
    return math.ceil(ratio) if upper else math.floor(ratio)


def _pose(instance: GraphicInstance) -> tuple:
    return instance.at, instance.turns, instance.scale


def _derive(instance: GraphicInstance, definition: Brick, grid: float) -> _Derived:
    boxes = []
    for part in definition.parts:
        lower = tuple(a * factor for a, factor in zip(part.at, instance.scale))
        size = tuple(length * factor for length, factor in zip(part.size, instance.scale))
        x, y, z = lower
        sx, sy, sz = size
        if instance.turns == 1:
            lower, size = (-y - sy, x, z), (sy, sx, sz)
        elif instance.turns == 2:
            lower = (-x - sx, -y - sy, z)
        elif instance.turns == 3:
            lower, size = (y, -x - sx, z), (sy, sx, sz)
        origin = tuple(value + shift for value, shift in zip(lower, instance.at))
        boxes.append(Box(size, origin, part.color))
    boxes = tuple(boxes)
    lower = tuple(min(box.at[axis] for box in boxes) for axis in range(3))
    upper = tuple(max(box.at[axis] + box.size[axis] for box in boxes) for axis in range(3))
    size = tuple(high - low for low, high in zip(lower, upper))
    volume = math.prod(size)
    if not all(math.isfinite(value) and value > 0 for value in size) or not math.isfinite(volume) or volume <= 0:
        raise ValueError("the derived envelope must have finite, positive dimensions and volume")
    footprint = (_grid_index(lower[0], grid, upper=False), _grid_index(lower[1], grid, upper=False),
                 _grid_index(upper[0], grid, upper=True), _grid_index(upper[1], grid, upper=True))
    if footprint[2] <= footprint[0] or footprint[3] <= footprint[1]:
        # A very thin visible detail must still occupy at least one addressed
        # cell. Do not let boundary rounding collapse a positive envelope.
        x0, y0 = math.floor(lower[0] / grid), math.floor(lower[1] / grid)
        footprint = (x0, y0, max(x0 + 1, math.ceil(upper[0] / grid)),
                     max(y0 + 1, math.ceil(upper[1] / grid)))
    cells = (footprint[2] - footprint[0]) * (footprint[3] - footprint[1])
    measures = Measurements(size, volume, footprint, cells)
    return _Derived(definition, _pose(instance), boxes, measures)


@dataclass(frozen=True, slots=True, init=False, eq=False)
class ScenePatch:
    """Locally prepared presentation changes, tied to a scene and catalogue.

    This is not a deserializable command or an authorization to change a game.
    Only ``Scene.prepare_patch`` creates supported patch values.
    """

    source: Scene
    revision: int
    catalogue_revision: int
    upserts: tuple[GraphicInstance, ...]
    removals: tuple[str, ...]
    changed: bool
    _instances: object
    _cache: object
    _seal: object


class Scene:
    """Mutable presentation placements with immutable values and targeted caches.

    Every actual placement change increments revision. Catalogue revision is
    separate: renderers watch both. Reading unchanged geometry reuses the same
    cached values. No clock, world owner, cells or physical parts are created.
    """

    __slots__ = ("_catalogue", "_grid", "_instances", "_cache", "_revision", "_next_id", "_patch_seal")

    def __init__(self, catalogue: Catalogue | None = None, grid: float = .5):
        if catalogue is not None and type(catalogue) is not Catalogue:
            raise TypeError("catalogue must be a Catalogue")
        self._catalogue = default_catalogue() if catalogue is None else catalogue
        self._grid = _number(grid, "grid", positive=True)
        self._instances: dict[str, GraphicInstance] = {}
        self._cache: dict[str, _Derived] = {}
        self._revision = 0
        self._next_id = 1
        self._patch_seal = object()

    @property
    def catalogue(self) -> Catalogue:
        return self._catalogue

    @property
    def grid(self) -> float:
        return self._grid

    @property
    def revision(self) -> int:
        return self._revision

    def preview_boxes(self, brick: str, at=(0, 0, 0), *, turns: int = 0,
                      scale=(1, 1, 1)) -> tuple[Box, ...]:
        """Validate candidate geometry without changing placements or caches.

        Placement adapters can check these boxes before asking the scene to
        publish a pose. This is a geometric preview, not construction approval.
        """
        definition = self._catalogue.get(brick)
        candidate = GraphicInstance("preview", brick, at, turns, scale)
        return _derive(candidate, definition, self.grid).boxes

    def prepare_patch(self, *, upserts=(), removals=()) -> ScenePatch:
        """Prepare all explicit instance edits before publishing any of them.

        Changed geometry alone is derived; immutable instances and caches of
        other objects are shared. There is one revision increment per published
        batch, and no generated identity is consumed. Removing then adding the
        same identity is an explicit replacement, including a change of brick.
        """
        if type(upserts) not in (tuple, list) or len(upserts) > MAX_INSTANCES:
            raise ValueError("upserts require a bounded tuple or list")
        if type(removals) not in (tuple, list) or len(removals) > MAX_INSTANCES:
            raise ValueError("removals require a bounded tuple or list")
        revision, catalogue_revision = self.revision, self.catalogue.revision
        identities = set()
        for item in upserts:
            if type(item) is not GraphicInstance:
                raise TypeError("upserts must contain GraphicInstance values")
            if item.id in identities:
                raise ValueError("duplicate upsert identity")
            identities.add(item.id)
        removed = tuple(_name(identity, "removed identity") for identity in removals)
        if len(set(removed)) != len(removed):
            raise ValueError("duplicate removal identity")
        instances, cache = dict(self._instances), dict(self._cache)
        for identity in removed:
            del instances[identity]
            cache.pop(identity, None)
        for item in upserts:
            definition = self.catalogue.get(item.brick)
            cached = cache.get(item.id)
            if cached is None or cached.definition is not definition or cached.pose != _pose(item):
                cached = _derive(item, definition, self.grid)
            instances[item.id] = item
            cache[item.id] = cached
        if len(instances) > MAX_INSTANCES:
            raise ValueError(f"the scene is limited to {MAX_INSTANCES} placements")
        if (self.revision, self.catalogue.revision) != (revision, catalogue_revision):
            raise RuntimeError("scene or catalogue changed while preparing a patch")
        patch = object.__new__(ScenePatch)
        values = {"source": self, "revision": revision, "catalogue_revision": catalogue_revision,
                  "upserts": tuple(upserts), "removals": removed,
                  "changed": instances != self._instances,
                  "_instances": MappingProxyType(instances), "_cache": MappingProxyType(cache),
                  "_seal": self._patch_seal}
        for name, value in values.items():
            object.__setattr__(patch, name, value)
        return patch

    def commit_patch(self, patch: ScenePatch) -> bool:
        """Publish a current prepared patch synchronously, with no callbacks."""
        if type(patch) is not ScenePatch or getattr(patch, "source", None) is not self or getattr(patch, "_seal", None) is not self._patch_seal:
            raise ValueError("patch was not prepared by this scene")
        if (patch.revision, patch.catalogue_revision) != (self.revision, self.catalogue.revision):
            raise RuntimeError("stale scene patch")
        if not patch.changed:
            return False
        # Allocate the mutable containers before making the first assignment.
        instances, cache = dict(patch._instances), dict(patch._cache)
        self._instances, self._cache = instances, cache
        self._revision += 1
        return True

    def place(self, brick: str, at=(0, 0, 0), *, id: str | None = None,
              turns: int = 0, scale=(1, 1, 1), entity_id: str | None = None) -> GraphicInstance:
        definition = self._catalogue.get(brick)
        if len(self._instances) >= MAX_INSTANCES:
            raise ValueError(f"the scene is limited to {MAX_INSTANCES} placements")
        next_id = self._next_id
        if id is None:
            while f"graphic-{next_id}" in self._instances:
                next_id += 1
            identity = f"graphic-{next_id}"
            next_id += 1
        else:
            identity = _name(id, "instance id")
        if identity in self._instances:
            raise ValueError(f"instance {identity!r} already exists")
        instance = GraphicInstance(identity, brick, at, turns, scale, True, entity_id)
        derived = _derive(instance, definition, self.grid)
        self._instances[identity] = instance
        self._cache[identity] = derived
        self._next_id = next_id
        self._revision += 1
        return instance

    def update(self, id: str, *, at=None, turns=None, scale=None, visible=None) -> GraphicInstance:
        current = self.get(id)
        candidate = GraphicInstance(current.id, current.brick,
                                    current.at if at is None else at,
                                    current.turns if turns is None else turns,
                                    current.scale if scale is None else scale,
                                    current.visible if visible is None else visible, current.entity_id)
        if candidate == current:
            return current
        definition = self.catalogue.get(candidate.brick)
        cached = self._cache.get(id)
        if cached is None or cached.definition is not definition or cached.pose != _pose(candidate):
            cached = _derive(candidate, definition, self.grid)
        self._instances[id] = candidate
        self._cache[id] = cached
        self._revision += 1
        return candidate

    def remove(self, id: str) -> GraphicInstance:
        current = self.get(id)
        del self._instances[id]
        self._cache.pop(id, None)
        self._revision += 1
        return current

    def get(self, id: str) -> GraphicInstance:
        return self._instances[_name(id, "instance id")]

    def instances(self) -> tuple[GraphicInstance, ...]:
        return tuple(self._instances.values())

    def _derived(self, id: str) -> _Derived:
        instance = self.get(id)
        definition = self.catalogue.get(instance.brick)
        cached = self._cache.get(id)
        if cached is None or cached.definition is not definition or cached.pose != _pose(instance):
            cached = _derive(instance, definition, self.grid)
            self._cache[id] = cached
        return cached

    def world_boxes(self, id: str) -> tuple[Box, ...]:
        return self._derived(id).boxes

    def measure(self, id: str) -> Measurements:
        return self._derived(id).measures
