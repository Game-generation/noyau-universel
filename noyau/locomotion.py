"""Prescribed, dated straight segments under two small movement rules.

A plan describes coordinates over logical time; it does not own or publish a
pose, query obstacles, choose a path, integrate forces or run an agent.  The
same analytic segment can be sampled independently of animation frequency.
Coordinates use the Euclidean metric in the supplied common frame and unit.

Public exact values follow the existing signed 64-bit rational/tick profile.
Intermediate differences and squares use Python integers so valid endpoints
are not rejected merely because their difference needs a wider integer.
An interior point outside the portable rational profile is refused explicitly;
it is never rounded to a grid or a floating-point approximation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from math import isqrt

from . import codec
from .contracts import ContractError, checked_int, require_fields
from .spatial import Point
from .temporal import Clock, Duration, Instant
from .values import _compatible_units, _exact_fraction, _fraction_from_wire, _fraction_to_wire


WIRE_VERSION = 1


def _record(value: object, schema: str, fields: set[str]) -> dict:
    codec.dumps(value)
    row = require_fields(value, fields | {"schema", "version"}, schema)
    if type(row["schema"]) is not str or row["schema"] != schema:
        raise ContractError("unsupported_schema", f"Expected schema {schema}")
    if type(row["version"]) is not int or row["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", f"Unsupported version of {schema}")
    return row


def _canonical(actual: type, expected: type, code: str) -> None:
    if actual is not expected:
        raise ContractError(code, f"Expected the exact {expected.__name__} type")


@dataclass(frozen=True, slots=True)
class DurationRule:
    """Use a declared number of logical ticks, without requiring seconds."""

    duration: Duration

    def __post_init__(self) -> None:
        _canonical(type(self), DurationRule, "invalid_rule")
        _canonical(type(self.duration), Duration, "invalid_duration")
        codec.dumps(self.to_wire())

    def to_wire(self) -> dict:
        _canonical(type(self), DurationRule, "invalid_rule")
        return {"schema": "noyau.locomotion_duration_rule", "version": WIRE_VERSION,
                "duration": self.duration.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> DurationRule:
        _canonical(cls, DurationRule, "invalid_rule")
        row = _record(value, "noyau.locomotion_duration_rule", {"duration"})
        return cls(Duration.from_wire(row["duration"]))


@dataclass(frozen=True, slots=True)
class SpeedRule:
    """A positive maximum in coordinate units per second.

    The declared clock must provide a positive quantum in seconds.  Arrival
    uses the smallest whole number of ticks covering Euclidean distance at
    this maximum.  Rounding the arrival upwards makes the segment's constant
    effective speed no greater than ``maximum``.  No unit conversion occurs.
    """

    clock: Clock
    maximum: Fraction

    def __post_init__(self) -> None:
        _canonical(type(self), SpeedRule, "invalid_rule")
        _canonical(type(self.clock), Clock, "invalid_clock")
        if self.clock.quantum_seconds is None:
            raise ContractError("no_time_scale", "A speed rule requires seconds per clock tick")
        maximum = _exact_fraction(self.maximum, "speed.maximum")
        if maximum <= 0:
            raise ContractError("invalid_speed", "Maximum speed must be strictly positive")
        object.__setattr__(self, "maximum", maximum)
        codec.dumps(self.to_wire())

    def to_wire(self) -> dict:
        _canonical(type(self), SpeedRule, "invalid_rule")
        return {"schema": "noyau.locomotion_speed_rule", "version": WIRE_VERSION,
                "clock": self.clock.to_wire(), "maximum": _fraction_to_wire(self.maximum)}

    @classmethod
    def from_wire(cls, value: object) -> SpeedRule:
        _canonical(cls, SpeedRule, "invalid_rule")
        row = _record(value, "noyau.locomotion_speed_rule", {"clock", "maximum"})
        return cls(Clock.from_wire(row["clock"]), _fraction_from_wire(row["maximum"], "speed.maximum"))


def _rule_from_wire(value: object) -> DurationRule | SpeedRule:
    if type(value) is not dict:
        raise ContractError("invalid_rule", "A rule requires a plain JSON record")
    if value.get("schema") == "noyau.locomotion_duration_rule":
        return DurationRule.from_wire(value)
    if value.get("schema") == "noyau.locomotion_speed_rule":
        return SpeedRule.from_wire(value)
    raise ContractError("unsupported_schema", "Unknown movement rule schema")


def _ceil_sqrt(value: Fraction) -> int:
    """Smallest integer whose square is >= a nonnegative exact rational."""
    lower = isqrt(value.numerator // value.denominator)
    return lower if lower * lower * value.denominator == value.numerator else lower + 1


@dataclass(frozen=True, slots=True)
class MoveSample:
    """A derived, pure read view. It is not a pose owner or wire schema."""

    at: Instant
    position: Point
    progress: Fraction
    status: str

    def __post_init__(self) -> None:
        _canonical(type(self), MoveSample, "invalid_sample")
        _canonical(type(self.at), Instant, "invalid_time")
        _canonical(type(self.position), Point, "invalid_point")
        progress = _exact_fraction(self.progress, "sample.progress")
        if (type(self.status) is not str or self.status not in {"pending", "active", "arrived"}
                or not 0 <= progress <= 1
                or (self.status == "pending" and progress != 0)
                or (self.status == "active" and progress >= 1)
                or (self.status == "arrived" and progress != 1)):
            raise ContractError("invalid_sample", "Progress and movement status disagree")
        object.__setattr__(self, "progress", progress)


@dataclass(frozen=True, slots=True, init=False)
class MovePlan:
    """An immutable segment whose finish is derived from its inputs and rule.

    ``sample`` always evaluates the original dated segment.  Calling it at
    intermediate dates does not change future samples or accumulate error.
    A zero-distance DurationRule may describe waiting; a zero-distance
    SpeedRule arrives immediately.  Nonzero distance cannot take zero ticks.
    """

    origin: Point
    destination: Point
    start: Instant
    rule: DurationRule | SpeedRule
    finish: Instant
    duration: Duration
    _delta: tuple[Fraction, ...] = field(repr=False, compare=False, hash=False)

    def __init__(self, origin: Point, destination: Point, start: Instant,
                 rule: DurationRule | SpeedRule):
        _canonical(type(self), MovePlan, "invalid_plan")
        _canonical(type(origin), Point, "invalid_point")
        _canonical(type(destination), Point, "invalid_point")
        _canonical(type(start), Instant, "invalid_time")
        if type(rule) not in (DurationRule, SpeedRule):
            raise ContractError("invalid_rule", "Expected a DurationRule or SpeedRule")
        if origin.frame != destination.frame:
            raise ContractError("frame_mismatch", "Movement endpoints require the same frame")
        if len(origin.coordinates) != len(destination.coordinates):
            raise ContractError("dimension_mismatch", "Movement endpoints require the same dimension")
        _compatible_units(origin.unit, destination.unit)
        if origin.unit != destination.unit:
            raise ContractError("unit_mismatch", "Convert endpoint units explicitly before planning")
        delta = tuple(target - source for source, target in zip(origin.coordinates, destination.coordinates))
        if type(rule) is DurationRule:
            if rule.duration.clock_id != start.clock_id:
                raise ContractError("clock_mismatch", "Duration and start require the same clock")
            duration = rule.duration
            if duration.ticks == 0 and any(delta):
                raise ContractError("zero_duration_motion", "A nonzero displacement requires positive duration")
        else:
            if rule.clock.id != start.clock_id:
                raise ContractError("clock_mismatch", "Speed rule and start require the same clock")
            squared_distance = sum((component * component for component in delta), Fraction(0))
            maximum_per_tick = rule.maximum * rule.clock.quantum_seconds
            ticks = _ceil_sqrt(squared_distance / (maximum_per_tick * maximum_per_tick))
            duration = Duration(start.clock_id, checked_int(ticks, "move.duration", 0))
        finish = Instant(start.clock_id, checked_int(start.ticks + duration.ticks, "move.finish", 0))
        for name, value in (("origin", origin), ("destination", destination), ("start", start),
                            ("rule", rule), ("finish", finish), ("duration", duration), ("_delta", delta)):
            object.__setattr__(self, name, value)
        codec.dumps(self.to_wire())

    def sample(self, at: Instant) -> MoveSample:
        _canonical(type(self), MovePlan, "invalid_plan")
        _canonical(type(at), Instant, "invalid_time")
        if at.clock_id != self.start.clock_id:
            raise ContractError("clock_mismatch", "Sample time belongs to another clock")
        if at.ticks < self.start.ticks:
            return MoveSample(at, self.origin, Fraction(0), "pending")
        if at.ticks >= self.finish.ticks:
            return MoveSample(at, self.destination, Fraction(1), "arrived")
        progress = Fraction(at.ticks - self.start.ticks, self.duration.ticks)
        if progress == 0 or not any(self._delta):
            position = self.origin
        else:
            coordinates = tuple(source + component * progress for source, component in zip(self.origin.coordinates, self._delta))
            try:
                position = Point(self.origin.frame, coordinates, self.origin.unit)
            except ContractError as error:
                if error.code != "integer_range":
                    raise
                raise ContractError("unrepresentable_position", "The exact interior point exceeds the portable rational profile") from error
        return MoveSample(at, position, progress, "active")

    def to_wire(self) -> dict:
        _canonical(type(self), MovePlan, "invalid_plan")
        # Derived finish, duration and cached differences are recomputed by
        # import. A checkpoint cannot supply an inconsistent duplicate value.
        return {"schema": "noyau.move_plan", "version": WIRE_VERSION,
                "origin": self.origin.to_wire(), "destination": self.destination.to_wire(),
                "start": self.start.to_wire(), "rule": self.rule.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> MovePlan:
        _canonical(cls, MovePlan, "invalid_plan")
        row = _record(value, "noyau.move_plan", {"origin", "destination", "start", "rule"})
        return cls(Point.from_wire(row["origin"]), Point.from_wire(row["destination"]),
                   Instant.from_wire(row["start"]), _rule_from_wire(row["rule"]))


def plan_move(origin: Point, destination: Point, start: Instant,
              rule: DurationRule | SpeedRule) -> MovePlan:
    """Build a segment without running or publishing any movement."""
    return MovePlan(origin, destination, start, rule)
