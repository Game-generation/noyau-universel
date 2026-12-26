"""Optional composition of checked whole-object interactions and presentation.

The existing GraphicPlacement remains the owner of the graphic source and its
occupation projection. This adapter adds immutable interaction profiles and
prepares a common scene/index/profile publication. It never uses the global
overlap switch as an object's permission to penetrate another object.

Rule providers are trusted synchronous pure Python callables. Freshness is
checked again after their invocation; their external side effects cannot be
rolled back or sandboxed here. No callback runs during publication.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
import math

from .graphics import GraphicInstance
from .graphics_placement import GraphicPlacement, PlacementBatch, StalePlacementError
from .interactions import InteractionPlan, InteractionWorld, MAX_REPLACEMENTS, MAX_TARGETS


def _delta(value):
    if type(value) not in (tuple, list) or len(value) != 3:
        raise TypeError("delta requires three finite numbers")
    result = []
    for number in value:
        if type(number) not in (int, float):
            raise TypeError("delta requires finite int or float values")
        try:
            number = float(number)
        except OverflowError:
            raise ValueError("delta must be finite") from None
        if not math.isfinite(number):
            raise ValueError("delta must be finite")
        result.append(number)
    return tuple(result)


@dataclass(frozen=True, slots=True, init=False, eq=False)
class GraphicInteractionPlan:
    """Prepared local publication, invalidated by source or profile changes."""

    source: GraphicInteractions
    interaction: InteractionPlan
    placement_batch: PlacementBatch | None
    _stamp: tuple[int, int]
    _seal: object

    @property
    def accepted(self):
        return self.interaction.accepted

    @property
    def reason(self):
        return self.interaction.reason

    @property
    def motion(self):
        return self.interaction.motion

    @property
    def evaluations(self):
        return self.interaction.evaluations

    @property
    def changes(self):
        return self.interaction.changes


class GraphicInteractions:
    """Interaction composition around one existing GraphicPlacement.

    All ordinary placement/catalogue edits remain available through that
    adapter. Afterwards call ``synchronize`` explicitly, before another
    interaction. Profile edits do not recalculate geometry.

    Graphic replacements are ``{target_id: (GraphicInstance(...), ...)}``.
    Their identities, definitions and poses are supplied by the caller. A
    replacement is never inferred from a category, colour or object name.
    """

    __slots__ = ("_placement", "_world", "_stamp", "_seal", "_busy")

    def __init__(self, placement, profiles=None, *, effort_scale="game-effort/v1"):
        if type(placement) is not GraphicPlacement:
            raise TypeError("placement must be a GraphicPlacement")
        self._placement = placement
        self._world = InteractionWorld(placement.index, profiles, effort_scale=effort_scale)
        self._stamp = self._read_stamp()
        self._seal, self._busy = object(), False

    @property
    def placement(self):
        return self._placement

    @property
    def scene(self):
        return self.placement.scene

    @property
    def world(self):
        self._ensure_current()
        return self._world

    def _read_stamp(self):
        return self.scene.revision, self.scene.catalogue.revision

    def _ensure_current(self):
        if self.placement.index is not self._world.index or self._read_stamp() != self._stamp:
            raise StalePlacementError("placement changed externally; synchronize interactions explicitly")

    def _ensure_idle(self):
        if self._busy:
            raise RuntimeError("reentrant interaction mutation is not permitted")

    def synchronize(self):
        """Adopt current placement geometry and retain profiles of surviving IDs."""
        self._ensure_idle()
        self.placement.synchronize()
        index, stamp = self.placement.index, self._read_stamp()
        if index is self._world.index and stamp == self._stamp:
            return False
        candidate = self._world
        if index is not candidate.index:
            survivors = {item.id for item in index.items()}
            profiles = {identity: profile for identity, profile in candidate.profiles.items()
                        if identity in survivors}
            candidate = InteractionWorld(index, profiles, effort_scale=candidate.effort_scale)
        self._world, self._stamp = candidate, stamp
        return True

    def profile(self, identity):
        return self.world.profile(identity)

    def set_profile(self, identity, profile):
        self._ensure_idle()
        candidate = self.world.with_profile(identity, profile)
        changed = candidate is not self._world
        self._world = candidate
        return changed

    def prepare_translation(self, actor_id, delta, *, mode="block", effort=1.0,
                            effort_scale=None, replacements=None, replacement_profiles=None,
                            displacements=None, rules=None, max_pair_tests=None, max_targets=64):
        """Prepare an interaction and its whole presentation patch without effects.

        This adapter requires exact agreement between translated occupations
        and recomputed graphic boxes. A floating-point pose that cannot produce
        that same geometry is rejected explicitly instead of adding an epsilon
        or publishing diverging scene/index values.
        """
        self._ensure_idle()
        source, stamp = self.world, self._stamp
        # An initiating graphic actor must be represented by this scene.
        self.scene.get(actor_id)
        delta = _delta(delta)
        if displacements is not None and not isinstance(displacements, Mapping):
            raise TypeError("displacements must be a mapping")
        if displacements is not None and len(displacements) > MAX_TARGETS:
            raise ValueError("too many target displacements")
        target_deltas = {} if displacements is None else {
            identity: _delta(value) for identity, value in displacements.items()}
        if replacements is not None and not isinstance(replacements, Mapping):
            raise TypeError("replacements must map target identities to graphic instances")
        if replacements is not None and len(replacements) > MAX_TARGETS:
            raise ValueError("too many replacement targets")
        graphic_replacements, occupants = {}, {}
        for target, values in ({} if replacements is None else dict(replacements)).items():
            if type(values) not in (tuple, list) or not 1 <= len(values) <= MAX_REPLACEMENTS:
                raise ValueError("replacement requires a nonempty bounded tuple or list")
            shapes = []
            for item in values:
                if type(item) is not GraphicInstance:
                    raise TypeError("graphic replacements require GraphicInstance values")
                if item.id in graphic_replacements:
                    raise ValueError("duplicate replacement graphic identity")
                graphic_replacements[item.id] = item
                if len(graphic_replacements) > MAX_REPLACEMENTS:
                    raise ValueError("too many replacement graphic instances")
                boxes = self.scene.preview_boxes(item.brick, item.at, turns=item.turns, scale=item.scale)
                shapes.append(self.placement._occupation(item, boxes))
            occupants[target] = tuple(shapes)
        self._busy = True
        try:
            interaction = source.prepare_translation(
                actor_id, delta, mode=mode, effort=effort, effort_scale=effort_scale,
                replacements=occupants, replacement_profiles=replacement_profiles,
                displacements=target_deltas, rules=rules,
                max_pair_tests=max_pair_tests, max_targets=max_targets)
            self._ensure_current()
            if self._world is not source or self._stamp != stamp:
                raise StalePlacementError("interaction source changed while resolving its rule")
            batch = None
            if interaction.accepted and (interaction.result is not source or interaction.changes):
                upserts, removals = [], []
                for change in interaction.changes:
                    before, after = change.before, change.after
                    if after is None:
                        if before.id in self.placement._signatures:
                            removals.append(before.id)
                        continue
                    if after.id in graphic_replacements:
                        item = graphic_replacements[after.id]
                    elif before is not None and before.id in self.placement._signatures:
                        old = self.scene.get(before.id)
                        shift = delta if before.id == actor_id else target_deltas.get(before.id, delta)
                        item = replace(old, at=tuple(value + offset for value, offset in zip(old.at, shift)))
                    else:
                        # Independent obstacles can have an explicit occupation
                        # interaction without becoming visible by implication.
                        continue
                    upserts.append(item)
                batch = self.placement.prepare_batch(interaction.result.index,
                                                     upserts=tuple(upserts), removals=tuple(removals))
            prepared = object.__new__(GraphicInteractionPlan)
            for name, value in {"source": self, "interaction": interaction,
                                "placement_batch": batch, "_stamp": stamp, "_seal": self._seal}.items():
                object.__setattr__(prepared, name, value)
            return prepared
        finally:
            self._busy = False

    def commit(self, plan):
        """Publish a current accepted plan synchronously, without rule callbacks."""
        self._ensure_idle()
        self._ensure_current()
        if type(plan) is not GraphicInteractionPlan or getattr(plan, "source", None) is not self or getattr(plan, "_seal", None) is not self._seal:
            raise ValueError("plan was not prepared by this graphic interaction adapter")
        if plan._stamp != self._stamp:
            raise StalePlacementError("graphic interaction plan is stale")
        candidate = self._world.commit(plan.interaction)
        if plan.placement_batch is None:
            if candidate is self._world and not plan.changes:
                return candidate
            raise ValueError("an accepted graphic plan requires a prepared placement batch")
        self.placement.commit_batch(plan.placement_batch)
        self._world, self._stamp = candidate, self._read_stamp()
        return candidate

    def translate(self, actor_id, delta, **options):
        """Prepare and, when accepted, publish one complete interaction."""
        plan = self.prepare_translation(actor_id, delta, **options)
        if plan.accepted:
            self.commit(plan)
        return plan
