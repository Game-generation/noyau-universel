"""Optional common publication of mechanical velocity and graphic placement.

The Scene remains the source of graphic poses; GraphicPlacement keeps the
chosen occupation projection. The immutable MechanicalWorld supplies candidate
velocities and checked movements, not a second independently mutable pose.
Only attached scene identities are advanced through this adapter; hiding a
graphic instance does not disable its mechanics. Unattached
and independent index occupants remain ordinary obstacles.

A step prepares its complete scene/index/velocity result before publication.
It is synchronous in one owner thread, without callbacks, persistent replay or
a transaction across external services. Ordinary external scene/placement edits
must be synchronized explicitly before more mechanical work.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from .graphics_placement import GraphicPlacement, PlacementBatch, StalePlacementError
from .interactions import InteractionWorld
from .mechanics import DEFAULT_MAX_STEP_SECONDS
from .mechanics_motion import MechanicalPlan, MechanicalWorld


@dataclass(frozen=True, slots=True, init=False, eq=False)
class GraphicMechanicalPlan:
    """Local plan for the exact adapter, scene and mechanical snapshot."""

    source: GraphicMechanics
    mechanical: MechanicalPlan
    placement_batch: PlacementBatch | None
    _stamp: tuple[int, int]
    _seal: object

    @property
    def accepted(self):
        return self.mechanical.accepted

    @property
    def reason(self):
        return self.mechanical.reason

    @property
    def reaction(self):
        return self.mechanical.reaction

    @property
    def resting(self):
        return self.mechanical.resting

    @property
    def segments(self):
        return self.mechanical.segments

    @property
    def pair_tests(self):
        return self.mechanical.pair_tests


class GraphicMechanics:
    """Attach explicit mechanical properties to a checked graphic scene.

    This block-only mechanical profile does not use a placement overlap policy
    as permission to pass an obstacle. Profiles retain their own-motion flag;
    C02d displacement/replacement/penetration remain a different composition.
    No Newton value is converted into a game-effort score.
    """

    __slots__ = ('_placement', '_world', '_stamp', '_seal')

    def __init__(self, placement, bodies=(), *, profiles=None, support=None):
        if type(placement) is not GraphicPlacement:
            raise TypeError('placement must be a GraphicPlacement')
        candidate = MechanicalWorld(InteractionWorld(placement.index, profiles),
                                    bodies, support=support)
        for identity in candidate.bodies:
            placement.scene.get(identity)
        self._placement, self._world = placement, candidate
        self._stamp, self._seal = self._read_stamp(), object()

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
        if (self.placement.index is not self._world.interactions.index
                or self._read_stamp() != self._stamp):
            raise StalePlacementError('placement changed externally; synchronize mechanics explicitly')

    def body(self, identity):
        return self.world.body(identity)

    def set_body(self, body):
        """Declare mass/velocity; does not implement a material or impulse transfer."""
        source = self.world
        candidate = source.with_body(body)
        self.scene.get(body.id)
        self._world = candidate
        return candidate is not source

    def remove_body(self, identity):
        """Detach dynamics before deleting its geometry; leaves the graphic object."""
        source = self.world
        candidate = source.without_body(identity)
        self._world = candidate
        return True

    def set_support(self, support):
        source = self.world
        candidate = source.with_support(support)
        self._world = candidate
        return candidate is not source

    def set_profile(self, identity, profile):
        source = self.world
        interactions = source.interactions.with_profile(identity, profile)
        candidate = source.with_interactions(interactions)
        self._world = candidate
        return candidate is not source

    def synchronize(self, *, drop_missing_bodies=False):
        """Adopt externally edited geometry, retaining explicit mechanical values.

        Missing attached identities raise by default. Detach dynamics before an
        external deletion, or explicitly opt into discarding those BodyState
        values here. No mass, momentum or resource transfer is inferred. This
        does not undo edits already made outside this adapter.
        """
        if type(drop_missing_bodies) is not bool:
            raise TypeError('drop_missing_bodies must be a boolean')
        self.placement.synchronize()
        index, stamp = self.placement.index, self._read_stamp()
        source = self._world
        if index is source.interactions.index and stamp == self._stamp:
            return False
        candidate = source
        if index is not source.interactions.index:
            visible = {item.id for item in self.scene.instances()}
            missing = set(source.bodies) - visible
            if missing and not drop_missing_bodies:
                raise ValueError('missing mechanical geometry: detach bodies explicitly or set drop_missing_bodies=True')
            for identity in sorted(missing):
                candidate = candidate.without_body(identity)
            occupants = {item.id for item in index.items()}
            profiles = {identity: profile for identity, profile in source.interactions.profiles.items()
                        if identity in occupants}
            interactions = InteractionWorld(index, profiles,
                                            effort_scale=source.interactions.effort_scale)
            candidate = candidate.with_interactions(interactions)
        self._world, self._stamp = candidate, stamp
        return True

    def prepare_step(self, body_id, seconds, *, forces=(), accelerations=(),
                     impulses=(), max_step=DEFAULT_MAX_STEP_SECONDS, max_pair_tests=None):
        """Prepare movement and its exact graphic representation, without mutation.

        Segment displacements are applied in their actual order. If recomputing
        graphic boxes from that pose cannot reproduce the prepared occupation
        exactly, GraphicPlacement raises ``graphic_translation_unrepresentable``.
        No epsilon, snap-to-grid or extra relocation is silently introduced.
        """
        source, stamp = self.world, self._stamp
        old = self.scene.get(body_id)
        mechanical = source.prepare_step(body_id, seconds, forces=forces,
                                         accelerations=accelerations, impulses=impulses,
                                         max_step=max_step, max_pair_tests=max_pair_tests)
        batch = None
        if mechanical.accepted:
            index = mechanical.result.interactions.index
            if index is not source.interactions.index:
                at = old.at
                for segment in mechanical.segments:
                    at = tuple(value + shift for value, shift in zip(at, segment.delta))
                item = replace(old, at=at)
                batch = self.placement.prepare_batch(index, upserts=(item,))
        self._ensure_current()
        if self._world is not source or self._stamp != stamp:
            raise StalePlacementError('mechanical source changed during preparation')
        plan = object.__new__(GraphicMechanicalPlan)
        for name, value in {'source':self, 'mechanical':mechanical, 'placement_batch':batch,
                            '_stamp':stamp, '_seal':self._seal}.items():
            object.__setattr__(plan,name,value)
        return plan

    def commit(self, plan):
        """Publish the prepared common state, or fail before changing any owner."""
        self._ensure_current()
        if (type(plan) is not GraphicMechanicalPlan or getattr(plan,'source',None) is not self
                or getattr(plan,'_seal',None) is not self._seal):
            raise ValueError('plan was not prepared by this graphic mechanical adapter')
        if plan._stamp != self._stamp:
            raise StalePlacementError('graphic mechanical plan is stale')
        candidate = self._world.commit(plan.mechanical)
        batch = plan.placement_batch
        if batch is None:
            if candidate.interactions.index is not self._world.interactions.index:
                raise ValueError('changed geometry requires a prepared placement batch')
            self._world = candidate
            return candidate
        next_stamp = (self.scene.revision + (1 if batch.scene_patch.changed else 0),
                      self.scene.catalogue.revision)
        self.placement.commit_batch(batch)
        self._world, self._stamp = candidate, next_stamp
        return candidate

    def step(self, body_id, seconds, **options):
        """Prepare and publish if accepted; the returned plan retains its evidence."""
        plan = self.prepare_step(body_id, seconds, **options)
        if plan.accepted:
            self.commit(plan)
        return plan
