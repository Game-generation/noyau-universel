"""Optional blocking admission of prescribed dated routes (C04c.4).

One host-serialized owner publishes execution and occupation together. The
route point is the position authority; the whole occupant is its derived
metric enclosure, computed from an immutable anchor, never accumulated.
No pathfinding, simultaneous movers, pushing, damage, storage or UI here.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import islice

from .contracts import ContractError, checked_int
from .interactions import InteractionWorld
from .motion import MotionReport, _outward, _sweep_rational_parts
from .occupancy import Bounds, Occupant, OverlapReport
from .route_execution import ExecutionPlan, ExecutionState, RouteExecution, _restore_execution
from .routes import MAX_ROUTE_STEPS
from .spatial import Point
from .temporal import Instant
from .values import Unit


MODEL = "prescribed-route/block/v1"


def _copy_execution(controller):
    if type(controller) is not RouteExecution:
        raise ContractError("invalid_execution", "Expected an exact RouteExecution")
    s = controller.state
    return _restore_execution(controller.clock, s.now, s.position, s.mode, s.revision,
                              s.route, s.elapsed, s.arrived_at, max_steps=controller.max_steps)


@dataclass(frozen=True, slots=True)
class SpatialAnchor:
    """Explicit correspondence between a route point and one metric occupant.

    The point's unit is declared to be the metre by the host. Its frame maps
    to the occupant's named occupancy frame, with the same axes and origin
    convention. In 2D, translation is XY only; all original Z bounds remain.
    The reference point need not be the occupant's lower corner.
    """

    point: Point
    occupant: Occupant

    def __post_init__(self):
        if type(self) is not SpatialAnchor or type(self.point) is not Point or type(self.occupant) is not Occupant:
            raise ContractError("invalid_anchor", "Expected an exact point and occupant")

    def _offset(self, point):
        if type(point) is not Point:
            raise ContractError("invalid_point", "Expected an exact Point")
        if point.frame != self.point.frame:
            raise ContractError("frame_mismatch", "Point requires the anchor's frame")
        if point.unit != self.point.unit:
            raise ContractError("unit_mismatch", "Point requires the declared metre unit")
        if len(point.coordinates) != len(self.point.coordinates):
            raise ContractError("dimension_mismatch", "Point requires the anchor's dimensions")
        offset = tuple(a - b for a, b in zip(point.coordinates, self.point.coordinates))
        return offset if len(offset) == 3 else offset + (Fraction(0),)

    def _parts_at(self, point):
        offset = self._offset(point)
        return tuple((tuple(Fraction(v) + d for v, d in zip(part.lower, offset)),
                      tuple(Fraction(v) + d for v, d in zip(part.upper, offset)))
                     for part in self.occupant.parts)

    def project(self, point):
        """Conservative whole-occupant enclosure at an exact route position."""
        if point == self.point and type(point) is Point:
            return self.occupant
        parts = tuple(Bounds(tuple(_outward(v, lower=True) for v in low),
                             tuple(_outward(v, lower=False) for v in high))
                      for low, high in self._parts_at(point))
        return Occupant(self.occupant.id, parts, self.occupant.category, self.occupant.frame)


@dataclass(frozen=True, slots=True)
class RoutePortion:
    """One actually traversed positive-duration part of an original segment.

    Dates are actual controller dates, not the virtual original route dates.
    A wait has identical origin/destination; zero-duration steps need no sweep.
    """

    segment_index: int
    start: Instant
    finish: Instant
    origin: Point
    destination: Point

    @property
    def moving(self):
        return self.origin != self.destination


def _portions(plan):
    """Read only the crossed original segments, including a partial first/last."""
    before = plan.before
    if before.mode != "running":
        return
    route = before.route
    left = route.start.ticks + before.elapsed.ticks
    right = min(route.finish.ticks, left + plan.after.now.ticks - before.now.ticks)
    if right <= left:
        return
    clock_id = before.now.clock_id
    for i in range(bisect_right(route._ends, left), len(route.segments)):
        segment = route.segments[i]
        a, b = max(left, segment.start.ticks), min(right, segment.finish.ticks)
        if b > a:
            yield RoutePortion(i, Instant(clock_id, before.now.ticks + a - left),
                               Instant(clock_id, before.now.ticks + b - left),
                               segment.sample(Instant(clock_id, a)).position,
                               segment.sample(Instant(clock_id, b)).position)
        if segment.finish.ticks >= right:
            break


@dataclass(frozen=True, slots=True)
class PortionCheck:
    portion: RoutePortion
    motion: MotionReport | None
    endpoint: OverlapReport | None
    reason: str


@dataclass(frozen=True, slots=True, eq=False)
class SpatialExecutionState:
    execution: ExecutionState
    world: InteractionWorld
    revision: int

    @property
    def position(self):
        return self.execution.position


@dataclass(frozen=True, slots=True, init=False, eq=False)
class SpatialExecutionPlan:
    before: SpatialExecutionState = field(repr=False)
    after: SpatialExecutionState | None = field(repr=False)
    operation: str
    reason: str
    checks: tuple[PortionCheck, ...]
    pair_tests: int
    _execution_plan: ExecutionPlan = field(repr=False)
    _owner: object = field(repr=False)

    def __init__(self, *args, **kwargs):
        raise ContractError("invalid_plan", "Spatial execution plans are prepared by their owner")

    @property
    def accepted(self):
        return self.after is not None


def _plan(owner, before, execution, *, after=None, reason, checks=(), pair_tests=0):
    result = object.__new__(SpatialExecutionPlan)
    for name, value in (("before", before), ("after", after),
                        ("operation", execution.operation), ("reason", reason),
                        ("checks", tuple(checks)), ("pair_tests", pair_tests),
                        ("_execution_plan", execution), ("_owner", owner)):
        object.__setattr__(result, name, value)
    return result


class SpatialRouteExecution:
    """Own a route controller and its immutable blocking occupation snapshot.

    Construct from an independent controller, copied without taking its
    ownership or exporting its state. The host declares its metre unit and
    the current shape/point correspondence. Reattachment may supply the same
    original anchor to avoid numeric drift after an optional checkpoint.
    Other occupants are stationary during one prepared operation. All crossed
    portions share a budget; no prefix is published on refusal.
    """

    __slots__ = ("_controller", "_anchor", "_state", "_token")

    def __init__(self, controller, world, actor_id, *, metre, anchor=None):
        if type(self) is not SpatialRouteExecution:
            raise ContractError("invalid_execution", "Expected an exact SpatialRouteExecution")
        if type(world) is not InteractionWorld:
            raise TypeError("world must be an InteractionWorld")
        copy = _copy_execution(controller)
        if type(metre) is not Unit or copy.state.position.unit != metre:
            raise ContractError("unit_mismatch", "Declare the same metre unit as the route position")
        try:
            actor = world.index.get(actor_id)
        except KeyError:
            raise ContractError("unknown_actor", "The attached occupant must exist") from None
        if anchor is None:
            anchor = SpatialAnchor(copy.state.position, actor)
        if type(anchor) is not SpatialAnchor or anchor.occupant.id != actor.id:
            raise ContractError("invalid_anchor", "Anchor must refer to the attached occupant")
        if anchor.project(copy.state.position) != actor:
            raise ContractError("pose_mismatch", "Occupant does not match the anchor at the current position")
        self._controller, self._anchor, self._token = copy, anchor, object()
        self._state = SpatialExecutionState(copy.state, world, 0)

    @property
    def state(self):
        return self._state

    @property
    def anchor(self):
        return self._anchor

    @property
    def clock(self):
        return self._controller.clock

    def detached_execution(self):
        """Explicit independent controller copy, e.g. for optional C04c.3 export."""
        return _copy_execution(self._controller)

    def _check_revision(self, expected):
        if expected is not None:
            checked_int(expected, "spatial_execution.expected_revision", 0)
            if expected != self._state.revision:
                raise ContractError("revision_conflict", "The spatial execution revision is no longer current")

    def set_world(self, world, *, expected_revision=None):
        """Adopt changed obstacles/profiles, not a competing pose.

        The actor must retain exactly its projected shape and identity. This
        operation is a host boundary, not a placement or teleport command.
        """
        self._check_revision(expected_revision)
        before = self._state
        if type(world) is not InteractionWorld:
            raise TypeError("world must be an InteractionWorld")
        if world is before.world:
            return before
        expected = self._anchor.project(before.position)
        try:
            actual = world.index.get(expected.id)
        except KeyError:
            raise ContractError("pose_mismatch", "World update cannot remove the attached occupant") from None
        if world.index.frame != expected.frame or actual != expected:
            raise ContractError("pose_mismatch", "World update cannot relocate or replace the attached occupant")
        revision = checked_int(before.revision + 1, "spatial_execution.revision", 0)
        self._state = SpatialExecutionState(before.execution, world, revision)
        return self._state

    def _prepare(self, operation, *args, expected_revision=None,
                 max_pair_tests=None, max_portions=None, **options):
        self._check_revision(expected_revision)
        before = self._state
        world, index = before.world, before.world.index
        budget = index.max_pair_tests if max_pair_tests is None else checked_int(
            max_pair_tests, "spatial_execution.max_pair_tests", 0, index.max_pair_tests)
        limit = self._controller.max_steps if max_portions is None else checked_int(
            max_portions, "spatial_execution.max_portions", 0, MAX_ROUTE_STEPS)
        execution = getattr(self._controller, "prepare_" + operation)(*args, **options)
        if execution.before is not before.execution:
            raise ContractError("pose_mismatch", "Execution and occupation owners disagree")
        portions = tuple(islice(_portions(execution), limit + 1))
        if len(portions) > limit:
            return _plan(self._token, before, execution, reason="portion_budget_exhausted")
        actor_id = self._anchor.occupant.id
        checks, used = [], 0
        final = index.get(actor_id)

        def refuse(reason):
            return _plan(self._token, before, execution, reason=reason,
                         checks=checks, pair_tests=used)

        for portion in portions:
            if not portion.moving:
                checks.append(PortionCheck(portion, None, None, "stationary"))
                continue
            if not world.profile(actor_id).can_move:
                checks.append(PortionCheck(portion, None, None, "movement_disabled"))
                return refuse("movement_disabled")
            exact = self._anchor._parts_at(portion.origin)
            a, b = self._anchor._offset(portion.origin), self._anchor._offset(portion.destination)
            relative = tuple(y - x for x, y in zip(a, b))
            motion = _sweep_rational_parts(index, exact, relative, frame=final.frame,
                                           exclude_id=actor_id, budget=budget - used)
            used += motion.pair_tests
            reason = motion.reason if not motion.complete else "blocked_contact" if motion.contacts else None
            if reason is not None:
                checks.append(PortionCheck(portion, motion, None, reason))
                return refuse(reason)
            final = self._anchor.project(portion.destination)
            endpoint = index.query(final.parts, frame=final.frame, exclude_id=actor_id,
                                   max_pair_tests=budget - used)
            used += endpoint.pair_tests
            reason = endpoint.reason if not endpoint.complete else "final_overlap" if endpoint.ids else None
            checks.append(PortionCheck(portion, motion, endpoint, reason or "allowed"))
            if reason is not None:
                return refuse(reason)

        # The route may have arrived, stopped or been replaced, discarding its
        # old definition. Its *reached* point must nevertheless be the end of
        # the checked prefix (or unchanged if no movement occurred).
        reached = portions[-1].destination if portions else before.position
        if reached != execution.after.position:
            raise ContractError("pose_mismatch", "Checked portions do not match the reached position")
        if final != index.get(actor_id):
            try:
                world = world.with_occupant(final)
            except ValueError as error:
                if "unknown_region" in str(error):
                    return refuse("unknown_region")
                if "capacity" in str(error):
                    return refuse("capacity_exceeded")
                raise
        if execution.after is before.execution and world is before.world:
            after = before
        else:
            revision = checked_int(before.revision + 1, "spatial_execution.revision", 0)
            after = SpatialExecutionState(execution.after, world, revision)
        return _plan(self._token, before, execution, after=after, reason="allowed",
                     checks=checks, pair_tests=used)

    def prepare_advance(self, at, **options):
        return self._prepare("advance", at, **options)

    def prepare_start(self, steps, rule=None, **options):
        return self._prepare("start", steps, rule, **options)

    def prepare_replace(self, steps, rule=None, **options):
        return self._prepare("replace", steps, rule, **options)

    def prepare_pause(self, **options):
        return self._prepare("pause", **options)

    def prepare_resume(self, **options):
        return self._prepare("resume", **options)

    def prepare_stop(self, **options):
        return self._prepare("stop", **options)

    def commit(self, plan):
        if type(plan) is not SpatialExecutionPlan:
            raise ContractError("invalid_plan", "Expected a SpatialExecutionPlan")
        if plan._owner is not self._token:
            raise ContractError("foreign_plan", "Plan belongs to another spatial execution")
        if not plan.accepted:
            raise ContractError("refused_plan", "A refused operation has no state to commit")
        if self._state is plan.before:
            # Serialized host calls; no callback, external write or fallible
            # geometry follows the private controller publication.
            self._controller.commit(plan._execution_plan)
            self._state = plan.after
        elif self._state is not plan.after:
            raise ContractError("stale_plan", "The source and result are no longer current")
        return self._state

    def _apply(self, plan):
        if plan.accepted:
            self.commit(plan)
        return plan

    def advance(self, at, **options):
        return self._apply(self.prepare_advance(at, **options))

    def start(self, steps, rule=None, **options):
        return self._apply(self.prepare_start(steps, rule, **options))

    def replace(self, steps, rule=None, **options):
        return self._apply(self.prepare_replace(steps, rule, **options))

    def pause(self, **options):
        return self._apply(self.prepare_pause(**options))

    def resume(self, **options):
        return self._apply(self.prepare_resume(**options))

    def stop(self, **options):
        return self._apply(self.prepare_stop(**options))
