"""Optional mechanical stepping through checked whole-object translations.

This composition owns an immutable InteractionWorld and the velocities of its
explicitly attached bodies. Their positions remain in that world's occupation
index; BodyState adds no competing pose. One call advances one body, treating
every other occupant as stationary. It is not a simultaneous body solver.

A SupportPlane is an explicitly supplied infinite horizontal boundary, with
positive Z pointing away from it. It is not inferred from a finite platform or
an ordinary obstacle. Contact has no bounce or friction. A step is split into
at most two checked linear translations: arrival and remaining tangential
motion. Ordinary obstacles refuse the complete operation, without stopping a
body partway, exchanging momentum, or applying C02d game-effort formulas.

The unconstrained proposal uses mechanics.integrate's discrete model. The
normal reaction is a named impulse; neither that proposal nor the reaction
consumes a resource or constitutes a closed material/energy balance.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from fractions import Fraction
import math
from types import MappingProxyType

from .interactions import InteractionPlan, InteractionWorld
from .mechanics import BodyState, Impulse, StepResult, DEFAULT_MAX_STEP_SECONDS, integrate


MODEL = "horizontal-support/block/v1"


def _name(value, label):
    if type(value) is not str:
        raise TypeError(f"{label} must be a string")
    if not value or len(value) > 128 or value.strip() != value or not value.isprintable():
        raise ValueError(f"{label} requires 1..128 printable characters without outer spaces")
    return value


def _number(value, label):
    if type(value) not in (int, float):
        raise TypeError(f"{label} must be an int or float, not a boolean or numeric string")
    try:
        value = float(value)
    except OverflowError:
        raise ValueError(f"{label} must be finite") from None
    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    return value


def _budget(value, maximum):
    if value is None:
        return maximum
    if type(value) is not int:
        raise TypeError("max_pair_tests must be an integer")
    if not 0 <= value <= maximum:
        raise ValueError(f"max_pair_tests must be between 0 and {maximum}")
    return value


@dataclass(frozen=True, slots=True)
class SupportPlane:
    """Named infinite horizontal support at ``height`` metres in its frame.

    ``tolerance`` bounds the nonnegative resting gap and the upward rounding of
    a landing translation. It never allows a body below the plane. A finite
    platform belongs in the occupation index and remains an ordinary blocking
    obstacle in this profile. Removing a plane removes this boundary entirely.
    """

    source: str
    height: float
    frame: str = "world"
    tolerance: float = 1e-9

    def __post_init__(self):
        _name(self.source, "support source")
        _name(self.frame, "support frame")
        object.__setattr__(self, "height", _number(self.height, "support height"))
        tolerance = _number(self.tolerance, "support tolerance")
        if tolerance < 0:
            raise ValueError("support tolerance must be nonnegative")
        object.__setattr__(self, "tolerance", tolerance)


@dataclass(frozen=True, slots=True)
class MechanicalSegment:
    """One attempted linear segment of the proposed discrete step.

    ``fraction`` is its fraction of the requested duration, not an absolute
    time. ``interaction`` includes the path and final-position validation. A
    failed later segment does not publish an earlier successful segment.
    Zero translations may be omitted when the same snapshot has already
    supplied a complete clearance proof for that body.
    """

    kind: str
    delta: tuple[float, float, float]
    fraction: float
    interaction: InteractionPlan


@dataclass(frozen=True, slots=True, init=False, eq=False)
class MechanicalPlan:
    """Local sealed plan; no state is advanced until its source commits it.

    ``step`` retains the unconstrained C04a proposal and its load provenance.
    An accepted ``result.body(id)`` holds the constrained final velocity.
    ``reaction`` is the proposed impulse supplied by the named plane, or None;
    refused plans publish no reaction. ``resting`` only describes a supported
    zero-velocity result stable under the same constant loads, support and
    unchanged environment. It does not subscribe to changes or run a clock.
    """

    source: MechanicalWorld
    result: MechanicalWorld | None
    accepted: bool
    reason: str
    step: StepResult
    segments: tuple[MechanicalSegment, ...]
    reaction: Impulse | None
    resting: bool
    pair_tests: int
    model: str
    _seal: object = field(repr=False)


def _plan(source, step, *, result=None, reason, segments=(), reaction=None,
          resting=False, pair_tests=0):
    plan = object.__new__(MechanicalPlan)
    for name, value in {
        "source": source, "result": result, "accepted": result is not None,
        "reason": reason, "step": step, "segments": tuple(segments),
        "reaction": reaction, "resting": resting, "pair_tests": pair_tests,
        "model": MODEL, "_seal": source._seal,
    }.items():
        object.__setattr__(plan, name, value)
    return plan


def _body_matches(interactions, body):
    if type(body) is not BodyState:
        raise TypeError("bodies must contain BodyState values")
    occupant = interactions.index.get(body.id)
    if occupant.frame != body.frame:
        raise ValueError("frame mismatch: convert explicitly before attaching a body")


def _support_matches(interactions, support):
    if support is not None and type(support) is not SupportPlane:
        raise TypeError("support must be a SupportPlane or None")
    if support is not None and support.frame != interactions.index.frame:
        raise ValueError("support frame mismatch: convert explicitly before attaching it")


def _bodies(interactions, values):
    if isinstance(values, Mapping):
        if len(values) > interactions.index.max_items:
            raise ValueError("too many attached bodies")
        copied = dict(values)
        for identity, body in copied.items():
            _body_matches(interactions, body)
            if identity != body.id or type(identity) is not str:
                raise ValueError("body mapping key must equal its body id")
        return copied
    if type(values) not in (tuple, list):
        raise TypeError("bodies require a mapping, tuple or list")
    if len(values) > interactions.index.max_items:
        raise ValueError("too many attached bodies")
    copied = {}
    for body in values:
        _body_matches(interactions, body)
        if body.id in copied:
            raise ValueError("duplicate body id")
        copied[body.id] = body
    return copied


def _bottom(interactions, identity):
    return min(part.lower[2] for part in interactions.index.get(identity).parts)


def _gap(bottom, support):
    # Exact differences of the input binary floats avoid overflow/cancellation.
    return Fraction(bottom) - Fraction(support.height)


def _landing_delta(bottom, support):
    """Round towards the free half-space; never move individual box vertices."""
    exact = Fraction(support.height) - Fraction(bottom)
    try:
        shift = float(exact)
    except OverflowError:
        raise ValueError("support landing translation is not finite") from None
    if not math.isfinite(shift):
        raise ValueError("support landing translation is not finite")
    if Fraction(shift) < exact:
        shift = math.nextafter(shift, math.inf)
    landed = bottom + shift
    if not math.isfinite(landed):
        raise ValueError("support landing endpoint is not finite")
    gap = _gap(landed, support)
    if gap < 0 or gap > Fraction(support.tolerance):
        raise ValueError("support landing cannot be represented within tolerance")
    return shift


def _trajectory(step, bottom, support):
    """Return prescribed segments and a contact response, without geometry IO."""
    delta, velocity = step.delta, step.after.velocity
    if support is None:
        return (("free", delta, 1.0),), step.after, None
    gap = _gap(bottom, support)
    if gap < 0:
        return None, step.after, None
    if velocity[2] >= 0:
        return (("free", delta, 1.0),), step.after, None
    if gap <= Fraction(support.tolerance):
        fraction = Fraction(0)
        arrival_z = 0.0
    elif delta[2] >= 0 or Fraction(delta[2]) + gap > 0:
        return (("free", delta, 1.0),), step.after, None
    else:
        fraction = gap / -Fraction(delta[2])
        arrival_z = _landing_delta(bottom, support)
    numeric_fraction = float(fraction)
    if fraction not in (0, 1) and not 0.0 < numeric_fraction < 1.0:
        raise ValueError("support contact time is not distinguishable in floating-point time")
    reaction_z = -step.after.mass * velocity[2]
    if not math.isfinite(reaction_z):
        raise ValueError("support reaction impulse is not finite")
    reaction = Impulse(support.source, (0.0, 0.0, reaction_z), support.frame)
    constrained_velocity = (velocity[0], velocity[1], 0.0)
    after = step.before if constrained_velocity == step.before.velocity else BodyState(
        step.after.id, step.after.mass, constrained_velocity, step.after.frame)
    arrival = tuple(float(Fraction(delta[axis]) * fraction) for axis in (0, 1)) + (arrival_z,)
    remainder = tuple(float(Fraction(delta[axis]) * (1 - fraction)) for axis in (0, 1)) + (0.0,)
    segments = []
    if fraction:
        segments.append(("arrival", arrival, numeric_fraction))
    if fraction < 1:
        segments.append(("slide", remainder, float(1 - fraction)))
    return tuple(segments), after, reaction


@dataclass(frozen=True, slots=True, init=False, eq=False)
class MechanicalWorld:
    """One immutable composition with a single authoritative occupation index.

    Bodies are attached explicitly. Every other occupant is a fixed obstacle
    for the requested operation, even if it has another attached BodyState.
    An ordinary obstacle's mobility/penetration capabilities do not turn this
    block-only profile into a physical collision or damage solver.

    Replacing interactions, support or body values is an explicit host action,
    not a material transfer, teleport policy or momentum-conservation model.
    Geometry deleted externally requires detaching its body first. Every such
    change invalidates old prepared plans; no rendering operation is involved.
    """

    interactions: InteractionWorld
    bodies: Mapping[str, BodyState]
    support: SupportPlane | None
    revision: int
    _clearance: frozenset[str] = field(repr=False)
    _seal: object = field(repr=False)

    def __init__(self, interactions, bodies=(), *, support=None):
        if type(interactions) is not InteractionWorld:
            raise TypeError("interactions must be an InteractionWorld")
        copied = _bodies(interactions, bodies)
        _support_matches(interactions, support)
        for name, value in {"interactions": interactions, "bodies": MappingProxyType(copied),
                            "support": support, "revision": 0, "_clearance": frozenset(),
                            "_seal": object()}.items():
            object.__setattr__(self, name, value)

    def body(self, identity):
        return self.bodies[identity]

    def _snapshot(self, interactions, bodies, support, clearance):
        if (interactions is self.interactions and bodies == self.bodies
                and support == self.support and clearance == self._clearance):
            return self
        result = object.__new__(MechanicalWorld)
        for name, value in {"interactions": interactions,
                            "bodies": MappingProxyType(dict(bodies)), "support": support,
                            "revision": self.revision + 1, "_clearance": clearance,
                            "_seal": object()}.items():
            object.__setattr__(result, name, value)
        return result

    def with_body(self, body):
        """Attach/replace explicit mass and velocity, without changing geometry."""
        _body_matches(self.interactions, body)
        if self.bodies.get(body.id) == body:
            return self
        bodies = dict(self.bodies)
        bodies[body.id] = body
        return self._snapshot(self.interactions, bodies, self.support, self._clearance)

    def without_body(self, identity):
        """Detach dynamics; the occupant remains available as a static obstacle."""
        self.body(identity)
        bodies = dict(self.bodies)
        del bodies[identity]
        return self._snapshot(self.interactions, bodies, self.support,
                              self._clearance - {identity})

    def with_interactions(self, interactions):
        """Adopt a new explicit geometry/profile snapshot; retain attached bodies."""
        if type(interactions) is not InteractionWorld:
            raise TypeError("interactions must be an InteractionWorld")
        if interactions is self.interactions:
            return self
        for body in self.bodies.values():
            _body_matches(interactions, body)
        _support_matches(interactions, self.support)
        return self._snapshot(interactions, self.bodies, self.support, frozenset())

    def with_support(self, support):
        """Replace/remove the boundary explicitly, without relocating any body."""
        _support_matches(self.interactions, support)
        if support == self.support:
            return self
        return self._snapshot(self.interactions, self.bodies, support, frozenset())

    def prepare_step(self, body_id, seconds, *, forces=(), accelerations=(),
                     impulses=(), max_step=DEFAULT_MAX_STEP_SECONDS, max_pair_tests=None):
        """Prepare one complete constrained step, with a shared geometry budget.

        SI inputs have the same contract as mechanics.integrate. This function
        neither interprets the C02d effort scale as a force nor calls custom
        interaction rules. Any ordinary obstacle, unknown space, exhausted
        budget or invalid final geometry refuses the complete step. Invalid
        values and unrepresentable arithmetic raise before publication.

        A previously validated zero translation can reuse clearance only while
        its exact immutable interaction snapshot is unchanged. Every actual
        translation still uses C02d's complete path and final-geometry checks.
        """
        body = self.body(body_id)
        step = integrate(body, seconds, forces=forces, accelerations=accelerations,
                         impulses=impulses, max_step=max_step)
        budget = _budget(max_pair_tests, self.interactions.index.max_pair_tests)
        if not self.interactions.profile(body_id).can_move:
            return _plan(self, step, reason="movement_disabled")
        descriptions, after, reaction = _trajectory(
            step, _bottom(self.interactions, body_id), self.support)
        if descriptions is None:
            return _plan(self, step, reason="initial_below_support")
        candidate, segments, used = self.interactions, [], 0
        clearance = self._clearance
        for kind, delta, fraction in descriptions:
            if delta == (0.0, 0.0, 0.0) and body_id in clearance:
                continue
            interaction = candidate.prepare_translation(body_id, delta,
                                                        max_pair_tests=budget - used)
            used += interaction.pair_tests
            segments.append(MechanicalSegment(kind, delta, fraction, interaction))
            if not interaction.accepted:
                return _plan(self, step, reason=interaction.reason, segments=segments,
                             pair_tests=used)
            next_candidate = candidate.commit(interaction)
            if next_candidate is not candidate:
                clearance = frozenset()
            candidate = next_candidate
            clearance = clearance | {body_id}
        if self.support is not None:
            gap = _gap(_bottom(candidate, body_id), self.support)
            if gap < 0:
                # All translations were prepared only. This extra plane check
                # cannot publish an inward-rounded result or consume a budget.
                return _plan(self, step, reason="final_below_support", segments=segments,
                             pair_tests=used)
        else:
            gap = None
        resting = (self.support is not None
                   and gap <= Fraction(self.support.tolerance)
                   and after.velocity == (0.0, 0.0, 0.0)
                   and step.acceleration[0:2] == (0.0, 0.0)
                   and step.acceleration[2] <= 0.0)
        bodies = self.bodies
        if after is not body:
            bodies = dict(bodies)
            bodies[body_id] = after
        result = self._snapshot(candidate, bodies, self.support, frozenset(clearance))
        return _plan(self, step, result=result, reason="allowed", segments=segments,
                     reaction=reaction, resting=resting, pair_tests=used)

    def commit(self, plan):
        """Return the accepted result only for the exact snapshot that prepared it."""
        if type(plan) is not MechanicalPlan:
            raise TypeError("plan must be a MechanicalPlan")
        if getattr(plan, "source", None) is not self or getattr(plan, "_seal", None) is not self._seal:
            raise ValueError("stale_plan: plan was not prepared from this mechanical snapshot")
        if not plan.accepted or type(plan.result) is not MechanicalWorld:
            raise ValueError("refused_plan: a refused step has no state to commit")
        return plan.result
