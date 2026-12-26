"""Small in-memory execution of prescribed routes, with local prepared changes.

One immutable snapshot owns the current position and the consumed route time.
Pause freezes that time, including a planned wait.  The original RoutePlan and
its index are reused on resume; no command or position history is retained.

The host serializes calls.  Local plan identity protects publication against
stale or foreign preparations; it is not transport deduplication or a security
boundary against host Python code.  There is no obstacle admission, external
effect, mandatory storage, or implicit import of the optional state adapter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from .contracts import ContractError, checked_int
from .locomotion import DurationRule, SpeedRule, _canonical
from .routes import DEFAULT_MAX_STEPS, MAX_ROUTE_STEPS, MoveTo, RoutePlan, WaitFor, plan_route
from .spatial import Point
from .temporal import Clock, Duration, Instant


@dataclass(frozen=True, slots=True, init=False)
class ExecutionState:
    """Current immutable facts; instances are created by the controller only."""

    now: Instant
    position: Point
    mode: str
    revision: int
    route: RoutePlan | None = field(repr=False, hash=False)
    elapsed: Duration | None
    progress: Fraction | None
    phase: str | None
    arrived_at: Instant | None

    def __init__(self, *args, **kwargs):
        raise ContractError("invalid_state", "Execution states are created by their controller")


def _state(now: Instant, position: Point, mode: str, revision: int,
           route: RoutePlan | None = None, elapsed: Duration | None = None,
           progress: Fraction | None = None, phase: str | None = None,
           arrived_at: Instant | None = None) -> ExecutionState:
    """Materialize already-validated current values without a global export."""
    result = object.__new__(ExecutionState)
    for name, value in (("now", now), ("position", position), ("mode", mode),
                        ("revision", revision), ("route", route), ("elapsed", elapsed),
                        ("progress", progress), ("phase", phase), ("arrived_at", arrived_at)):
        object.__setattr__(result, name, value)
    return result


def _with_revision(value: ExecutionState, revision: int) -> ExecutionState:
    return _state(value.now, value.position, value.mode, revision, value.route,
                  value.elapsed, value.progress, value.phase, value.arrived_at)


@dataclass(frozen=True, slots=True, init=False)
class ExecutionPlan:
    """A local preparation tied to one controller and one source snapshot."""

    before: ExecutionState = field(repr=False)
    after: ExecutionState = field(repr=False)
    operation: str
    _owner: object = field(repr=False, compare=False, hash=False)

    def __init__(self, *args, **kwargs):
        raise ContractError("invalid_plan", "Execution plans are prepared by their controller")


def _time(clock: Clock, value: Instant) -> None:
    _canonical(type(value), Instant, "invalid_time")
    if value.clock_id != clock.id:
        raise ContractError("clock_mismatch", "Execution time requires the controller clock")


def _route_clock(clock: Clock, route: RoutePlan) -> None:
    _canonical(type(route), RoutePlan, "invalid_plan")
    if route.start.clock_id != clock.id:
        raise ContractError("clock_mismatch", "The route requires the controller clock")
    for step in route.steps:
        if type(step) is MoveTo:
            selected = step.rule if step.rule is not None else route.rule
            if type(selected) is SpeedRule and selected.clock != clock:
                raise ContractError("clock_conflict", "An effective speed rule redefines the controller clock")


def _project(value: ExecutionState, at: Instant) -> ExecutionState:
    """Project a validated monotone date, keeping revision unchanged for now."""
    if at == value.now:
        return value
    if value.mode != "running":
        return _state(at, value.position, value.mode, value.revision, value.route,
                      value.elapsed, value.progress, value.phase, value.arrived_at)
    route, elapsed = value.route, value.elapsed.ticks
    remaining = route.duration.ticks - elapsed
    delta = at.ticks - value.now.ticks
    if delta >= remaining:
        arrived = Instant(at.clock_id, value.now.ticks + remaining)
        return _state(at, route.destination, "arrived", value.revision,
                      progress=Fraction(1), phase="arrived", arrived_at=arrived)
    consumed = elapsed + delta
    sample = route.sample(Instant(at.clock_id, route.start.ticks + consumed))
    return _state(at, sample.position, "running", value.revision, route,
                  Duration(at.clock_id, consumed), sample.progress, sample.status)


class RouteExecution:
    """An optional position owner for one prescribed, unobstructed route.

    ``state`` is passive.  A prepare method creates a candidate without
    publication; a matching ``commit`` installs its complete snapshot.
    Immediate repetition of that same plan is harmless while its result is
    still current.  A recreated request is a new request, not a replay token.
    """

    __slots__ = ("_clock", "_max_steps", "_state", "_token")

    def __init__(self, clock: Clock, position: Point, *, now: Instant | None = None,
                 max_steps: int = DEFAULT_MAX_STEPS):
        _canonical(type(self), RouteExecution, "invalid_execution")
        _canonical(type(clock), Clock, "invalid_clock")
        _canonical(type(position), Point, "invalid_point")
        checked_int(max_steps, "execution.max_steps", 0, MAX_ROUTE_STEPS)
        now = clock.instant(0) if now is None else now
        _time(clock, now)
        self._clock, self._max_steps, self._token = clock, max_steps, object()
        self._state = _state(now, position, "idle", 0)

    @property
    def clock(self) -> Clock:
        return self._clock

    @property
    def max_steps(self) -> int:
        return self._max_steps

    @property
    def state(self) -> ExecutionState:
        return self._state

    def _begin(self, at: Instant | None, expected_revision: int | None, *, default_now: bool = True):
        _canonical(type(self), RouteExecution, "invalid_execution")
        before = self._state
        if expected_revision is not None:
            checked_int(expected_revision, "execution.expected_revision", 0)
            if expected_revision != before.revision:
                raise ContractError("revision_conflict", "The observed execution revision is no longer current")
        at = before.now if at is None and default_now else at
        _time(self._clock, at)
        if at.ticks < before.now.ticks:
            raise ContractError("time_reversal", "Execution cannot move its current time backwards")
        return before, _project(before, at)

    def _prepare(self, before: ExecutionState, candidate: ExecutionState,
                 operation: str) -> ExecutionPlan:
        if candidate == before:
            after = before
        else:
            revision = checked_int(before.revision + 1, "execution.revision", 0)
            after = _with_revision(candidate, revision)
        result = object.__new__(ExecutionPlan)
        for name, value in (("before", before), ("after", after),
                            ("operation", operation), ("_owner", self._token)):
            object.__setattr__(result, name, value)
        return result

    def prepare_advance(self, at: Instant, *, expected_revision: int | None = None) -> ExecutionPlan:
        before, candidate = self._begin(at, expected_revision, default_now=False)
        return self._prepare(before, candidate, "advance")

    def _new_route(self, candidate: ExecutionState, steps, rule, *, paused: bool) -> ExecutionState:
        route = plan_route(candidate.position, steps, candidate.now, rule, max_steps=self._max_steps)
        _route_clock(self._clock, route)
        if route.duration.ticks == 0:
            return _state(candidate.now, route.destination, "arrived", candidate.revision,
                          progress=Fraction(1), phase="arrived", arrived_at=candidate.now)
        sample = route.sample(route.start)
        return _state(candidate.now, sample.position, "paused" if paused else "running",
                      candidate.revision, route, Duration(self._clock.id, 0), sample.progress, sample.status)

    def prepare_start(self, steps: list[MoveTo | WaitFor] | tuple[MoveTo | WaitFor, ...],
                      rule: DurationRule | SpeedRule | None = None, *, at: Instant | None = None,
                      expected_revision: int | None = None) -> ExecutionPlan:
        before, candidate = self._begin(at, expected_revision)
        if candidate.mode in {"running", "paused"}:
            raise ContractError("already_active", "Replace an active route explicitly")
        candidate = self._new_route(candidate, steps, rule, paused=False)
        return self._prepare(before, candidate, "start")

    def prepare_replace(self, steps: list[MoveTo | WaitFor] | tuple[MoveTo | WaitFor, ...],
                        rule: DurationRule | SpeedRule | None = None, *, at: Instant | None = None,
                        expected_revision: int | None = None) -> ExecutionPlan:
        before, candidate = self._begin(at, expected_revision)
        candidate = self._new_route(candidate, steps, rule, paused=candidate.mode == "paused")
        return self._prepare(before, candidate, "replace")

    def prepare_pause(self, *, at: Instant | None = None,
                      expected_revision: int | None = None) -> ExecutionPlan:
        before, candidate = self._begin(at, expected_revision)
        if candidate.mode == "running":
            candidate = _state(candidate.now, candidate.position, "paused", candidate.revision,
                               candidate.route, candidate.elapsed, candidate.progress, candidate.phase)
        return self._prepare(before, candidate, "pause")

    def prepare_resume(self, *, at: Instant | None = None,
                       expected_revision: int | None = None) -> ExecutionPlan:
        before, candidate = self._begin(at, expected_revision)
        if candidate.mode in {"idle", "stopped"}:
            raise ContractError("invalid_transition", "There is no suspended route to resume")
        if candidate.mode == "paused":
            remaining = candidate.route.duration.ticks - candidate.elapsed.ticks
            checked_int(candidate.now.ticks + remaining, "execution.finish", 0)
            candidate = _state(candidate.now, candidate.position, "running", candidate.revision,
                               candidate.route, candidate.elapsed, candidate.progress, candidate.phase)
        return self._prepare(before, candidate, "resume")

    def prepare_stop(self, *, at: Instant | None = None,
                     expected_revision: int | None = None) -> ExecutionPlan:
        before, candidate = self._begin(at, expected_revision)
        if candidate.mode in {"running", "paused"}:
            candidate = _state(candidate.now, candidate.position, "stopped", candidate.revision)
        return self._prepare(before, candidate, "stop")

    def commit(self, plan: ExecutionPlan) -> ExecutionState:
        _canonical(type(self), RouteExecution, "invalid_execution")
        _canonical(type(plan), ExecutionPlan, "invalid_plan")
        if plan._owner is not self._token:
            raise ContractError("foreign_plan", "The plan belongs to another execution instance")
        if self._state is plan.before:
            self._state = plan.after
        elif self._state is not plan.after:
            raise ContractError("stale_plan", "The source and result of this plan are no longer current")
        return self._state

    def advance(self, at: Instant, *, expected_revision: int | None = None) -> ExecutionState:
        return self.commit(self.prepare_advance(at, expected_revision=expected_revision))

    def start(self, steps, rule=None, *, at=None, expected_revision=None) -> ExecutionState:
        return self.commit(self.prepare_start(steps, rule, at=at, expected_revision=expected_revision))

    def replace(self, steps, rule=None, *, at=None, expected_revision=None) -> ExecutionState:
        return self.commit(self.prepare_replace(steps, rule, at=at, expected_revision=expected_revision))

    def pause(self, *, at=None, expected_revision=None) -> ExecutionState:
        return self.commit(self.prepare_pause(at=at, expected_revision=expected_revision))

    def resume(self, *, at=None, expected_revision=None) -> ExecutionState:
        return self.commit(self.prepare_resume(at=at, expected_revision=expected_revision))

    def stop(self, *, at=None, expected_revision=None) -> ExecutionState:
        return self.commit(self.prepare_stop(at=at, expected_revision=expected_revision))


def _restore_execution(clock: Clock, now: Instant, position: Point, mode: str, revision: int,
                       route: RoutePlan | None, elapsed: Duration | None,
                       arrived_at: Instant | None, *, max_steps: int) -> RouteExecution:
    """Validate typed checkpoint fields for the optional adapter, without replay."""
    result = RouteExecution(clock, position, now=now, max_steps=max_steps)
    checked_int(revision, "execution.revision", 0)
    if type(mode) is not str or mode not in {"idle", "running", "paused", "arrived", "stopped"}:
        raise ContractError("invalid_state", "Unknown execution mode")
    progress = phase = None
    if mode in {"running", "paused"}:
        _canonical(type(route), RoutePlan, "invalid_state")
        _canonical(type(elapsed), Duration, "invalid_state")
        if arrived_at is not None:
            raise ContractError("invalid_state", "An active route has no committed arrival")
        _route_clock(clock, route)
        if elapsed.clock_id != clock.id:
            raise ContractError("clock_mismatch", "Elapsed route time requires the controller clock")
        if len(route.steps) > max_steps:
            raise ContractError("route_budget_exceeded", "The route exceeds this host's step budget")
        if elapsed.ticks >= route.duration.ticks:
            raise ContractError("invalid_state", "An active route must be unfinished")
        virtual = route.start.ticks + elapsed.ticks
        if virtual > now.ticks:
            raise ContractError("invalid_state", "Consumed route time cannot exceed elapsed clock time")
        sample = route.sample(Instant(clock.id, virtual))
        if sample.position != position:
            raise ContractError("invalid_state", "The stored position disagrees with route progress")
        if mode == "running":
            checked_int(now.ticks + route.duration.ticks - elapsed.ticks, "execution.finish", 0)
        progress, phase = sample.progress, sample.status
    else:
        if route is not None or elapsed is not None:
            raise ContractError("invalid_state", "An inactive state must release its route")
        if mode == "arrived":
            _canonical(type(arrived_at), Instant, "invalid_state")
            _time(clock, arrived_at)
            if arrived_at.ticks > now.ticks:
                raise ContractError("invalid_state", "Arrival cannot be after current time")
            progress, phase = Fraction(1), "arrived"
        elif arrived_at is not None:
            raise ContractError("invalid_state", "Idle and stopped states have no arrival")
    result._state = _state(now, position, mode, revision, route, elapsed, progress, phase, arrived_at)
    return result
