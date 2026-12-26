"""Bounded continuous queries for prescribed linear translations of whole boxes.

This module detects encounters, not forces or a physical response. A trajectory
is ``start + t * delta`` for normalised ``0 <= t <= 1``; t is not a clock.
Only rigid translation is supported, without rotation, scaling or subdivision.

An encounter requires interior overlap strictly greater than the chosen metric
tolerance on all axes. Entering/exiting threshold times are open boundaries;
0 and 1 belong to the overlap interval only if overlap is already strict there.
Merely touching, grazing or arriving exactly at first contact is not penetration.
Contact.entry and exit report the infimum and supremum of all such intervals for
one occupant. With a union of boxes that envelope may contain gaps: it does not
claim uninterrupted overlap or provide an interaction duration.

Slab comparisons use exact rational values of the supplied finite binary floats
locally, avoiding overflow in coordinate differences and cancellation at a
threshold. Returned times are floats; an interval that collapses on conversion
is rejected explicitly. Translation endpoints use ordinary floating addition,
and must remain finite positive boxes. This is not a new portable numeric model.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math

from .occupancy import Bounds, Occupant, OccupancyIndex, MAX_PARTS, MAX_PAIR_TESTS


def _number(value, label):
    if type(value) not in (int, float):
        raise TypeError(f"{label} must be an int or float, not a boolean or numeric string")
    try:
        result = float(value)
    except OverflowError:
        raise ValueError(f"{label} must be finite") from None
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite")
    return result


def _delta(value):
    if type(value) not in (tuple, list) or len(value) != 3:
        raise TypeError("delta requires three finite coordinates")
    return tuple(_number(coordinate, "delta") for coordinate in value)


def _parts(value):
    if type(value) not in (tuple, list) or not 1 <= len(value) <= MAX_PARTS:
        raise ValueError(f"parts require 1..{MAX_PARTS} Bounds in a tuple or list")
    if any(type(part) is not Bounds for part in value):
        raise TypeError("parts must contain Bounds values")
    return tuple(value)


def _budget(value, maximum):
    if type(value) is not int:
        raise TypeError("max_pair_tests must be an integer")
    if not 0 <= value <= maximum:
        raise ValueError(f"max_pair_tests must be between 0 and {maximum}")
    return value


def _tolerance(value):
    result = _number(value, "tolerance")
    if result < 0:
        raise ValueError("tolerance must be nonnegative")
    return result


@dataclass(frozen=True, slots=True)
class Contact:
    """One encountered identity and the time envelope of its strict overlaps.

    entry/exit alone do not say whether threshold endpoints belong to the
    overlapping set. ``initial_overlap`` records strict overlap at t=0.
    """

    id: str
    entry: float
    exit: float
    initial_overlap: bool


@dataclass(frozen=True, slots=True)
class MotionReport:
    """A bounded encounter query; incomplete never proves a free trajectory.

    ``pair_tests`` counts the broad query and continuous narrow tests together.
    ``candidates`` is the broad query's candidate count before geometric
    filtering, not necessarily the number inspected. Contacts are sorted by
    (entry, id). Unknown region takes precedence over exhausted budget.
    """

    contacts: tuple[Contact, ...]
    known: bool
    complete: bool
    reason: str | None
    revision: int
    candidates: int
    pair_tests: int
    bucket_visits: int
    fallback: bool


@dataclass(frozen=True, slots=True)
class PairSweep:
    """Continuous relative translation of two immutable occupants."""

    contact: Contact | None
    complete: bool
    pair_tests: int


def _translated_parts(parts, delta):
    if delta == (0.0, 0.0, 0.0):
        return parts
    result = tuple(Bounds(tuple(value + offset for value, offset in zip(part.lower, delta)),
                          tuple(value + offset for value, offset in zip(part.upper, delta)))
                   for part in parts)
    for axis, offset in enumerate(delta):
        if offset and all(before.lower[axis] == after.lower[axis]
                          and before.upper[axis] == after.upper[axis]
                          for before, after in zip(parts, result)):
            raise ValueError("translation is not distinguishable in floating-point coordinates")
    return result


def _outward_endpoint(value, delta, rounded, *, lower):
    """Cover the exact affine endpoint even when ordinary addition rounded in."""
    exact = Fraction(value) + Fraction(delta)
    rounded_exact = Fraction(rounded)
    if lower and rounded_exact > exact:
        return math.nextafter(rounded, -math.inf)
    if not lower and rounded_exact < exact:
        return math.nextafter(rounded, math.inf)
    return rounded


def translate(occupant: Occupant, delta) -> Occupant:
    """Return the whole occupant translated once, preserving identity/category.

    No grid is visited and the input is unchanged. Overflow or loss of positive
    representable extent is an error. A zero delta returns the original value.
    """
    if type(occupant) is not Occupant:
        raise TypeError("occupant must be an Occupant")
    delta = _delta(delta)
    parts = _translated_parts(occupant.parts, delta)
    if parts == occupant.parts:
        return occupant
    return Occupant(occupant.id, parts, occupant.category, occupant.frame)


def _exact_parts(parts):
    return tuple((tuple(Fraction(value) for value in part.lower),
                  tuple(Fraction(value) for value in part.upper)) for part in parts)


def _box_interval(first, second, relative, tolerance):
    """Solve strict affine interval inequalities without time sampling."""
    lower, upper = Fraction(0), Fraction(1)
    initial = True
    for axis in range(3):
        a0, a1 = first[0][axis], first[1][axis]
        b0, b1 = second[0][axis], second[1][axis]
        # A part thinner than tolerance cannot produce a deep enough overlap,
        # even when completely contained inside its counterpart.
        if a1 - a0 <= tolerance or b1 - b0 <= tolerance:
            return None
        initial_axis = min(a1, b1) - max(a0, b0) > tolerance
        initial = initial and initial_axis
        speed = relative[axis]
        if speed == 0:
            if not initial_axis:
                return None
            continue
        first_threshold = (b0 + tolerance - a1) / speed
        second_threshold = (b1 - tolerance - a0) / speed
        axis_lower, axis_upper = sorted((first_threshold, second_threshold))
        lower = max(lower, axis_lower)
        upper = min(upper, axis_upper)
        if lower >= upper:
            return None
    return lower, upper, initial


def _sweep_exact(first, second, relative, tolerance, budget):
    entry, exit, initial, tests = None, None, False, 0
    for first_part in first:
        for second_part in second:
            if tests >= budget:
                return entry, exit, initial, tests, False
            tests += 1
            interval = _box_interval(first_part, second_part, relative, tolerance)
            if interval is not None:
                start, end, at_start = interval
                entry = start if entry is None else min(entry, start)
                exit = end if exit is None else max(exit, end)
                initial = initial or at_start
    return entry, exit, initial, tests, True


def _contact(identity, entry, exit, initial):
    if entry is None:
        return None
    start, end = float(entry), float(exit)
    if not 0.0 <= start < end <= 1.0:
        raise ValueError("contact interval is not distinguishable in floating-point time")
    return Contact(identity, start, end, initial)


def sweep_pair(first: Occupant, delta, second: Occupant, other_delta=(0, 0, 0), *,
               tolerance=0.0, max_pair_tests=100_000) -> PairSweep:
    """Query two prescribed translations in their shared named frame.

    All part pairs are needed to report the earliest/latest encounters of a
    union. A partial result is marked incomplete even if an encounter is known.
    Finite endpoints are validated before any geometric work is reported.
    """
    if type(first) is not Occupant or type(second) is not Occupant:
        raise TypeError("sweep_pair requires two Occupant values")
    if first.frame != second.frame:
        raise ValueError("frame mismatch: convert explicitly before sweeping")
    delta, other_delta = _delta(delta), _delta(other_delta)
    tolerance = _tolerance(tolerance)
    budget = _budget(max_pair_tests, MAX_PAIR_TESTS)
    _translated_parts(first.parts, delta)
    _translated_parts(second.parts, other_delta)
    relative = tuple(Fraction(a) - Fraction(b) for a, b in zip(delta, other_delta))
    entry, exit, initial, tests, complete = _sweep_exact(
        _exact_parts(first.parts), _exact_parts(second.parts), relative,
        Fraction(tolerance), budget,
    )
    return PairSweep(_contact(second.id, entry, exit, initial), complete, tests)


def sweep_parts(index: OccupancyIndex, parts, delta, *, frame=None, exclude_id=None,
                max_pair_tests=None) -> MotionReport:
    """Find all strict encounters of a union along one linear translation.

    One conservative start/end envelope per part is queried at zero tolerance
    for candidates. Continuous narrow comparisons then use the index's actual
    tolerance. The single supplied budget includes both stages. This avoids
    both thin-wall tunnelling and diagonal false positives of mere envelopes.
    """
    if type(index) is not OccupancyIndex:
        raise TypeError("index must be an OccupancyIndex")
    parts, delta = _parts(parts), _delta(delta)
    budget = index.max_pair_tests if max_pair_tests is None else _budget(
        max_pair_tests, index.max_pair_tests)
    moved = _translated_parts(parts, delta)
    # An inward-rounded endpoint must not hide a very short last encounter.
    # Outward rounding also makes the known-domain check conservative for the
    # analytic trajectory. It does not change the stored translated shapes.
    envelopes = tuple(Bounds(
        tuple(min(a, _outward_endpoint(a, offset, b, lower=True))
              for a, offset, b in zip(start.lower, delta, end.lower)),
        tuple(max(a, _outward_endpoint(a, offset, b, lower=False))
              for a, offset, b in zip(start.upper, delta, end.upper)),
    ) for start, end in zip(parts, moved))
    return _query_exact(index, _exact_parts(parts),
                        tuple(Fraction(value) for value in delta), envelopes,
                        frame=frame, exclude_id=exclude_id, budget=budget)


def _query_exact(index, exact, relative, envelopes, *, frame, exclude_id, budget):
    """Shared broad/narrow phase for binary-float and rational route inputs."""
    broad = index.query(envelopes, frame=frame, exclude_id=exclude_id,
                        max_pair_tests=budget, tolerance=0.0)
    tolerance = Fraction(index.tolerance)
    contacts, tests, finished = [], broad.pair_tests, True
    for identity in broad.ids:
        target = index.get(identity)
        entry, exit, initial, used, complete = _sweep_exact(
            exact, _exact_parts(target.parts), relative, tolerance, budget - tests,
        )
        tests += used
        contact = _contact(identity, entry, exit, initial)
        if contact is not None:
            contacts.append(contact)
        if not complete:
            finished = False
            break
    complete = broad.complete and finished
    reason = "unknown_region" if not broad.known else "budget_exhausted" if not complete else None
    return MotionReport(tuple(sorted(contacts, key=lambda contact: (contact.entry, contact.id))),
                        broad.known, complete, reason, index.revision, broad.candidates,
                        tests, broad.bucket_visits, broad.fallback)


def _outward(value, *, lower):
    """Finite directed rounding of an exact metric coordinate."""
    try:
        rounded = float(value)
    except OverflowError:
        raise ValueError("unrepresentable_geometry: metric bound exceeds float range") from None
    if not math.isfinite(rounded):
        raise ValueError("unrepresentable_geometry: nonfinite metric bound")
    if lower and Fraction(rounded) > value:
        rounded = math.nextafter(rounded, -math.inf)
    elif not lower and Fraction(rounded) < value:
        rounded = math.nextafter(rounded, math.inf)
    if not math.isfinite(rounded):
        raise ValueError("unrepresentable_geometry: outward bound exceeds float range")
    return rounded


def _sweep_rational_parts(index, exact, relative, *, frame, exclude_id, budget):
    """Internal C04c.4 adapter: exact affine path from a reference shape.

    Coordinates and delta are already validated Fraction values. The broad
    phase uses outward rounded enclosures; the narrow phase is the very same
    strict overlap kernel as sweep_parts. No rounded translation is chained.
    """
    envelopes = tuple(Bounds(
        tuple(_outward(min(a, a + d), lower=True)
              for a, d in zip(low, relative)),
        tuple(_outward(max(b, b + d), lower=False)
              for b, d in zip(high, relative)),
    ) for low, high in exact)
    return _query_exact(index, exact, relative, envelopes, frame=frame,
                        exclude_id=exclude_id, budget=budget)


def sweep_translation(index: OccupancyIndex, occupant_id, delta, *,
                      max_pair_tests=None) -> MotionReport:
    """Query an existing whole occupant, excluding only its own identity."""
    if type(index) is not OccupancyIndex:
        raise TypeError("index must be an OccupancyIndex")
    occupant = index.get(occupant_id)
    return sweep_parts(index, occupant.parts, delta, frame=occupant.frame,
                       exclude_id=occupant.id, max_pair_tests=max_pair_tests)
