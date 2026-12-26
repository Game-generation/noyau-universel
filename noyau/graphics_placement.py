"""Explicit adapter from graphic volumes to checked spatial placements.

This profile chooses the graphic boxes as occupation shapes in one common
metric frame. It does not infer material, mass, rights or physics from them.
The scene is the source of the chosen geometry; the occupancy index is its
derived projection, with optional independent obstacles supplied initially.

Prepare the immutable next index before changing the scene, then publish it
by reference after the scene accepts the change. Operations are synchronous
and single-threaded. External scene/catalogue writes require ``synchronize``;
an old index is never silently used to approve a placement.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .graphics import GraphicInstance, Scene, ScenePatch
from .occupancy import Bounds, OccupancyIndex, Occupant, OverlapPolicy, PlacementDecision


class StalePlacementError(RuntimeError):
    """The scene changed outside this adapter; explicitly synchronize first."""


@dataclass(frozen=True, slots=True)
class PlacementResult:
    accepted: bool
    instance: GraphicInstance | None
    decision: PlacementDecision | None


@dataclass(frozen=True, slots=True, init=False, eq=False)
class PlacementBatch:
    """Locally prepared scene/index publication, not a construction policy."""

    source: GraphicPlacement
    previous_index: OccupancyIndex
    index: OccupancyIndex
    scene_patch: ScenePatch
    _signatures: object
    _seal: object


def _label(value, name):
    if type(value) is not str or not value or len(value) > 128 or value.strip() != value or not value.isprintable():
        raise ValueError(f"{name} requires 1..128 printable characters without outer spaces")
    return value


def _policy(value):
    if type(value) is not OverlapPolicy:
        raise TypeError("policy must be an OverlapPolicy")
    return value


def _exists(index, identity):
    try:
        index.get(identity)
    except KeyError:
        return False
    return True


class GraphicPlacement:
    """A chosen graphic-box occupation profile, not a universal game owner.

    ``categories`` maps brick names to explicit occupation categories. Initial
    index occupants not represented by this scene remain independent obstacles;
    their identities must not collide with identities managed by the adapter.
    Synchronizing records externally supplied geometry, including overlaps. A
    subsequent checked edit uses the requested policy for that proposal only.
    """

    __slots__ = ("_scene", "_index", "_policy", "_categories", "_signatures", "_stamp", "_next_id", "_batch_seal")

    def __init__(self, scene, index, *, policy=OverlapPolicy(), categories=None):
        if type(scene) is not Scene or type(index) is not OccupancyIndex:
            raise TypeError("GraphicPlacement requires a Scene and an OccupancyIndex")
        if categories is not None and not isinstance(categories, Mapping):
            raise TypeError("categories must map brick names to category names")
        copied = {} if categories is None else dict(categories)
        for brick, category in copied.items():
            _label(brick, "brick name")
            _label(category, "category")
        self._scene, self._index = scene, index
        self._policy = _policy(policy)
        self._categories = MappingProxyType(copied)
        self._signatures = {}
        self._stamp = None
        self._next_id = 1
        self._batch_seal = object()
        self.synchronize()

    @property
    def scene(self):
        return self._scene

    @property
    def index(self):
        self._ensure_current()
        return self._index

    @property
    def policy(self):
        return self._policy

    @property
    def categories(self):
        return self._categories

    def _read_stamp(self):
        return self.scene.revision, self.scene.catalogue.revision

    def _ensure_current(self):
        if self._read_stamp() != self._stamp:
            raise StalePlacementError("Scene or catalogue changed externally; call synchronize() before checking placement")

    def _signature(self, item):
        definition = self.scene.catalogue.get(item.brick)
        geometry = tuple((part.at, part.size) for part in definition.parts)
        return item.brick, item.at, item.turns, item.scale, geometry

    def _occupation(self, item, boxes):
        return Occupant(item.id, tuple(Bounds.from_size(box.size, at=box.at) for box in boxes),
                        category=self.categories.get(item.brick, "solid"), frame=self._index.frame)

    def synchronize(self):
        """Publish a fresh projection atomically, sharing unchanged occupations.

        Return True only when the index changes. A catalogue-only colour edit
        or a visibility change can refresh the stamp while keeping the index.
        A failed synchronization leaves the previous published snapshot intact.
        """
        stamp = self._read_stamp()
        if stamp == self._stamp:
            return False
        instances = self.scene.instances()
        current_ids = {item.id for item in instances}
        candidate = self._index
        signatures = {}
        for identity in self._signatures.keys() - current_ids:
            candidate = candidate.without(identity)
        for item in instances:
            signature = self._signature(item)
            signatures[item.id] = signature
            if self._signatures.get(item.id) == signature:
                continue
            if item.id not in self._signatures and _exists(candidate, item.id):
                raise ValueError(f"Graphic identity {item.id!r} conflicts with an independent occupant")
            boxes = self.scene.preview_boxes(item.brick, item.at, turns=item.turns, scale=item.scale)
            candidate = candidate.with_occupant(self._occupation(item, boxes))
        if self._read_stamp() != stamp:
            raise StalePlacementError("Scene changed while preparing synchronization")
        changed = candidate is not self._index
        self._index, self._signatures, self._stamp = candidate, signatures, stamp
        return changed

    def _identity(self, identity):
        next_id = self._next_id
        if identity is None:
            while _exists(self._index, f"placement-{next_id}"):
                next_id += 1
            identity = f"placement-{next_id}"
            next_id += 1
        return identity, next_id

    def prepare_batch(self, index, *, upserts=(), removals=()):
        """Prepare publication of an already checked occupation/graphic batch.

        The caller supplies its policy decision separately (for example C02d).
        This method checks projection coherence and prepares every allocation;
        it does not infer a permission from the supplied index. Unchanged
        visible objects must retain the same occupation. Independent obstacles
        may be changed by their explicit host interaction plan.
        """
        self._ensure_current()
        if type(index) is not OccupancyIndex:
            raise TypeError("index must be an OccupancyIndex")
        settings = ("known_bounds", "frame", "bucket_size", "tolerance", "max_items",
                    "max_cells_per_item", "max_pair_tests", "max_total_references")
        if any(getattr(index, key) != getattr(self._index, key) for key in settings):
            raise ValueError("a placement batch must preserve the occupation profile")
        patch = self.scene.prepare_patch(upserts=upserts, removals=removals)
        changed_ids = {item.id for item in patch.upserts}
        removed = set(patch.removals)
        for identity in self._signatures.keys() - changed_ids - removed:
            if index.get(identity) != self._index.get(identity):
                raise ValueError(f"occupation changed without a graphic edit: {identity!r}")
        for identity in removed - changed_ids:
            if _exists(index, identity):
                raise ValueError(f"removed graphic identity remains occupied: {identity!r}")
        signatures = dict(self._signatures)
        for identity in removed:
            signatures.pop(identity, None)
        for item in patch.upserts:
            if item.id not in self._signatures and _exists(self._index, item.id):
                raise ValueError("a graphic addition cannot adopt an independent occupation identity")
            boxes = patch._cache[item.id].boxes
            occupation = self._occupation(item, boxes)
            if index.get(item.id) != occupation:
                raise ValueError("graphic_translation_unrepresentable: proposed graphic boxes differ from the checked occupation")
            signatures[item.id] = self._signature(item)
        self._ensure_current()
        batch = object.__new__(PlacementBatch)
        for name, value in {"source": self, "previous_index": self._index,
                            "index": index, "scene_patch": patch,
                            "_signatures": MappingProxyType(signatures),
                            "_seal": self._batch_seal}.items():
            object.__setattr__(batch, name, value)
        return batch

    def commit_batch(self, batch):
        """Publish a prepared batch after all freshness checks, without callbacks."""
        self._ensure_current()
        if type(batch) is not PlacementBatch or getattr(batch, "source", None) is not self or getattr(batch, "_seal", None) is not self._batch_seal:
            raise ValueError("batch was not prepared by this placement adapter")
        if batch.previous_index is not self._index:
            raise StalePlacementError("placement index changed after batch preparation")
        signatures = dict(batch._signatures)
        patch = batch.scene_patch
        stamp = (patch.revision + int(patch.changed), patch.catalogue_revision)
        self.scene.commit_patch(patch)
        self._index, self._signatures, self._stamp = batch.index, signatures, stamp
        return self._index

    def place(self, brick, at=(0, 0, 0), *, id=None, turns=0, scale=(1, 1, 1),
              entity_id=None, policy=None):
        """Check and place one whole instance; refusal consumes no identity."""
        self._ensure_current()
        selected_policy = self.policy if policy is None else _policy(policy)
        identity, next_id = self._identity(id)
        item = GraphicInstance(identity, brick, at, turns, scale, True, entity_id)
        if _exists(self._index, identity):
            raise ValueError(f"identity {identity!r} already exists")
        boxes = self.scene.preview_boxes(brick, item.at, turns=item.turns, scale=item.scale)
        occupation = self._occupation(item, boxes)
        decision = self._index.check(occupation, policy=selected_policy)
        if not decision.allowed:
            return PlacementResult(False, None, decision)
        candidate = self._index.with_occupant(occupation)
        signatures = dict(self._signatures)
        signatures[identity] = self._signature(item)
        placed = self.scene.place(brick, item.at, id=identity, turns=item.turns,
                                  scale=item.scale, entity_id=entity_id)
        self._index, self._signatures = candidate, signatures
        self._next_id = next_id
        self._stamp = self._read_stamp()
        return PlacementResult(True, placed, decision)

    def update(self, id, *, at=None, turns=None, scale=None, visible=None, policy=None):
        """Check a geometric edit; appearance-only edits retain occupation."""
        self._ensure_current()
        selected_policy = self.policy if policy is None else _policy(policy)
        current = self.scene.get(id)
        item = GraphicInstance(current.id, current.brick,
                               current.at if at is None else at,
                               current.turns if turns is None else turns,
                               current.scale if scale is None else scale,
                               current.visible if visible is None else visible, current.entity_id)
        if item == current:
            return PlacementResult(True, current, None)
        if (item.at, item.turns, item.scale) == (current.at, current.turns, current.scale):
            changed = self.scene.update(id, visible=item.visible)
            self._stamp = self._read_stamp()
            return PlacementResult(True, changed, None)
        boxes = self.scene.preview_boxes(item.brick, item.at, turns=item.turns, scale=item.scale)
        occupation = self._occupation(item, boxes)
        decision = self._index.check(occupation, policy=selected_policy)
        if not decision.allowed:
            return PlacementResult(False, current, decision)
        candidate = self._index.with_occupant(occupation)
        signatures = dict(self._signatures)
        signatures[id] = self._signature(item)
        changed = self.scene.update(id, at=item.at, turns=item.turns, scale=item.scale, visible=item.visible)
        self._index, self._signatures = candidate, signatures
        self._stamp = self._read_stamp()
        return PlacementResult(True, changed, decision)

    def remove(self, id):
        self._ensure_current()
        candidate = self._index.without(id)
        if id not in self._signatures:
            raise KeyError(f"{id!r} is not a graphic instance managed by this adapter")
        signatures = dict(self._signatures)
        del signatures[id]
        removed = self.scene.remove(id)
        self._index, self._signatures = candidate, signatures
        self._stamp = self._read_stamp()
        return removed
