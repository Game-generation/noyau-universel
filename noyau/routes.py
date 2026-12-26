"""Pure prescribed routes made of whole segments and explicit waits.

A route chooses neither its waypoints nor a position owner.  It prepares a
bounded sequence once and samples one segment by a temporal index.  Reading
does not execute crossed steps, advance a clock or retain a history.

Export is optional and contains only the supplied definition.  A valid route
may exceed the global JSON budget: this refuses its explicit export, not its
ordinary use.  The segment values retain the checks of C04c.1.  No file,
journal, event queue or automatic checkpoint is involved.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from fractions import Fraction

from . import codec
from .contracts import ContractError, checked_int, require_fields
from .locomotion import (
    DurationRule, MovePlan, SpeedRule, _canonical, _rule_from_wire,
)
from .spatial import Point
from .temporal import Duration, Instant
from .values import _exact_fraction


WIRE_VERSION = 1
DEFAULT_MAX_STEPS = 256
MAX_ROUTE_STEPS = 16_384


def _record(value: object) -> dict:
    codec.dumps(value)
    row = require_fields(value, {"schema", "version", "origin", "start", "rule", "steps"}, "route plan")
    if type(row["schema"]) is not str or row["schema"] != "noyau.route_plan":
        raise ContractError("unsupported_schema", "Expected schema noyau.route_plan")
    if type(row["version"]) is not int or row["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", "Unsupported version of noyau.route_plan")
    return row


def _optional_rule(value: object) -> None:
    if value is not None and type(value) not in (DurationRule, SpeedRule):
        raise ContractError("invalid_rule", "Expected a DurationRule, SpeedRule or None")


def _step_budget(count: int, maximum: int) -> None:
    checked_int(maximum, "route.max_steps", 0, MAX_ROUTE_STEPS)
    if count > maximum:
        raise ContractError("route_budget_exceeded", "The supplied route exceeds the host step budget")


@dataclass(frozen=True, slots=True)
class MoveTo:
    """One supplied destination, with an optional rule overriding the route's."""

    destination: Point
    rule: DurationRule | SpeedRule | None = None

    def __post_init__(self) -> None:
        _canonical(type(self), MoveTo, "invalid_step")
        _canonical(type(self.destination), Point, "invalid_point")
        _optional_rule(self.rule)


@dataclass(frozen=True, slots=True)
class WaitFor:
    """Stay at the preceding position for this explicit logical duration."""

    duration: Duration

    def __post_init__(self) -> None:
        _canonical(type(self), WaitFor, "invalid_step")
        _canonical(type(self.duration), Duration, "invalid_duration")


def _step_to_wire(step: MoveTo | WaitFor) -> dict:
    if type(step) is MoveTo:
        return {"kind": "move", "destination": step.destination.to_wire(),
                "rule": None if step.rule is None else step.rule.to_wire()}
    return {"kind": "wait", "duration": step.duration.to_wire()}


def _step_from_wire(value: object) -> MoveTo | WaitFor:
    if type(value) is not dict or type(value.get("kind")) is not str:
        raise ContractError("invalid_step", "A route step requires a named plain record")
    if value["kind"] == "move":
        row = require_fields(value, {"kind", "destination", "rule"}, "move step")
        rule = None if row["rule"] is None else _rule_from_wire(row["rule"])
        return MoveTo(Point.from_wire(row["destination"]), rule)
    if value["kind"] == "wait":
        row = require_fields(value, {"kind", "duration"}, "wait step")
        return WaitFor(Duration.from_wire(row["duration"]))
    raise ContractError("invalid_step", "Unknown route step kind")


@dataclass(frozen=True, slots=True)
class RouteSample:
    """A derived view; global progress is elapsed time, not covered distance.

    The active step uses a zero-based index and its own temporal progress.
    Pending and arrived views have no active step.  Neither an arrival nor
    an omitted zero-duration step is an execution receipt.
    """

    at: Instant
    position: Point
    progress: Fraction
    status: str
    step_index: int | None
    step_progress: Fraction | None

    def __post_init__(self) -> None:
        _canonical(type(self), RouteSample, "invalid_sample")
        _canonical(type(self.at), Instant, "invalid_time")
        _canonical(type(self.position), Point, "invalid_point")
        progress = _exact_fraction(self.progress, "route_sample.progress")
        if type(self.status) is not str or self.status not in {"pending", "moving", "waiting", "arrived"}:
            raise ContractError("invalid_sample", "Unknown route status")
        if not 0 <= progress <= 1:
            raise ContractError("invalid_sample", "Route progress must be between zero and one")
        if self.status in {"moving", "waiting"}:
            checked_int(self.step_index, "route_sample.step_index", 0, MAX_ROUTE_STEPS - 1)
            step_progress = _exact_fraction(self.step_progress, "route_sample.step_progress")
            if progress >= 1 or not 0 <= step_progress < 1:
                raise ContractError("invalid_sample", "An active route and step must be unfinished")
            object.__setattr__(self, "step_progress", step_progress)
        elif (self.step_index is not None or self.step_progress is not None
              or (self.status == "pending" and progress != 0)
              or (self.status == "arrived" and progress != 1)):
            raise ContractError("invalid_sample", "Route status and active step disagree")
        object.__setattr__(self, "progress", progress)


@dataclass(frozen=True, slots=True, init=False)
class RoutePlan:
    """One immutable, bounded route, without execution or mandatory export.

    Steps are a plain list or tuple of MoveTo and WaitFor values, copied to
    an immutable tuple.  ``rule`` supplies only moves without an override;
    a common DurationRule applies to EACH such move, not the whole route.
    A wait always uses its own duration.  The host budget is an admission
    condition and is deliberately absent from the stored definition.

    Construction prepares all segments or raises before returning a plan.
    Sampling uses half-open active intervals [start, finish).  At a boundary
    the next positive-duration step wins, including after any zero-duration
    steps.  An empty or all-zero route arrives at its start instant.
    """

    origin: Point
    steps: tuple[MoveTo | WaitFor, ...]
    start: Instant
    rule: DurationRule | SpeedRule | None
    segments: tuple[MovePlan, ...] = field(repr=False, compare=False, hash=False)
    destination: Point
    finish: Instant
    duration: Duration
    _ends: tuple[int, ...] = field(repr=False, compare=False, hash=False)

    def __init__(self, origin: Point, steps: list[MoveTo | WaitFor] | tuple[MoveTo | WaitFor, ...],
                 start: Instant, rule: DurationRule | SpeedRule | None = None, *,
                 max_steps: int = DEFAULT_MAX_STEPS):
        _canonical(type(self), RoutePlan, "invalid_plan")
        _canonical(type(origin), Point, "invalid_point")
        _canonical(type(start), Instant, "invalid_time")
        _optional_rule(rule)
        if type(steps) not in (list, tuple):
            raise ContractError("invalid_steps", "Supply a bounded plain list or tuple of steps")
        _step_budget(len(steps), max_steps)
        source_steps = tuple(steps)
        prepared = []
        position, instant = origin, start
        speed_clock = None
        for step in source_steps:
            if type(step) is MoveTo:
                selected = step.rule if step.rule is not None else rule
                if selected is None:
                    raise ContractError("missing_rule", "A move requires an override or common route rule")
                destination = step.destination
                if type(selected) is SpeedRule:
                    if selected.clock.id != start.clock_id:
                        raise ContractError("clock_mismatch", "Movement rules require the route clock")
                    if speed_clock is not None and selected.clock != speed_clock:
                        raise ContractError("clock_conflict", "Effective speed rules disagree about the same clock")
                    speed_clock = selected.clock
            elif type(step) is WaitFor:
                selected = DurationRule(step.duration)
                destination = position
            else:
                raise ContractError("invalid_step", "Expected a MoveTo or WaitFor value")
            segment = MovePlan(position, destination, instant, selected)
            prepared.append(segment)
            position, instant = segment.destination, segment.finish
        segments = tuple(prepared)
        duration = Duration(start.clock_id, instant.ticks - start.ticks)
        for name, value in (("origin", origin), ("steps", source_steps), ("start", start),
                            ("rule", rule), ("segments", segments), ("destination", position),
                            ("finish", instant), ("duration", duration),
                            ("_ends", tuple(segment.finish.ticks for segment in segments))):
            object.__setattr__(self, name, value)

    def sample(self, at: Instant) -> RouteSample:
        """Calculate one date without replaying, executing or recording steps."""
        _canonical(type(self), RoutePlan, "invalid_plan")
        _canonical(type(at), Instant, "invalid_time")
        if at.clock_id != self.start.clock_id:
            raise ContractError("clock_mismatch", "Sample time belongs to another clock")
        if at.ticks < self.start.ticks:
            return RouteSample(at, self.origin, Fraction(0), "pending", None, None)
        if at.ticks >= self.finish.ticks:
            return RouteSample(at, self.destination, Fraction(1), "arrived", None, None)
        index = bisect_right(self._ends, at.ticks)
        segment = self.segments[index]
        part = segment.sample(at)
        status = "waiting" if segment.origin.coordinates == segment.destination.coordinates else "moving"
        progress = Fraction(at.ticks - self.start.ticks, self.duration.ticks)
        return RouteSample(at, part.position, progress, status, index, part.progress)

    def to_wire(self) -> dict:
        """Explicitly export inputs, rejecting only this export if too large."""
        _canonical(type(self), RoutePlan, "invalid_plan")
        result = {"schema": "noyau.route_plan", "version": WIRE_VERSION,
                  "origin": self.origin.to_wire(), "start": self.start.to_wire(),
                  "rule": None if self.rule is None else self.rule.to_wire(),
                  "steps": [_step_to_wire(step) for step in self.steps]}
        codec.dumps(result)
        return result

    @classmethod
    def from_wire(cls, value: object, *, max_steps: int = DEFAULT_MAX_STEPS) -> RoutePlan:
        """Restore a definition using this host's budget, rebuilding its index."""
        _canonical(cls, RoutePlan, "invalid_plan")
        row = _record(value)
        if type(row["steps"]) is not list:
            raise ContractError("invalid_steps", "A stored route requires a plain JSON list")
        _step_budget(len(row["steps"]), max_steps)
        rule = None if row["rule"] is None else _rule_from_wire(row["rule"])
        return cls(Point.from_wire(row["origin"]), tuple(_step_from_wire(step) for step in row["steps"]),
                   Instant.from_wire(row["start"]), rule, max_steps=max_steps)


def plan_route(origin: Point, steps: list[MoveTo | WaitFor] | tuple[MoveTo | WaitFor, ...],
               start: Instant, rule: DurationRule | SpeedRule | None = None, *,
               max_steps: int = DEFAULT_MAX_STEPS) -> RoutePlan:
    """Prepare a supplied route, without a world mutation or automatic save."""
    return RoutePlan(origin, steps, start, rule, max_steps=max_steps)
