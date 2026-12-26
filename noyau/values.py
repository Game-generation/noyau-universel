"""Exact scalar quantities with explicit unit definitions, without a catalogue.

A unit's positive rational ``scale`` relates it to the common reference of its
dimension. The application defines that reference; this module neither infers
dimensions nor converts affine scales such as offset temperatures.

Reduced numerators and positive denominators fit signed 64-bit bounds. All
intermediate arithmetic is exact; only a published result must fit the bounds.
Version 1 wire rationals use reduced, canonical decimal strings. The enclosing
unit or quantity record supplies the schema version.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .contracts import (
    ContractError,
    INT64_MAX,
    StableId,
    checked_id,
    checked_int,
    parse_integer,
    require_fields,
)


WIRE_VERSION = 1
UNIT_SCHEMA = "noyau.unit"
QUANTITY_SCHEMA = "noyau.quantity"


def _exact_fraction(value: object, name: str) -> Fraction:
    if type(value) is int:
        value = Fraction(value)
    elif type(value) is not Fraction:
        raise ContractError("invalid_rational", f"{name} requires an exact int or Fraction")
    checked_int(value.numerator, f"{name}.numerator")
    checked_int(value.denominator, f"{name}.denominator", 1, INT64_MAX)
    return value


def _fraction_to_wire(value: Fraction) -> dict:
    return {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def _fraction_from_wire(value: object, name: str) -> Fraction:
    record = require_fields(value, {"numerator", "denominator"}, name)
    numerator = parse_integer(record["numerator"], f"{name}.numerator")
    denominator = parse_integer(record["denominator"], f"{name}.denominator", 1, INT64_MAX)
    result = Fraction(numerator, denominator)
    if result.numerator != numerator or result.denominator != denominator:
        raise ContractError("noncanonical_rational", f"{name} must already be reduced")
    return result


def _versioned_record(value: object, schema: str, fields: set[str]) -> dict:
    record = require_fields(value, fields | {"schema", "version"}, schema)
    if type(record["schema"]) is not str or record["schema"] != schema:
        raise ContractError("unsupported_schema", f"Expected schema {schema}")
    if type(record["version"]) is not int or record["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", f"Unsupported version of {schema}")
    return record


@dataclass(frozen=True, slots=True)
class Unit:
    """An identified multiplicative unit, independent of any physical domain.

    The host must give a unit identifier one consistent definition. Operations
    detect conflicting definitions when two instances of that ID meet.
    """

    id: StableId
    dimension: StableId
    scale: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        checked_id(self.id, "unit.id", code="invalid_unit")
        checked_id(self.dimension, "unit.dimension", code="invalid_unit")
        scale = _exact_fraction(self.scale, "scale")
        if scale <= 0:
            raise ContractError("invalid_scale", "A unit scale must be strictly positive")
        object.__setattr__(self, "scale", scale)

    def to_wire(self) -> dict:
        return {
            "schema": UNIT_SCHEMA,
            "version": WIRE_VERSION,
            "id": self.id.to_wire(),
            "dimension": self.dimension.to_wire(),
            "scale": _fraction_to_wire(self.scale),
        }

    @classmethod
    def from_wire(cls, value: object) -> Unit:
        record = _versioned_record(value, UNIT_SCHEMA, {"id", "dimension", "scale"})
        return cls(
            StableId.from_wire(record["id"]),
            StableId.from_wire(record["dimension"]),
            _fraction_from_wire(record["scale"], "scale"),
        )


def _compatible_units(source: Unit, target: object) -> Unit:
    if type(source) is not Unit or type(target) is not Unit:
        raise ContractError("invalid_unit", "Conversion requires exact Unit values")
    if source.id == target.id and source != target:
        raise ContractError("unit_conflict", "One unit identity has conflicting definitions")
    if source.dimension != target.dimension:
        raise ContractError("incompatible_dimension", "Quantities have different dimensions")
    return target


@dataclass(frozen=True, slots=True)
class Quantity:
    """An immutable exact scalar, including signed values when appropriate.

    Admissible application ranges (for example a nonnegative amount) belong to
    the consuming capability. Addition and subtraction retain the left unit.
    No implicit conversion from a float, bool or another numeric class occurs.
    Unit and Quantity subclasses are likewise outside this portable contract.
    """

    value: Fraction
    unit: Unit

    def __post_init__(self) -> None:
        if type(self.unit) is not Unit:
            raise ContractError("invalid_unit", "A quantity requires an exact Unit")
        object.__setattr__(self, "value", _exact_fraction(self.value, "value"))

    def convert_to(self, unit: Unit) -> Quantity:
        if type(self) is not Quantity:
            raise ContractError("invalid_quantity", "Conversion requires an exact Quantity")
        target = _compatible_units(self.unit, unit)
        return Quantity(self.value * self.unit.scale / target.scale, target)

    def __add__(self, other: Quantity) -> Quantity:
        if type(self) is not Quantity or type(other) is not Quantity:
            raise ContractError("invalid_quantity", "Addition requires exact Quantity values")
        _compatible_units(self.unit, other.unit)
        # Do not publish or bound an intermediate converted quantity: an exact
        # cancellation can make the final result representable.
        return Quantity(self.value + other.value * other.unit.scale / self.unit.scale, self.unit)

    def __sub__(self, other: Quantity) -> Quantity:
        if type(self) is not Quantity or type(other) is not Quantity:
            raise ContractError("invalid_quantity", "Subtraction requires exact Quantity values")
        _compatible_units(self.unit, other.unit)
        return Quantity(self.value - other.value * other.unit.scale / self.unit.scale, self.unit)

    def to_wire(self) -> dict:
        return {
            "schema": QUANTITY_SCHEMA,
            "version": WIRE_VERSION,
            "value": _fraction_to_wire(self.value),
            "unit": self.unit.to_wire(),
        }

    @classmethod
    def from_wire(cls, value: object) -> Quantity:
        record = _versioned_record(value, QUANTITY_SCHEMA, {"value", "unit"})
        return cls(
            _fraction_from_wire(record["value"], "value"),
            Unit.from_wire(record["unit"]),
        )
