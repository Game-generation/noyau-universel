"""Static, bounded component composition and exact additive-property balances.

This describes already-declared instances. It neither creates their matter nor
consumes stock. Ownership is a forest; views are references outside that forest.
A balance takes a union of selected subtrees. Missing own contributions remain
explicit, including on an assembly that also has children.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType
from typing import Mapping

from . import codec
from .contracts import ContractError, Origin, StableId, checked_id, checked_int, parse_integer, require_fields
from .values import Quantity, Unit


WIRE_VERSION = 1
MAX_PROPERTIES = 64
MAX_COMPONENTS = 4096
MAX_CONTRIBUTIONS = 4096
MAX_VIEWS = 8192
MAX_SELECTION = 8192


def _key(identity: StableId) -> tuple[str, str]:
    return identity.namespace, identity.value


def _canonical(value: object, expected: type, code: str) -> None:
    if type(value) is not expected:
        raise ContractError(code, f"Expected an exact {expected.__name__} value")


def _sequence(value: object, name: str, maximum: int) -> tuple:
    if type(value) not in (tuple, list):
        raise ContractError("invalid_collection", f"{name} requires a list or tuple")
    if len(value) > maximum:
        raise ContractError("capacity_exceeded", f"{name} exceeds {maximum} entries")
    return tuple(value)


def _wire_sequence(value: object, name: str, maximum: int) -> list:
    if type(value) is not list:
        raise ContractError("invalid_collection", f"{name} requires a JSON list")
    if len(value) > maximum:
        raise ContractError("capacity_exceeded", f"{name} exceeds {maximum} entries")
    return value


def _record(value: object, schema: str, fields: set[str]) -> dict:
    row = require_fields(value, fields | {"schema", "version"}, schema)
    if type(row["schema"]) is not str or row["schema"] != schema:
        raise ContractError("unsupported_schema", f"Expected {schema}")
    if type(row["version"]) is not int or row["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", f"Unsupported version of {schema}")
    return row


def _identities(value: object, name: str, maximum: int, *, deduplicate: bool = False) -> tuple[StableId, ...]:
    identities = _sequence(value, name, maximum)
    for identity in identities:
        checked_id(identity, name)
    unique = set(identities)
    if not deduplicate and len(unique) != len(identities):
        raise ContractError("duplicate_reference", f"{name} contains a repeated identity")
    return tuple(sorted(unique, key=_key))


def _preflight_records(groups: tuple[tuple, ...]) -> None:
    """Reject an oversized aggregate before materialising its entire tree.

    Each already-bounded entry is encoded and released independently. Their
    combined byte length is a lower bound: the final codec admission also
    checks the envelope, separators, cumulative nodes and container depth.
    """
    minimum_bytes = 0
    for entries in groups:
        for entry in entries:
            minimum_bytes += len(codec.dumps(entry.to_wire()).encode("utf-8"))
            if minimum_bytes > codec.MAX_BYTES:
                raise ContractError("json_size", f"JSON exceeds {codec.MAX_BYTES} encoded bytes")


@dataclass(frozen=True, slots=True)
class AdditiveProperty:
    """An explicitly additive scalar property, with its dimension and policy.

    This is a declared contract, not a physical law. Nonnegative contributions
    are the default. Signed quantities require an explicit property policy.
    """

    id: StableId
    dimension: StableId
    definition_version: int = 1
    allow_negative: bool = False

    def __post_init__(self) -> None:
        _canonical(self, AdditiveProperty, "invalid_property")
        checked_id(self.id, "property.id")
        checked_id(self.dimension, "property.dimension")
        checked_int(self.definition_version, "definition_version", 1)
        if type(self.allow_negative) is not bool:
            raise ContractError("invalid_property", "allow_negative must be a boolean")

    def to_wire(self) -> dict:
        _canonical(self, AdditiveProperty, "invalid_property")
        return {"schema": "noyau.additive_property", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "dimension": self.dimension.to_wire(),
                "definition_version": str(self.definition_version), "allow_negative": self.allow_negative}

    @classmethod
    def from_wire(cls, value: object) -> AdditiveProperty:
        row = _record(value, "noyau.additive_property",
                      {"id", "dimension", "definition_version", "allow_negative"})
        return cls(StableId.from_wire(row["id"]), StableId.from_wire(row["dimension"]),
                   parse_integer(row["definition_version"], "definition_version", 1), row["allow_negative"])


@dataclass(frozen=True, slots=True)
class Contribution:
    """One component's own quantity for an explicitly additive property."""

    property_id: StableId
    quantity: Quantity

    def __post_init__(self) -> None:
        _canonical(self, Contribution, "invalid_contribution")
        checked_id(self.property_id, "contribution.property_id")
        if type(self.quantity) is not Quantity:
            raise ContractError("invalid_quantity", "A contribution requires an exact Quantity")

    def to_wire(self) -> dict:
        _canonical(self, Contribution, "invalid_contribution")
        return {"schema": "noyau.component_contribution", "version": WIRE_VERSION,
                "property_id": self.property_id.to_wire(), "quantity": self.quantity.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> Contribution:
        row = _record(value, "noyau.component_contribution", {"property_id", "quantity"})
        return cls(StableId.from_wire(row["property_id"]), Quantity.from_wire(row["quantity"]))


@dataclass(frozen=True, slots=True)
class Component:
    """A declared instance, optionally owning child instances.

    ``own_contributions`` never includes children. A structural grouping with
    no own material must explicitly declare zero to make its balance complete.
    Omitting a contribution means it is unknown, not zero or a cached total.
    """

    id: StableId
    origin: Origin
    own_contributions: tuple[Contribution, ...] = ()
    children: tuple[StableId, ...] = ()

    def __post_init__(self) -> None:
        _canonical(self, Component, "invalid_component")
        checked_id(self.id, "component.id")
        if type(self.origin) is not Origin:
            raise ContractError("invalid_origin", "A component requires an exact Origin")
        contributions = _sequence(self.own_contributions, "own_contributions", MAX_PROPERTIES)
        for contribution in contributions:
            if type(contribution) is not Contribution:
                raise ContractError("invalid_contribution", "Expected exact Contribution values")
        if len({item.property_id for item in contributions}) != len(contributions):
            raise ContractError("duplicate_contribution", "A component declares a property more than once")
        children = _identities(self.children, "children", MAX_COMPONENTS)
        object.__setattr__(self, "own_contributions", tuple(sorted(contributions, key=lambda row: _key(row.property_id))))
        object.__setattr__(self, "children", children)

    def contribution(self, property_id: StableId) -> Contribution | None:
        checked_id(property_id, "property_id")
        return next((row for row in self.own_contributions if row.property_id == property_id), None)

    def to_wire(self) -> dict:
        _canonical(self, Component, "invalid_component")
        return {"schema": "noyau.component", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "origin": self.origin.to_wire(),
                "own_contributions": [row.to_wire() for row in self.own_contributions],
                "children": [identity.to_wire() for identity in self.children]}

    @classmethod
    def from_wire(cls, value: object) -> Component:
        codec.dumps(value)
        row = _record(value, "noyau.component", {"id", "origin", "own_contributions", "children"})
        contributions = _wire_sequence(row["own_contributions"], "own_contributions", MAX_PROPERTIES)
        children = _wire_sequence(row["children"], "children", MAX_COMPONENTS)
        return cls(StableId.from_wire(row["id"]), Origin.from_wire(row["origin"]),
                   tuple(Contribution.from_wire(item) for item in contributions),
                   tuple(StableId.from_wire(identity) for identity in children))


@dataclass(frozen=True, slots=True)
class ViewReference:
    """An external view's reference; it does not own or duplicate a component."""

    id: StableId
    component_id: StableId

    def __post_init__(self) -> None:
        _canonical(self, ViewReference, "invalid_view")
        checked_id(self.id, "view.id")
        checked_id(self.component_id, "view.component_id")

    def to_wire(self) -> dict:
        _canonical(self, ViewReference, "invalid_view")
        return {"schema": "noyau.component_view", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "component_id": self.component_id.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> ViewReference:
        row = _record(value, "noyau.component_view", {"id", "component_id"})
        return cls(StableId.from_wire(row["id"]), StableId.from_wire(row["component_id"]))


@dataclass(frozen=True, slots=True)
class Balance:
    """Exact known sum and an explicit inventory of missing own contributions.

    A report identifies the immutable catalogue and the visited components.
    It does not authenticate their declared properties. ``total`` is available
    only when every visited component declares the requested property.
    """

    catalogue_id: StableId
    property_id: StableId
    roots: tuple[StableId, ...]
    component_ids: tuple[StableId, ...]
    known_total: Quantity
    missing_ids: tuple[StableId, ...]

    def __post_init__(self) -> None:
        _canonical(self, Balance, "invalid_balance")
        checked_id(self.catalogue_id, "balance.catalogue_id")
        checked_id(self.property_id, "balance.property_id")
        roots = _identities(self.roots, "roots", MAX_SELECTION)
        components = _identities(self.component_ids, "component_ids", MAX_COMPONENTS)
        missing = _identities(self.missing_ids, "missing_ids", MAX_COMPONENTS)
        if not set(roots) <= set(components) or not set(missing) <= set(components):
            raise ContractError("invalid_balance", "Roots and missing contributions must belong to the selected components")
        if bool(roots) != bool(components):
            raise ContractError("invalid_balance", "An empty selection must have no selected components")
        if type(self.known_total) is not Quantity:
            raise ContractError("invalid_quantity", "A balance requires an exact Quantity")
        if len(missing) == len(components) and self.known_total.value != 0:
            raise ContractError("invalid_balance", "A balance with no known contributions must have a zero known sum")
        object.__setattr__(self, "roots", roots)
        object.__setattr__(self, "component_ids", components)
        object.__setattr__(self, "missing_ids", missing)
        _preflight_records(((self.catalogue_id, self.property_id, self.known_total),
                            roots, components, missing))
        codec.dumps(self.to_wire())

    @property
    def complete(self) -> bool:
        return not self.missing_ids

    @property
    def total(self) -> Quantity | None:
        return self.known_total if self.complete else None

    def to_wire(self) -> dict:
        _canonical(self, Balance, "invalid_balance")
        return {"schema": "noyau.assembly_balance", "version": WIRE_VERSION,
                "catalogue_id": self.catalogue_id.to_wire(), "property_id": self.property_id.to_wire(),
                "roots": [value.to_wire() for value in self.roots],
                "component_ids": [value.to_wire() for value in self.component_ids],
                "known_total": self.known_total.to_wire(),
                "missing_ids": [value.to_wire() for value in self.missing_ids]}

    @classmethod
    def from_wire(cls, value: object) -> Balance:
        codec.dumps(value)
        row = _record(value, "noyau.assembly_balance",
                      {"catalogue_id", "property_id", "roots", "component_ids", "known_total", "missing_ids"})
        roots = _wire_sequence(row["roots"], "roots", MAX_SELECTION)
        components = _wire_sequence(row["component_ids"], "component_ids", MAX_COMPONENTS)
        missing = _wire_sequence(row["missing_ids"], "missing_ids", MAX_COMPONENTS)
        return cls(StableId.from_wire(row["catalogue_id"]), StableId.from_wire(row["property_id"]),
                   tuple(StableId.from_wire(item) for item in roots),
                   tuple(StableId.from_wire(item) for item in components),
                   Quantity.from_wire(row["known_total"]),
                   tuple(StableId.from_wire(item) for item in missing))


@dataclass(frozen=True, slots=True, init=False)
class Nomenclature:
    """An immutable bounded forest of declared instances and external views.

    All components, properties and units are checked before the catalogue is
    returned. Every child has at most one parent; views do not enter that rule.
    Inputs and imports accept no unresolved component or property reference.
    This value is not a stock ledger, a construction plan or proof of existence.
    """

    id: StableId
    properties: tuple[AdditiveProperty, ...]
    components: tuple[Component, ...]
    views: tuple[ViewReference, ...]
    _property_map: Mapping[StableId, AdditiveProperty] = field(repr=False, compare=False)
    _component_map: Mapping[StableId, Component] = field(repr=False, compare=False)
    _view_map: Mapping[StableId, ViewReference] = field(repr=False, compare=False)
    _parents: Mapping[StableId, StableId] = field(repr=False, compare=False)
    _units: Mapping[StableId, Unit] = field(repr=False, compare=False)
    _roots: tuple[StableId, ...] = field(repr=False, compare=False)

    def __init__(self, id: StableId, properties: tuple[AdditiveProperty, ...],
                 components: tuple[Component, ...], views: tuple[ViewReference, ...] = ()):
        _canonical(self, Nomenclature, "invalid_nomenclature")
        checked_id(id, "nomenclature.id")
        property_values = _sequence(properties, "properties", MAX_PROPERTIES)
        component_values = _sequence(components, "components", MAX_COMPONENTS)
        view_values = _sequence(views, "views", MAX_VIEWS)
        for values, expected, code in ((property_values, AdditiveProperty, "invalid_property"),
                                      (component_values, Component, "invalid_component"),
                                      (view_values, ViewReference, "invalid_view")):
            if any(type(value) is not expected for value in values):
                raise ContractError(code, f"Expected exact {expected.__name__} values")
        if sum(len(component.own_contributions) for component in component_values) > MAX_CONTRIBUTIONS:
            raise ContractError("capacity_exceeded", f"The catalogue exceeds {MAX_CONTRIBUTIONS} own contributions")
        _preflight_records(((id,), property_values, component_values, view_values))
        property_map = {value.id: value for value in property_values}
        component_map = {value.id: value for value in component_values}
        view_map = {value.id: value for value in view_values}
        for values, mapping, code in ((property_values, property_map, "duplicate_property"),
                                     (component_values, component_map, "duplicate_component"),
                                     (view_values, view_map, "duplicate_view")):
            if len(values) != len(mapping):
                raise ContractError(code, "An identity is declared more than once")
        units: dict[StableId, Unit] = {}
        parents: dict[StableId, StableId] = {}
        for component in component_values:
            for contribution in component.own_contributions:
                definition = property_map.get(contribution.property_id)
                if definition is None:
                    raise ContractError("unknown_property", "A component references an undeclared additive property")
                quantity = contribution.quantity
                unit = quantity.unit
                previous = units.get(unit.id)
                if previous is not None and previous != unit:
                    raise ContractError("unit_conflict", "One unit identity has conflicting definitions")
                units[unit.id] = unit
                if unit.dimension != definition.dimension:
                    raise ContractError("incompatible_dimension", "A contribution has the wrong property dimension")
                if not definition.allow_negative and quantity.value < 0:
                    raise ContractError("negative_quantity", "This additive property requires nonnegative own contributions")
            for child in component.children:
                if child not in component_map:
                    raise ContractError("unknown_component", "A child instance must already be declared")
                if child in parents:
                    raise ContractError("multiple_parents", "A component cannot be owned by two parents")
                parents[child] = component.id
        roots = tuple(sorted(set(component_map) - set(parents), key=_key))
        pending = list(roots)
        visited = 0
        while pending:
            component = component_map[pending.pop()]
            visited += 1
            pending.extend(component.children)
        if visited != len(component_map):
            raise ContractError("composition_cycle", "Component ownership must form an acyclic forest")
        for view in view_values:
            if view.component_id not in component_map:
                raise ContractError("unknown_component", "A view must reference a declared instance")
        for name, value in (("id", id), ("properties", tuple(sorted(property_values, key=lambda row: _key(row.id)))),
                            ("components", tuple(sorted(component_values, key=lambda row: _key(row.id)))),
                            ("views", tuple(sorted(view_values, key=lambda row: _key(row.id)))),
                            ("_property_map", MappingProxyType(property_map)),
                            ("_component_map", MappingProxyType(component_map)),
                            ("_view_map", MappingProxyType(view_map)), ("_parents", MappingProxyType(parents)),
                            ("_units", MappingProxyType(units)), ("_roots", roots)):
            object.__setattr__(self, name, value)
        codec.dumps(self.export_state())

    def component(self, component_id: StableId) -> Component | None:
        return self._component_map.get(checked_id(component_id, "component_id"))

    def definition(self, property_id: StableId) -> AdditiveProperty | None:
        return self._property_map.get(checked_id(property_id, "property_id"))

    def view(self, view_id: StableId) -> ViewReference | None:
        return self._view_map.get(checked_id(view_id, "view_id"))

    def resolve_view(self, view_id: StableId) -> Component:
        view = self.view(view_id)
        if view is None:
            raise ContractError("unknown_view", "The requested view is not declared")
        return self._component_map[view.component_id]

    def parent_of(self, component_id: StableId) -> StableId | None:
        if self.component(component_id) is None:
            raise ContractError("unknown_component", "The requested component is not declared")
        return self._parents.get(component_id)

    def roots(self) -> tuple[StableId, ...]:
        return self._roots

    def balance(self, root_ids: tuple[StableId, ...], property_id: StableId, output_unit: Unit) -> Balance:
        roots = _identities(root_ids, "root_ids", MAX_SELECTION, deduplicate=True)
        definition = self.definition(property_id)
        if definition is None:
            raise ContractError("unknown_property", "The requested additive property is not declared")
        if type(output_unit) is not Unit:
            raise ContractError("invalid_unit", "A balance requires an exact output Unit")
        previous = self._units.get(output_unit.id)
        if previous is not None and previous != output_unit:
            raise ContractError("unit_conflict", "The output unit contradicts a declared unit identity")
        if output_unit.dimension != definition.dimension:
            raise ContractError("incompatible_dimension", "The output unit has the wrong property dimension")
        if any(identity not in self._component_map for identity in roots):
            raise ContractError("unknown_component", "Every selected root must be declared")
        pending, visited, missing = list(roots), set(), []
        total = Fraction(0)
        while pending:
            identity = pending.pop()
            if identity in visited:
                continue
            visited.add(identity)
            component = self._component_map[identity]
            contribution = component.contribution(property_id)
            if contribution is None:
                missing.append(identity)
            else:
                quantity = contribution.quantity
                # The exact rational sum is bounded only when published. No
                # intermediate conversion creates a bounded Quantity object.
                total += quantity.value * quantity.unit.scale / output_unit.scale
            pending.extend(component.children)
        return Balance(self.id, property_id, roots, tuple(sorted(visited, key=_key)),
                       Quantity(total, output_unit), tuple(sorted(missing, key=_key)))

    def export_state(self) -> dict:
        _canonical(self, Nomenclature, "invalid_nomenclature")
        return {"schema": "noyau.nomenclature", "version": WIRE_VERSION, "id": self.id.to_wire(),
                "properties": [value.to_wire() for value in self.properties],
                "components": [value.to_wire() for value in self.components],
                "views": [value.to_wire() for value in self.views]}

    @classmethod
    def from_state(cls, value: object) -> Nomenclature:
        codec.dumps(value)
        row = _record(value, "noyau.nomenclature", {"id", "properties", "components", "views"})
        properties = _wire_sequence(row["properties"], "properties", MAX_PROPERTIES)
        components = _wire_sequence(row["components"], "components", MAX_COMPONENTS)
        views = _wire_sequence(row["views"], "views", MAX_VIEWS)
        return cls(StableId.from_wire(row["id"]),
                   tuple(AdditiveProperty.from_wire(item) for item in properties),
                   tuple(Component.from_wire(item) for item in components),
                   tuple(ViewReference.from_wire(item) for item in views))
