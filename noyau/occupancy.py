"""Bounded occupancy queries for whole objects in one explicit metric frame.

An occupation is a union of boxes, not an allocated voxel grid. The immutable
index uses coarse buckets for candidates and keeps very large objects once in
a separate set. Bucket size is independent of any construction grid. Updates
reuse unchanged records and coverage, while copying dictionaries of references;
they do not promise constant total update cost or a general collision solver.

All coordinates are finite floating-point metres. Touching is permitted;
interior overlap must exceed the explicitly configured tolerance on every axis.
No renderer, clock, physics engine, permission system or unit registry is loaded.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from itertools import product
import math
from types import MappingProxyType
from typing import Mapping


MAX_PARTS = 128
MAX_ITEMS = 10_000
MAX_CELLS_PER_ITEM = 256
MAX_PAIR_TESTS = 1_000_000
MAX_TOTAL_REFERENCES = 250_000
MAX_ALLOWED_PAIRS = 1_024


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
        value = float(value)
    except OverflowError:
        raise ValueError(f"{label} must be finite") from None
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(f"{label} must be {'positive and ' if positive else ''}finite")
    return value


def _triple(value, label, *, positive=False):
    if type(value) not in (tuple, list) or len(value) != 3:
        raise TypeError(f"{label} requires three coordinates")
    return tuple(_number(item, label, positive=positive) for item in value)


def _limit(value, label, maximum, minimum=1):
    if type(value) is not int:
        raise TypeError(f"{label} must be an integer")
    if not minimum <= value <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True, slots=True)
class Bounds:
    """One positive axis-aligned volume, with lower and upper metric bounds."""

    lower: tuple[float, float, float]
    upper: tuple[float, float, float]

    def __post_init__(self):
        lower = _triple(self.lower, "lower")
        upper = _triple(self.upper, "upper")
        if any(low >= high for low, high in zip(lower, upper)):
            raise ValueError("bounds must be positive and distinguishable on every axis")
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)

    @classmethod
    def from_size(cls, size, at=(0, 0, 0)):
        """Describe a whole box without allocating its covered grid cells."""
        size = _triple(size, "size", positive=True)
        at = _triple(at, "at")
        return cls(at, tuple(origin + length for origin, length in zip(at, size)))


def _parts(value):
    if type(value) not in (tuple, list) or not 1 <= len(value) <= MAX_PARTS:
        raise ValueError(f"parts require 1..{MAX_PARTS} Bounds in a tuple or list")
    if any(type(part) is not Bounds for part in value):
        raise TypeError("parts must contain Bounds values")
    return tuple(value)


def _contains(outer, inner):
    return all(low <= other_low and other_high <= high
               for low, high, other_low, other_high
               in zip(outer.lower, outer.upper, inner.lower, inner.upper))


def _overlap(first, second, tolerance):
    return all(min(high, other_high) - max(low, other_low) > tolerance
               for low, high, other_low, other_high
               in zip(first.lower, first.upper, second.lower, second.upper))


@dataclass(frozen=True, slots=True)
class Occupant:
    """An identified union of volumes; a category has no implicit behaviour."""

    id: str
    parts: tuple[Bounds, ...]
    category: str = "solid"
    frame: str = "world"

    def __post_init__(self):
        _name(self.id, "occupant id")
        _name(self.category, "category")
        _name(self.frame, "frame")
        object.__setattr__(self, "parts", _parts(self.parts))


@dataclass(frozen=True, slots=True)
class OverlapPolicy:
    """Symmetric allowed category pairs; otherwise interior overlaps block."""

    allowed_pairs: tuple[tuple[str, str], ...] = ()
    allow_all: bool = False
    _lookup: frozenset[tuple[str, str]] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if type(self.allow_all) is not bool:
            raise TypeError("allow_all must be a boolean")
        if type(self.allowed_pairs) not in (tuple, list, set, frozenset) or len(self.allowed_pairs) > MAX_ALLOWED_PAIRS:
            raise ValueError(f"allowed_pairs require at most {MAX_ALLOWED_PAIRS} category pairs")
        normalized = set()
        for pair in self.allowed_pairs:
            if type(pair) not in (tuple, list) or len(pair) != 2:
                raise ValueError("each allowed pair requires two categories")
            normalized.add(tuple(sorted((_name(pair[0], "category"), _name(pair[1], "category")))))
        object.__setattr__(self, "allowed_pairs", tuple(sorted(normalized)))
        object.__setattr__(self, "_lookup", frozenset(normalized))

    def permits(self, first, second):
        first, second = _name(first, "category"), _name(second, "category")
        return self.allow_all or tuple(sorted((first, second))) in self._lookup


@dataclass(frozen=True, slots=True)
class OverlapReport:
    """An incomplete answer must never be treated as proof of free space.

    ``known`` covers the entire query shape. ``complete`` additionally requires
    enough pair-test budget; a query outside the domain is always incomplete.
    Unknown region takes precedence in ``reason`` if both conditions fail.
    ``candidates`` is the candidate count, not the number actually inspected.
    """

    ids: tuple[str, ...]
    known: bool
    complete: bool
    reason: str | None
    revision: int
    candidates: int
    pair_tests: int
    bucket_visits: int
    fallback: bool


@dataclass(frozen=True, slots=True)
class PlacementDecision:
    """Geometric placement decision, not a right to construct or consume stock."""

    allowed: bool
    reason: str
    conflicts: tuple[str, ...]
    overlap: OverlapReport


@dataclass(frozen=True, slots=True)
class _Entry:
    occupant: Occupant
    # None means one reference in the large-object set, not absent coverage.
    cells: frozenset[tuple[int, int, int]] | None


def _coverage(parts, bucket_size, limit):
    """Bound coverage before enumeration; closed ends are conservative.

    A bucket at the upper face may be included even for exact contact. The
    narrow test decides actual overlap, so a rounded bucket boundary cannot
    turn the upper face convention into a false permission. Unrepresentable
    bucket ratios use the bounded fallback instead of allocating a huge grid.
    """
    cells = set()
    for part in parts:
        spans = []
        count = 1
        for low, high in zip(part.lower, part.upper):
            first, last = low / bucket_size, high / bucket_size
            if not math.isfinite(first) or not math.isfinite(last):
                return None
            first, last = math.floor(first), math.floor(last)
            count *= last - first + 1
            if count > limit:
                return None
            spans.append(range(first, last + 1))
        for cell in product(*spans):
            cells.add(cell)
            if len(cells) > limit:
                return None
    return frozenset(cells)


@dataclass(frozen=True, slots=True, init=False, eq=False)
class OccupancyIndex:
    """Immutable bucket index with local coverage work and bounded queries.

    ``with_occupant`` records geometry, even if it overlaps other records. A
    client calls ``check`` when it needs a placement policy. Publishing a new
    snapshot is its host's decision. Ordinary validation/limit failures leave
    every existing snapshot unchanged. No disk transaction or thread protocol
    is claimed. Private maps expose immutable values through read-only proxies.
    """

    known_bounds: Bounds
    frame: str
    bucket_size: float
    tolerance: float
    max_items: int
    max_cells_per_item: int
    max_pair_tests: int
    max_total_references: int
    revision: int
    _entries: Mapping[str, _Entry] = field(repr=False)
    _buckets: Mapping[tuple[int, int, int], frozenset[str]] = field(repr=False)
    _large: frozenset[str] = field(repr=False)
    _references: int = field(repr=False)
    _coverage_computations: int = field(repr=False)

    def __init__(self, known_bounds, *, frame="world", bucket_size=4.0,
                 tolerance=0.0, max_items=MAX_ITEMS, max_cells_per_item=64,
                 max_pair_tests=100_000, max_total_references=MAX_TOTAL_REFERENCES):
        if type(known_bounds) is not Bounds:
            raise TypeError("known_bounds must be Bounds")
        frame = _name(frame, "frame")
        bucket_size = _number(bucket_size, "bucket_size", positive=True)
        tolerance = _number(tolerance, "tolerance")
        if tolerance < 0:
            raise ValueError("tolerance must be nonnegative")
        values = {
            "known_bounds": known_bounds, "frame": frame, "bucket_size": bucket_size,
            "tolerance": tolerance, "max_items": _limit(max_items, "max_items", MAX_ITEMS),
            "max_cells_per_item": _limit(max_cells_per_item, "max_cells_per_item", MAX_CELLS_PER_ITEM),
            "max_pair_tests": _limit(max_pair_tests, "max_pair_tests", MAX_PAIR_TESTS),
            "max_total_references": _limit(max_total_references, "max_total_references", MAX_TOTAL_REFERENCES),
            "revision": 0, "_entries": MappingProxyType({}),
            "_buckets": MappingProxyType({}), "_large": frozenset(),
            "_references": 0, "_coverage_computations": 0,
        }
        for name, value in values.items():
            object.__setattr__(self, name, value)

    def __len__(self):
        return len(self._entries)

    def get(self, identity):
        return self._entries[_name(identity, "occupant id")].occupant

    def items(self):
        """Return immutable occupants in insertion order, without recomputation."""
        return tuple(entry.occupant for entry in self._entries.values())

    def stats(self):
        """Counts only; retained snapshots and dictionary-copy cost are separate.

        ``coverage_computations`` counts geometry updates along this snapshot's
        history, not query coverage. Large objects each use one reference and
        never contribute their theoretical cell coverage to this counter.
        """
        return {"items": len(self._entries), "buckets": len(self._buckets),
                "indexed_references": self._references - len(self._large),
                "large_items": len(self._large), "references": self._references,
                "revision": self.revision,
                "coverage_computations": self._coverage_computations,
                "max_total_references": self.max_total_references}

    def _frame(self, frame):
        if _name(frame, "frame") != self.frame:
            raise ValueError("frame mismatch: convert explicitly before querying this index")

    def _snapshot(self, entries, buckets, large, references, coverage_computations):
        result = object.__new__(OccupancyIndex)
        replacements = {"_entries": MappingProxyType(entries), "_buckets": MappingProxyType(buckets),
                        "_large": large, "_references": references,
                        "_coverage_computations": coverage_computations, "revision": self.revision + 1}
        for descriptor in fields(self):
            value = replacements.get(descriptor.name, getattr(self, descriptor.name))
            object.__setattr__(result, descriptor.name, value)
        return result

    def with_occupant(self, candidate):
        if type(candidate) is not Occupant:
            raise TypeError("candidate must be an Occupant")
        self._frame(candidate.frame)
        if not all(_contains(self.known_bounds, part) for part in candidate.parts):
            raise ValueError("unknown_region: an occupation must fit inside known_bounds")
        previous = self._entries.get(candidate.id)
        if previous is not None and previous.occupant == candidate:
            return self
        if previous is None and len(self._entries) >= self.max_items:
            raise ValueError("occupant capacity exceeded")
        same_geometry = previous is not None and previous.occupant.parts == candidate.parts
        cells = previous.cells if same_geometry else _coverage(candidate.parts, self.bucket_size, self.max_cells_per_item)
        old_count = 0 if previous is None else 1 if previous.cells is None else len(previous.cells)
        new_count = 1 if cells is None else len(cells)
        references = self._references - old_count + new_count
        if references > self.max_total_references:
            raise ValueError("occupancy reference capacity exceeded")
        entries = dict(self._entries)
        entries[candidate.id] = _Entry(candidate, cells)
        buckets = dict(self._buckets)
        large = self._large
        if not same_geometry:
            if previous is not None:
                if previous.cells is None:
                    large = large - {candidate.id}
                else:
                    for cell in previous.cells:
                        members = buckets[cell] - {candidate.id}
                        if members:
                            buckets[cell] = members
                        else:
                            del buckets[cell]
            if cells is None:
                large = large | {candidate.id}
            else:
                for cell in cells:
                    buckets[cell] = buckets.get(cell, frozenset()) | {candidate.id}
        return self._snapshot(entries, buckets, large, references,
                              self._coverage_computations + int(not same_geometry))

    def without(self, identity):
        identity = _name(identity, "occupant id")
        previous = self._entries[identity]
        entries, buckets, large = dict(self._entries), dict(self._buckets), self._large
        del entries[identity]
        if previous.cells is None:
            large = large - {identity}
            removed_references = 1
        else:
            removed_references = len(previous.cells)
            for cell in previous.cells:
                members = buckets[cell] - {identity}
                if members:
                    buckets[cell] = members
                else:
                    del buckets[cell]
        return self._snapshot(entries, buckets, large, self._references - removed_references,
                              self._coverage_computations)

    def query(self, parts, *, frame=None, exclude_id=None, max_pair_tests=None, tolerance=None):
        """Query with an optional local tolerance, leaving placement policy intact.

        Motion uses zero here for conservative candidate collection before its
        continuous narrow phase applies the index's actual tolerance. The
        override never changes the index or the default used by ``check``.
        """
        parts = _parts(parts)
        self._frame(self.frame if frame is None else frame)
        selected_tolerance = self.tolerance if tolerance is None else _number(tolerance, "tolerance")
        if selected_tolerance < 0:
            raise ValueError("tolerance must be nonnegative")
        if exclude_id is not None:
            exclude_id = _name(exclude_id, "exclude_id")
        budget = self.max_pair_tests if max_pair_tests is None else _limit(
            max_pair_tests, "max_pair_tests", self.max_pair_tests, minimum=0)
        known = all(_contains(self.known_bounds, part) for part in parts)
        cells = _coverage(parts, self.bucket_size, self.max_cells_per_item)
        fallback = cells is None
        if fallback:
            candidates = set(self._entries)
            visits = 0
        else:
            candidates = set(self._large)
            for cell in cells:
                candidates.update(self._buckets.get(cell, ()))
            visits = len(cells)
        candidates.discard(exclude_id)
        identities = sorted(candidates)
        hits, tests, exhausted = [], 0, False
        for identity in identities:
            found = False
            for first in parts:
                for second in self._entries[identity].occupant.parts:
                    if tests >= budget:
                        exhausted = True
                        break
                    tests += 1
                    if _overlap(first, second, selected_tolerance):
                        found = True
                        break
                if found or exhausted:
                    break
            if found:
                hits.append(identity)
            if exhausted:
                break
        complete = known and not exhausted
        reason = "unknown_region" if not known else "budget_exhausted" if exhausted else None
        return OverlapReport(tuple(hits), known, complete, reason, self.revision,
                             len(identities), tests, visits, fallback)

    def check(self, candidate, policy=OverlapPolicy()):
        if type(candidate) is not Occupant:
            raise TypeError("candidate must be an Occupant")
        if type(policy) is not OverlapPolicy:
            raise TypeError("policy must be an OverlapPolicy")
        self._frame(candidate.frame)
        report = self.query(candidate.parts, frame=candidate.frame, exclude_id=candidate.id)
        conflicts = tuple(identity for identity in report.ids
                          if not policy.permits(candidate.category, self.get(identity).category))
        reason = report.reason if not report.complete else "overlap" if conflicts else "allowed"
        return PlacementDecision(report.complete and not conflicts, reason, conflicts, report)
