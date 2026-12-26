"""Small independent mechanical calculations in an explicit SI frame.

This profile advances a positive-mass point state, without owning its position
or discovering its environment. Forces (N), impulses (N.s) and uniform imposed
accelerations (m/s²) have named sources. Gravity is an explicitly supplied
acceleration, not a default. No geometric size supplies a mass or a force.

One semi-implicit Euler step applies the impulses, updates velocity under the
constant supplied loads, then proposes ``delta = next_velocity * seconds``.
That proposal defines a straight segment for this discrete step; it is not an
exact parabolic trajectory. Collision, support and publication belong to the
host or a separate adapter. A returned result does not consume any source.

The profile uses finite binary floating-point values, ordinary rounded products
and quotients, and canonical-source ``math.fsum`` reductions. It does not
promise exact preservation of arbitrarily small increments or cross-platform
bit equality. Non-finite intermediates fail instead of entering the state.
"""

from __future__ import annotations

from dataclasses import dataclass
import math


MAX_SOURCES = 128
DEFAULT_MAX_STEP_SECONDS = 1 / 60
MAX_STEP_SECONDS = 1.0
MODEL = "semi-implicit-euler/v1"


def _name(value, label):
    if type(value) is not str:
        raise TypeError(f"{label} must be a string")
    if not value or len(value) > 128 or value.strip() != value or not value.isprintable():
        raise ValueError(f"{label} requires 1..128 printable characters without outer spaces")
    return value


def _number(value, label, *, positive=False):
    if type(value) not in (int, float):
        raise TypeError(f"{label} must be an int or float, not a boolean or numeric string")
    try:
        result = float(value)
    except OverflowError:
        raise ValueError(f"{label} must be finite") from None
    if not math.isfinite(result) or (positive and result <= 0):
        raise ValueError(f"{label} must be {'positive and ' if positive else ''}finite")
    return result


def _vector(value, label):
    if type(value) not in (tuple, list) or len(value) != 3:
        raise TypeError(f"{label} requires three coordinates")
    return tuple(_number(coordinate, label) for coordinate in value)


def _finite(value, label):
    if not math.isfinite(value):
        raise ValueError(f"{label} is not finite in the mechanical profile")
    return value


def _sum(values, label):
    try:
        return _finite(math.fsum(values), label)
    except OverflowError:
        raise ValueError(f"{label} overflows the mechanical profile") from None


@dataclass(frozen=True, slots=True)
class BodyState:
    """Identity, positive mass in kg and velocity in m/s; no position owner.

    A static obstacle is not represented by an infinite mass. The host can
    simply leave it outside its active mechanical states. Changing this value
    does not implement a material transfer or conserve momentum automatically.
    """

    id: str
    mass: float
    velocity: tuple[float, float, float] = (0.0, 0.0, 0.0)
    frame: str = "world"

    def __post_init__(self):
        _name(self.id, "body id")
        _name(self.frame, "frame")
        object.__setattr__(self, "mass", _number(self.mass, "mass", positive=True))
        object.__setattr__(self, "velocity", _vector(self.velocity, "velocity"))


@dataclass(frozen=True, slots=True)
class Force:
    """A named constant force in newtons, with no point of application/torque."""

    source: str
    vector: tuple[float, float, float]
    frame: str = "world"

    def __post_init__(self):
        _name(self.source, "force source")
        _name(self.frame, "frame")
        object.__setattr__(self, "vector", _vector(self.vector, "force"))


@dataclass(frozen=True, slots=True)
class Impulse:
    """A named instantaneous impulse in newton-seconds at the step's start.

    Integrating again with the same impulse applies it again. The host owns
    one-shot delivery and any resource or momentum transfer to another body.
    """

    source: str
    vector: tuple[float, float, float]
    frame: str = "world"

    def __post_init__(self):
        _name(self.source, "impulse source")
        _name(self.frame, "frame")
        object.__setattr__(self, "vector", _vector(self.vector, "impulse"))


@dataclass(frozen=True, slots=True)
class UniformAcceleration:
    """A named imposed acceleration in m/s², e.g. explicit uniform gravity.

    This is already expressed in the body's frame. No transform, field
    sampling, inertial-frame correction or reaction is inferred from its name.
    """

    source: str
    vector: tuple[float, float, float]
    frame: str = "world"

    def __post_init__(self):
        _name(self.source, "acceleration source")
        _name(self.frame, "frame")
        object.__setattr__(self, "vector", _vector(self.vector, "acceleration"))


@dataclass(frozen=True, slots=True)
class StepResult:
    """One candidate step and its canonical provenance; not a commit or clock.

    ``acceleration`` combines the resultant force divided by mass and supplied
    uniform accelerations. ``net_force`` excludes these imposed accelerations;
    it is the resultant of the explicit Force values only. ``net_impulse`` is
    applied once at the beginning of this call. No contribution is persistent
    unless the host supplies it on a later call.
    """

    before: BodyState
    after: BodyState
    seconds: float
    delta: tuple[float, float, float]
    net_force: tuple[float, float, float]
    acceleration: tuple[float, float, float]
    net_impulse: tuple[float, float, float]
    forces: tuple[Force, ...]
    accelerations: tuple[UniformAcceleration, ...]
    impulses: tuple[Impulse, ...]
    model: str = MODEL


def _sources(values, expected, label, frame):
    if type(values) not in (tuple, list):
        raise TypeError(f"{label} must be a tuple or list")
    if len(values) > MAX_SOURCES:
        raise ValueError(f"{label} require at most {MAX_SOURCES} sources")
    seen = set()
    for value in values:
        if type(value) is not expected:
            raise TypeError(f"{label} must contain {expected.__name__} values")
        if value.frame != frame:
            raise ValueError("frame mismatch: convert explicitly before integrating")
        if value.source in seen:
            raise ValueError(f"duplicate source in {label}")
        seen.add(value.source)
    return tuple(sorted(values, key=lambda value: value.source))


def integrate(body: BodyState, seconds, *, forces=(), accelerations=(),
              impulses=(), max_step=DEFAULT_MAX_STEP_SECONDS) -> StepResult:
    """Propose one bounded linear discrete step without modifying any input.

    ``0 < seconds <= max_step <= 1`` in SI seconds. The default maximum is
    1/60 s; the caller can explicitly choose another bound, including a smaller
    one. This is a local profile limit, not a universal temporal quantum or an
    automatic stability guarantee. Larger advances require explicit successive
    calls; no substeps, input sampling or time are hidden inside this function.

    Loads are constant over the proposed interval. Impulses take effect at its
    beginning. The finite arithmetic order is: sum forces and impulses; divide
    each resultant by mass; combine force acceleration with imposed sources;
    combine initial velocity, impulse velocity and acceleration times seconds;
    multiply the resulting velocity by seconds for the displacement.
    """
    if type(body) is not BodyState:
        raise TypeError("body must be a BodyState")
    seconds = _number(seconds, "seconds", positive=True)
    max_step = _number(max_step, "max_step", positive=True)
    if max_step > MAX_STEP_SECONDS:
        raise ValueError(f"max_step must not exceed {MAX_STEP_SECONDS} seconds")
    if seconds > max_step:
        raise ValueError("seconds exceed max_step: advance with explicit bounded steps")
    forces = _sources(forces, Force, "forces", body.frame)
    accelerations = _sources(accelerations, UniformAcceleration, "accelerations", body.frame)
    impulses = _sources(impulses, Impulse, "impulses", body.frame)

    net_force = tuple(_sum((value.vector[axis] for value in forces), "net force")
                      for axis in range(3))
    net_impulse = tuple(_sum((value.vector[axis] for value in impulses), "net impulse")
                        for axis in range(3))
    force_acceleration = tuple(_finite(value / body.mass, "force acceleration")
                               for value in net_force)
    impulse_velocity = tuple(_finite(value / body.mass, "impulse velocity")
                             for value in net_impulse)
    acceleration = tuple(_sum((force_acceleration[axis],
                               *(value.vector[axis] for value in accelerations)),
                              "acceleration") for axis in range(3))
    increments = tuple(_finite(value * seconds, "velocity increment") for value in acceleration)
    velocity = tuple(_sum((old, impulse, increment), "velocity")
                     for old, impulse, increment in zip(body.velocity, impulse_velocity, increments))
    delta = tuple(_finite(value * seconds, "displacement") for value in velocity)
    after = body if velocity == body.velocity else BodyState(body.id, body.mass, velocity, body.frame)
    return StepResult(body, after, seconds, delta, net_force, acceleration,
                      net_impulse, forces, accelerations, impulses)
