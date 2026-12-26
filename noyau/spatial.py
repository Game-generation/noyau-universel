"""Exact static spatial values: addresses, frames and oriented interfaces.

This bounded reference profile accepts 2D/3D signed axis permutations (including
reflections), rational translations and explicit multiplicative units. It is not
a floating-point geometry engine, an occupancy store or a navigation service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType
from typing import Mapping

from . import codec
from .contracts import ContractError, StableId, checked_id, checked_int, parse_integer, require_fields
from .values import (Quantity, Unit, _compatible_units, _exact_fraction,
                     _fraction_from_wire, _fraction_to_wire)


WIRE_VERSION = 1
MAX_FRAMES = 256
MAX_FRAME_DEPTH = 64
MAX_INTERFACES = 1024


def _canonical_type(actual, expected):
    if actual is not expected:
        raise ContractError("invalid_spatial_value", f"Expected the exact {expected.__name__} type")


def _record(value, schema, fields):
    codec.dumps(value)
    row = require_fields(value, fields | {"schema", "version"}, schema)
    if type(row["schema"]) is not str or row["schema"] != schema:
        raise ContractError("unsupported_schema", f"Expected {schema}")
    if type(row["version"]) is not int or row["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", f"Unsupported version of {schema}")
    return row


def _dimension(value):
    checked_int(value, "dimensions", 2, 3)
    return value


def _coordinates(value, name):
    if type(value) is not tuple or len(value) not in (2, 3):
        raise ContractError("invalid_coordinates", f"{name} requires a tuple of 2 or 3 coordinates")
    return tuple(_exact_fraction(item, name) for item in value)


def _coordinate_wire(value, name):
    if type(value) is not list or len(value) not in (2, 3):
        raise ContractError("invalid_coordinates", f"{name} requires a list of 2 or 3 coordinates")
    return tuple(_fraction_from_wire(item, name) for item in value)


def _identity_key(value):
    return value.namespace, value.value


@dataclass(frozen=True, slots=True)
class PlaceAddress:
    """An identified place in an identified support; no geometry is required."""

    space: StableId
    place: StableId

    def __post_init__(self):
        checked_id(self.space, "address.space")
        checked_id(self.place, "address.place")

    def to_wire(self):
        _canonical_type(type(self), PlaceAddress)
        return {"schema": "noyau.place_address", "version": WIRE_VERSION,
                "space": self.space.to_wire(), "place": self.place.to_wire()}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, PlaceAddress)
        row = _record(value, "noyau.place_address", {"space", "place"})
        return cls(StableId.from_wire(row["space"]), StableId.from_wire(row["place"]))


@dataclass(frozen=True, slots=True)
class CellAddress:
    """An integer index in a support; this does not assert cell existence."""

    space: StableId
    indices: tuple[int, ...]

    def __post_init__(self):
        checked_id(self.space, "cell.space")
        if type(self.indices) is not tuple or len(self.indices) not in (2, 3):
            raise ContractError("invalid_coordinates", "Cell indices require a tuple of dimension 2 or 3")
        for item in self.indices:
            checked_int(item, "cell.index")

    def to_wire(self):
        _canonical_type(type(self), CellAddress)
        return {"schema": "noyau.cell_address", "version": WIRE_VERSION,
                "space": self.space.to_wire(), "indices": [str(item) for item in self.indices]}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, CellAddress)
        row = _record(value, "noyau.cell_address", {"space", "indices"})
        if type(row["indices"]) is not list or len(row["indices"]) not in (2, 3):
            raise ContractError("invalid_coordinates", "Cell indices require a list of dimension 2 or 3")
        return cls(StableId.from_wire(row["space"]),
                   tuple(parse_integer(item, "cell.index") for item in row["indices"]))


def _address(value):
    if type(value) not in (PlaceAddress, CellAddress):
        raise ContractError("invalid_address", "Expected an exact place or cell address")
    return value


def _address_from_wire(value):
    if type(value) is not dict:
        raise ContractError("invalid_address", "Expected a portable place or cell address")
    if value.get("schema") == "noyau.place_address":
        return PlaceAddress.from_wire(value)
    if value.get("schema") == "noyau.cell_address":
        return CellAddress.from_wire(value)
    raise ContractError("unsupported_schema", "Unknown address schema")


def _address_key(value):
    if type(value) is PlaceAddress:
        return ("place", _identity_key(value.space), _identity_key(value.place))
    return ("cell", _identity_key(value.space), value.indices)


@dataclass(frozen=True, slots=True)
class Point:
    frame: StableId
    coordinates: tuple[Fraction, ...]
    unit: Unit

    def __post_init__(self):
        checked_id(self.frame, "point.frame")
        if type(self.unit) is not Unit:
            raise ContractError("invalid_unit", "A point requires an exact Unit")
        object.__setattr__(self, "coordinates", _coordinates(self.coordinates, "point.coordinates"))

    def to_wire(self):
        _canonical_type(type(self), Point)
        return {"schema": "noyau.point", "version": WIRE_VERSION,
                "frame": self.frame.to_wire(), "unit": self.unit.to_wire(),
                "coordinates": [_fraction_to_wire(item) for item in self.coordinates]}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, Point)
        row = _record(value, "noyau.point", {"frame", "unit", "coordinates"})
        return cls(StableId.from_wire(row["frame"]),
                   _coordinate_wire(row["coordinates"], "point.coordinates"), Unit.from_wire(row["unit"]))


@dataclass(frozen=True, slots=True)
class Vector:
    frame: StableId
    coordinates: tuple[Fraction, ...]
    unit: Unit

    def __post_init__(self):
        checked_id(self.frame, "vector.frame")
        if type(self.unit) is not Unit:
            raise ContractError("invalid_unit", "A vector requires an exact Unit")
        object.__setattr__(self, "coordinates", _coordinates(self.coordinates, "vector.coordinates"))

    def to_wire(self):
        _canonical_type(type(self), Vector)
        return {"schema": "noyau.vector", "version": WIRE_VERSION,
                "frame": self.frame.to_wire(), "unit": self.unit.to_wire(),
                "coordinates": [_fraction_to_wire(item) for item in self.coordinates]}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, Vector)
        row = _record(value, "noyau.vector", {"frame", "unit", "coordinates"})
        return cls(StableId.from_wire(row["frame"]),
                   _coordinate_wire(row["coordinates"], "vector.coordinates"), Unit.from_wire(row["unit"]))


def _axes(value, dimensions):
    if (type(value) is not tuple or len(value) != dimensions
            or any(type(axis) is not int for axis in value)
            or {abs(axis) for axis in value} != set(range(1, dimensions + 1))):
        raise ContractError("invalid_axes", "Axes must be a signed permutation of 1..dimensions")
    return value


def _orient(values, axes):
    return tuple(values[abs(axis) - 1] * (1 if axis > 0 else -1) for axis in axes)


def _unorient(values, axes):
    result = [Fraction(0)] * len(axes)
    for value, axis in zip(values, axes):
        result[abs(axis) - 1] = value * (1 if axis > 0 else -1)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class Frame:
    """Static frame; offset is in the parent frame's unit.

    Axes describe each parent output component, e.g. (-2, 1) maps (x,y)
    to (-y,x). Roots must explicitly have identity axes and a zero offset.
    """

    id: StableId
    space: StableId
    dimensions: int
    unit: Unit
    parent: StableId | None = None
    axes: tuple[int, ...] | None = None
    offset: tuple[Fraction, ...] | None = None

    def __post_init__(self):
        checked_id(self.id, "frame.id")
        checked_id(self.space, "frame.space")
        _dimension(self.dimensions)
        if type(self.unit) is not Unit:
            raise ContractError("invalid_unit", "A frame requires an exact Unit")
        if self.parent is not None:
            checked_id(self.parent, "frame.parent")
            if self.parent == self.id:
                raise ContractError("frame_cycle", "A frame cannot parent itself")
        axes = tuple(range(1, self.dimensions + 1)) if self.axes is None else self.axes
        offset = (Fraction(0),) * self.dimensions if self.offset is None else self.offset
        _axes(axes, self.dimensions)
        offset = _coordinates(offset, "frame.offset")
        if len(offset) != self.dimensions:
            raise ContractError("dimension_mismatch", "Offset and frame dimensions differ")
        if self.parent is None and (axes != tuple(range(1, self.dimensions + 1)) or any(offset)):
            raise ContractError("invalid_root", "A root requires identity axes and zero offset")
        object.__setattr__(self, "axes", axes)
        object.__setattr__(self, "offset", offset)

    def to_wire(self):
        _canonical_type(type(self), Frame)
        return {"schema": "noyau.frame", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "space": self.space.to_wire(), "dimensions": self.dimensions,
                "unit": self.unit.to_wire(), "parent": None if self.parent is None else self.parent.to_wire(),
                "axes": list(self.axes), "offset": [_fraction_to_wire(item) for item in self.offset]}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, Frame)
        row = _record(value, "noyau.frame", {"id", "space", "dimensions", "unit", "parent", "axes", "offset"})
        if type(row["axes"]) is not list:
            raise ContractError("invalid_axes", "Axes require a list")
        return cls(StableId.from_wire(row["id"]), StableId.from_wire(row["space"]), row["dimensions"],
                   Unit.from_wire(row["unit"]),
                   None if row["parent"] is None else StableId.from_wire(row["parent"]),
                   tuple(row["axes"]), _coordinate_wire(row["offset"], "frame.offset"))


@dataclass(frozen=True, slots=True)
class FrameSet:
    """Immutable bounded forest with explicit units and complete validation."""

    frames: tuple[Frame, ...]
    _index: Mapping[StableId, Frame] = field(init=False, repr=False, compare=False, hash=False)
    _units: Mapping[StableId, Unit] = field(init=False, repr=False, compare=False, hash=False)

    def __post_init__(self):
        if type(self.frames) is not tuple or len(self.frames) > MAX_FRAMES:
            raise ContractError("frame_limit", f"Expected at most {MAX_FRAMES} frames in a tuple")
        index, units = {}, {}
        for frame in self.frames:
            if type(frame) is not Frame:
                raise ContractError("invalid_frame", "Expected exact Frame values")
            if frame.id in index:
                raise ContractError("duplicate_frame", "A frame ID is defined more than once")
            if frame.unit.id in units and units[frame.unit.id] != frame.unit:
                raise ContractError("unit_conflict", "One unit identity has conflicting definitions")
            index[frame.id], units[frame.unit.id] = frame, frame.unit
        for frame in self.frames:
            if frame.parent is not None:
                parent = index.get(frame.parent)
                if parent is None:
                    raise ContractError("unknown_frame", "A parent frame is absent")
                if parent.space != frame.space:
                    raise ContractError("space_mismatch", "Parent and child belong to different spaces")
                if parent.dimensions != frame.dimensions:
                    raise ContractError("dimension_mismatch", "Parent and child dimensions differ")
                _compatible_units(frame.unit, parent.unit)
            seen, current = set(), frame
            while current is not None:
                if current.id in seen:
                    raise ContractError("frame_cycle", "Frame parent references contain a cycle")
                seen.add(current.id)
                if len(seen) > MAX_FRAME_DEPTH:
                    raise ContractError("frame_depth", f"A frame path exceeds {MAX_FRAME_DEPTH} frames")
                current = None if current.parent is None else index.get(current.parent)
        object.__setattr__(self, "frames", tuple(sorted(self.frames, key=lambda value: _identity_key(value.id))))
        object.__setattr__(self, "_index", MappingProxyType(index))
        object.__setattr__(self, "_units", MappingProxyType(units))
        codec.dumps(self.to_wire())

    def get(self, identity: StableId) -> Frame:
        checked_id(identity, "frame.id")
        try:
            return self._index[identity]
        except KeyError:
            raise ContractError("unknown_frame", "No frame has this identity") from None

    def _lineage(self, identity):
        result = []
        frame = self.get(identity)
        while True:
            result.append(frame)
            if frame.parent is None:
                return result
            frame = self._index[frame.parent]

    def transform(self, value: Point | Vector, target: StableId, unit: Unit | None = None):
        """Transform through the lowest common ancestor; bound only the result.

        Intermediate fractions remain exact even if they temporarily exceed
        the public signed-64-bit numerator/denominator bounds.
        """
        if type(self) is not FrameSet or type(value) not in (Point, Vector):
            raise ContractError("invalid_spatial_value", "Expected an exact FrameSet and Point or Vector")
        source, destination = self.get(value.frame), self.get(target)
        if source.space != destination.space:
            raise ContractError("space_mismatch", "No transform between different declared spaces")
        if source.dimensions != destination.dimensions or len(value.coordinates) != source.dimensions:
            raise ContractError("dimension_mismatch", "Coordinate and frame dimensions differ")
        unit = destination.unit if unit is None else unit
        for candidate, declared in ((value.unit, source.unit), (unit, destination.unit)):
            _compatible_units(candidate, declared)
            if candidate.id in self._units and self._units[candidate.id] != candidate:
                raise ContractError("unit_conflict", "The supplied unit conflicts with the frame definitions")
        _compatible_units(value.unit, unit)
        left, right = self._lineage(source.id), self._lineage(destination.id)
        positions = {frame.id: index for index, frame in enumerate(right)}
        match = next(((index, positions[frame.id]) for index, frame in enumerate(left)
                      if frame.id in positions), None)
        if match is None:
            raise ContractError("disconnected_frames", "Frames have no declared common ancestor")
        up, down = match
        values = tuple(item * value.unit.scale / source.unit.scale for item in value.coordinates)
        is_point = type(value) is Point
        for frame in left[:up]:
            parent = self._index[frame.parent]
            values = tuple(item * frame.unit.scale / parent.unit.scale
                           for item in _orient(values, frame.axes))
            if is_point:
                values = tuple(item + shift for item, shift in zip(values, frame.offset))
        for frame in reversed(right[:down]):
            parent = self._index[frame.parent]
            if is_point:
                values = tuple(item - shift for item, shift in zip(values, frame.offset))
            values = tuple(item * parent.unit.scale / frame.unit.scale
                           for item in _unorient(values, frame.axes))
        values = tuple(item * destination.unit.scale / unit.scale for item in values)
        return type(value)(destination.id, values, unit)

    def to_wire(self):
        _canonical_type(type(self), FrameSet)
        return {"schema": "noyau.frame_set", "version": WIRE_VERSION,
                "frames": [frame.to_wire() for frame in self.frames]}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, FrameSet)
        row = _record(value, "noyau.frame_set", {"frames"})
        if type(row["frames"]) is not list or len(row["frames"]) > MAX_FRAMES:
            raise ContractError("frame_limit", f"Expected at most {MAX_FRAMES} frames")
        return cls(tuple(Frame.from_wire(frame) for frame in row["frames"]))


@dataclass(frozen=True, slots=True)
class GridProfile:
    """Optional regular grid addressing, with no allocation or occupancy state.

    ``space`` names the cell-address support; ``frame`` names the coordinate
    frame where the grid origin is zero and axes have their usual order.
    ``step`` is the same positive exact length along every axis.
    """

    space: StableId
    frame: StableId
    dimensions: int
    step: Quantity

    def __post_init__(self):
        checked_id(self.space, "grid.space")
        checked_id(self.frame, "grid.frame")
        _dimension(self.dimensions)
        if type(self.step) is not Quantity:
            raise ContractError("invalid_quantity", "A grid step requires an exact Quantity")
        if self.step.value <= 0:
            raise ContractError("invalid_grid_step", "Grid step must be positive")

    def corner(self, address: CellAddress) -> Point:
        if type(self) is not GridProfile or type(address) is not CellAddress:
            raise ContractError("invalid_address", "Expected an exact grid and cell address")
        if address.space != self.space:
            raise ContractError("space_mismatch", "Cell belongs to a different grid support")
        if len(address.indices) != self.dimensions:
            raise ContractError("dimension_mismatch", "Cell and grid dimensions differ")
        return Point(self.frame, tuple(index * self.step.value for index in address.indices), self.step.unit)

    def locate(self, point: Point) -> CellAddress:
        """Return the mathematical half-open cell, without asserting availability."""
        if type(self) is not GridProfile or type(point) is not Point:
            raise ContractError("invalid_spatial_value", "Expected an exact grid and Point")
        if point.frame != self.frame:
            raise ContractError("frame_mismatch", "Transform the point to the grid frame explicitly")
        if len(point.coordinates) != self.dimensions:
            raise ContractError("dimension_mismatch", "Point and grid dimensions differ")
        _compatible_units(point.unit, self.step.unit)
        indices = tuple((item * point.unit.scale / self.step.unit.scale) // self.step.value
                        for item in point.coordinates)
        return CellAddress(self.space, indices)

    def to_wire(self):
        _canonical_type(type(self), GridProfile)
        return {"schema": "noyau.grid_profile", "version": WIRE_VERSION,
                "space": self.space.to_wire(), "frame": self.frame.to_wire(),
                "dimensions": self.dimensions, "step": self.step.to_wire()}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, GridProfile)
        row = _record(value, "noyau.grid_profile", {"space", "frame", "dimensions", "step"})
        return cls(StableId.from_wire(row["space"]), StableId.from_wire(row["frame"]),
                   row["dimensions"], Quantity.from_wire(row["step"]))


@dataclass(frozen=True, slots=True)
class Endpoint:
    """Explicit availability of one named region, without inventing its state."""

    status: str
    address: PlaceAddress | CellAddress

    def __post_init__(self):
        if type(self.status) is not str or self.status not in {"known", "unknown", "exterior"}:
            raise ContractError("invalid_availability", "Endpoint status must be known, unknown or exterior")
        _address(self.address)

    def to_wire(self):
        _canonical_type(type(self), Endpoint)
        return {"schema": "noyau.spatial_endpoint", "version": WIRE_VERSION,
                "status": self.status, "address": self.address.to_wire()}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, Endpoint)
        row = _record(value, "noyau.spatial_endpoint", {"status", "address"})
        return cls(row["status"], _address_from_wire(row["address"]))


@dataclass(frozen=True, slots=True)
class Interface:
    """One host-assigned canonical boundary ID with two orientable sides.

    The stored endpoint order is canonical by address, independent of input
    order. Different boundaries may connect the same pair of places.
    """

    id: StableId
    first: Endpoint
    second: Endpoint

    def __post_init__(self):
        checked_id(self.id, "interface.id")
        if type(self.first) is not Endpoint or type(self.second) is not Endpoint:
            raise ContractError("invalid_endpoint", "An interface requires exact endpoints")
        if self.first.address == self.second.address:
            raise ContractError("invalid_interface", "An interface requires distinct addresses")
        if _address_key(self.first.address) > _address_key(self.second.address):
            first, second = self.second, self.first
            object.__setattr__(self, "first", first)
            object.__setattr__(self, "second", second)

    def view_from(self, address: PlaceAddress | CellAddress):
        if type(self) is not Interface:
            raise ContractError("invalid_interface", "Expected an exact Interface")
        _address(address)
        if address == self.first.address:
            return InterfaceView(self, 1)
        if address == self.second.address:
            return InterfaceView(self, -1)
        raise ContractError("unknown_endpoint", "Address is not an endpoint of this interface")

    def to_wire(self):
        _canonical_type(type(self), Interface)
        return {"schema": "noyau.spatial_interface", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "first": self.first.to_wire(), "second": self.second.to_wire()}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, Interface)
        row = _record(value, "noyau.spatial_interface", {"id", "first", "second"})
        result = cls(StableId.from_wire(row["id"]), Endpoint.from_wire(row["first"]), Endpoint.from_wire(row["second"]))
        if result.first.to_wire() != row["first"]:
            raise ContractError("noncanonical_interface", "Endpoints must use canonical address order")
        return result


@dataclass(frozen=True, slots=True)
class InterfaceView:
    """Derived orientation of the same interface, not a second boundary."""

    interface: Interface
    orientation: int

    def __post_init__(self):
        if type(self.interface) is not Interface:
            raise ContractError("invalid_interface", "Expected an exact Interface")
        if type(self.orientation) is not int or self.orientation not in (-1, 1):
            raise ContractError("invalid_orientation", "Interface orientation is -1 or +1")

    @property
    def id(self):
        return self.interface.id

    @property
    def source(self):
        return self.interface.first if self.orientation == 1 else self.interface.second

    @property
    def target(self):
        return self.interface.second if self.orientation == 1 else self.interface.first

    def reversed(self):
        if type(self) is not InterfaceView:
            raise ContractError("invalid_interface", "Expected an exact InterfaceView")
        return InterfaceView(self.interface, -self.orientation)


@dataclass(frozen=True, slots=True)
class InterfaceSet:
    """Immutable interface definitions indexed only by their declared ID.

    It checks duplicate definitions, not geometric coincidence. Hosts remain
    responsible for assigning one canonical ID to one physical boundary.
    """

    interfaces: tuple[Interface, ...]
    _index: Mapping[StableId, Interface] = field(init=False, repr=False, compare=False, hash=False)

    def __post_init__(self):
        if type(self.interfaces) is not tuple or len(self.interfaces) > MAX_INTERFACES:
            raise ContractError("interface_limit", f"Expected at most {MAX_INTERFACES} interfaces in a tuple")
        index = {}
        statuses = {}
        for item in self.interfaces:
            if type(item) is not Interface:
                raise ContractError("invalid_interface", "Expected exact Interface values")
            if item.id in index:
                raise ContractError("duplicate_interface", "One interface ID is defined more than once")
            index[item.id] = item
            for endpoint in (item.first, item.second):
                previous = statuses.get(endpoint.address)
                if previous is not None and previous != endpoint.status:
                    raise ContractError("availability_conflict", "One named region has contradictory availability")
                statuses[endpoint.address] = endpoint.status
        object.__setattr__(self, "interfaces", tuple(sorted(self.interfaces, key=lambda item: _identity_key(item.id))))
        object.__setattr__(self, "_index", MappingProxyType(index))
        codec.dumps(self.to_wire())

    def get(self, identity):
        checked_id(identity, "interface.id")
        try:
            return self._index[identity]
        except KeyError:
            raise ContractError("unknown_interface", "No interface has this identity") from None

    def to_wire(self):
        _canonical_type(type(self), InterfaceSet)
        return {"schema": "noyau.interface_set", "version": WIRE_VERSION,
                "interfaces": [item.to_wire() for item in self.interfaces]}

    @classmethod
    def from_wire(cls, value):
        _canonical_type(cls, InterfaceSet)
        row = _record(value, "noyau.interface_set", {"interfaces"})
        if type(row["interfaces"]) is not list or len(row["interfaces"]) > MAX_INTERFACES:
            raise ContractError("interface_limit", f"Expected at most {MAX_INTERFACES} interfaces")
        return cls(tuple(Interface.from_wire(item) for item in row["interfaces"]))
