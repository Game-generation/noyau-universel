"""Static directed and contextual relations, independent of space and time.

All semantic facts are explicit immutable values. The index represents only
supplied links, supports parallel links with distinct IDs, and never derives
reciprocity, awareness, access rights or evolution. Runtime callbacks and a
mutation protocol belong to later, optional compositions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from types import MappingProxyType
from typing import Mapping

from . import codec
from .contracts import ContractError, StableId, checked_id, checked_int, parse_integer, require_fields
from .values import _exact_fraction, _fraction_from_wire, _fraction_to_wire


WIRE_VERSION = 1
MAX_LINKS = 16_384
MAX_DIMENSIONS = 64


def _record(value: object, schema: str, fields: set[str]) -> dict:
    codec.dumps(value)
    row = require_fields(value, fields | {"schema", "version"}, schema)
    if type(row["schema"]) is not str or row["schema"] != schema:
        raise ContractError("unsupported_schema", f"Expected schema {schema}")
    if type(row["version"]) is not int or row["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", f"Unsupported version of {schema}")
    return row


def _sequence(value: object, maximum: int, name: str) -> tuple:
    # Check cardinality before iteration/copy; an iterator may be unbounded.
    if type(value) not in (tuple, list):
        raise ContractError("invalid_collection", f"{name} requires a plain tuple or list")
    if len(value) > maximum:
        raise ContractError("capacity_exceeded", f"{name} exceeds {maximum} entries")
    return tuple(value)


def _id_order(value: StableId) -> tuple[str, str]:
    return value.namespace, value.value


@dataclass(frozen=True, slots=True)
class ScalarScale:
    """Versioned abstract scalar dimension; this is not a physical SI unit.

    Bounds are inclusive exact rationals. A semantic ID and version must have
    one definition when values meet in an index. Distinct versions may coexist
    but no conversion or averaging rule is inferred between them.
    """

    id: StableId
    version: int
    minimum: Fraction
    maximum: Fraction

    def __post_init__(self) -> None:
        checked_id(self.id, "scale.id", code="invalid_scale")
        checked_int(self.version, "scale.version", 1)
        minimum = _exact_fraction(self.minimum, "scale.minimum")
        maximum = _exact_fraction(self.maximum, "scale.maximum")
        if minimum > maximum:
            raise ContractError("invalid_bounds", "Scale minimum exceeds maximum")
        object.__setattr__(self, "minimum", minimum)
        object.__setattr__(self, "maximum", maximum)
        # The value must be independently exchangeable under the active codec.
        codec.dumps(self.to_wire())

    def to_wire(self) -> dict:
        if type(self) is not ScalarScale:
            raise ContractError("invalid_scale", "Expected an exact ScalarScale")
        return {"schema": "noyau.relation_scale", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "definition_version": str(self.version),
                "minimum": _fraction_to_wire(self.minimum), "maximum": _fraction_to_wire(self.maximum)}

    @classmethod
    def from_wire(cls, value: object) -> ScalarScale:
        row = _record(value, "noyau.relation_scale", {"id", "definition_version", "minimum", "maximum"})
        return cls(StableId.from_wire(row["id"]), parse_integer(row["definition_version"], "scale.version", 1),
                   _fraction_from_wire(row["minimum"], "scale.minimum"),
                   _fraction_from_wire(row["maximum"], "scale.maximum"))


@dataclass(frozen=True, slots=True)
class RelationValue:
    """An explicitly declared dimension, with unknown or known exact value."""

    scale: ScalarScale
    value: Fraction | None = None

    def __post_init__(self) -> None:
        if type(self.scale) is not ScalarScale:
            raise ContractError("invalid_scale", "A relational dimension requires an exact ScalarScale")
        if self.value is not None:
            value = _exact_fraction(self.value, "dimension.value")
            if not self.scale.minimum <= value <= self.scale.maximum:
                raise ContractError("value_out_of_range", "Value is outside its declared scale")
            object.__setattr__(self, "value", value)
        codec.dumps(self.to_wire())

    def to_wire(self) -> dict:
        if type(self) is not RelationValue:
            raise ContractError("invalid_dimension", "Expected an exact RelationValue")
        return {"schema": "noyau.relation_value", "version": WIRE_VERSION,
                "scale": self.scale.to_wire(),
                "value": None if self.value is None else _fraction_to_wire(self.value)}

    @classmethod
    def from_wire(cls, value: object) -> RelationValue:
        row = _record(value, "noyau.relation_value", {"scale", "value"})
        return cls(ScalarScale.from_wire(row["scale"]),
                   None if row["value"] is None else _fraction_from_wire(row["value"], "dimension.value"))


@dataclass(frozen=True, slots=True)
class RelationLink:
    """An identified direction and context; dimensions are optional facts.

    Participant, kind and context IDs are external references. A self-link is
    permitted. Multiple distinct IDs may describe the same endpoint/type/context
    tuple. The host chooses their meaning; this value implies no awareness.
    """

    id: StableId
    source: StableId
    target: StableId
    kind: StableId
    context: StableId
    dimensions: tuple[RelationValue, ...] = ()

    def __post_init__(self) -> None:
        for name in ("id", "source", "target", "kind", "context"):
            checked_id(getattr(self, name), "relation." + name, code="invalid_relation")
        dimensions = _sequence(self.dimensions, MAX_DIMENSIONS, "dimensions")
        identities = set()
        for value in dimensions:
            if type(value) is not RelationValue:
                raise ContractError("invalid_dimension", "Expected exact RelationValue entries")
            if value.scale.id in identities:
                raise ContractError("duplicate_dimension", "A link may declare a dimension ID only once")
            identities.add(value.scale.id)
        object.__setattr__(self, "dimensions", tuple(sorted(dimensions, key=lambda value: _id_order(value.scale.id))))
        codec.dumps(self.to_wire())

    def dimension(self, dimension_id: StableId) -> RelationValue | None:
        """None is undeclared; a returned value whose value is None is unknown."""
        checked_id(dimension_id, "dimension_id")
        return next((value for value in self.dimensions if value.scale.id == dimension_id), None)

    def to_wire(self) -> dict:
        if type(self) is not RelationLink:
            raise ContractError("invalid_relation", "Expected an exact RelationLink")
        return {"schema": "noyau.relation_link", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "source": self.source.to_wire(), "target": self.target.to_wire(),
                "kind": self.kind.to_wire(), "context": self.context.to_wire(),
                "dimensions": [value.to_wire() for value in self.dimensions]}

    @classmethod
    def from_wire(cls, value: object) -> RelationLink:
        row = _record(value, "noyau.relation_link", {"id", "source", "target", "kind", "context", "dimensions"})
        if type(row["dimensions"]) is not list:
            raise ContractError("invalid_collection", "Wire dimensions require a plain list")
        dimensions = _sequence(row["dimensions"], MAX_DIMENSIONS, "dimensions")
        return cls(*(StableId.from_wire(row[name]) for name in ("id", "source", "target", "kind", "context")),
                   tuple(RelationValue.from_wire(value) for value in dimensions))


@dataclass(frozen=True, slots=True)
class DimensionReading:
    """Pure query view distinguishing four states; not a persistence schema."""

    status: str
    scale: ScalarScale | None = None
    value: Fraction | None = None

    def __post_init__(self) -> None:
        if type(self) is not DimensionReading:
            raise ContractError("invalid_reading", "Expected an exact DimensionReading")
        if type(self.status) is not str or self.status not in {"missing_link", "undeclared", "unknown", "known"}:
            raise ContractError("invalid_reading", "Unknown dimension reading status")
        if self.status in {"missing_link", "undeclared"}:
            if self.scale is not None or self.value is not None:
                raise ContractError("invalid_reading", "An absent dimension has no inferred definition or value")
            return
        if type(self.scale) is not ScalarScale:
            raise ContractError("invalid_scale", "A declared dimension requires its exact scale")
        if self.status == "unknown":
            if self.value is not None:
                raise ContractError("invalid_reading", "An unknown dimension has no numeric value")
            return
        value = _exact_fraction(self.value, "reading.value")
        if not self.scale.minimum <= value <= self.scale.maximum:
            raise ContractError("value_out_of_range", "Reading is outside its declared scale")
        object.__setattr__(self, "value", value)

    def to_wire(self) -> dict:
        if type(self) is not DimensionReading:
            raise ContractError("invalid_reading", "Expected an exact DimensionReading")
        return {"status": self.status, "scale": None if self.scale is None else self.scale.to_wire(),
                "value": None if self.value is None else _fraction_to_wire(self.value)}


@dataclass(frozen=True, slots=True, init=False)
class RelationIndex:
    """Immutable bounded collection, indexed only by supplied relations.

    This is a static value/index, not another owner or transaction protocol.
    Build a new index to describe a different configuration; publishing it and
    supplying a reason for changes remain the host's responsibility.
    """

    id: StableId
    links: tuple[RelationLink, ...]
    max_links: int
    _by_id: Mapping[StableId, RelationLink] = field(repr=False, compare=False, hash=False)
    _filters: Mapping[str, Mapping[StableId, tuple[RelationLink, ...]]] = field(repr=False, compare=False, hash=False)

    def __init__(self, id: StableId, links: tuple[RelationLink, ...] = (), *, max_links: int = 1024):
        if type(self) is not RelationIndex:
            raise ContractError("invalid_relations", "Expected an exact RelationIndex")
        checked_id(id, "relations.id")
        checked_int(max_links, "max_links", 1, MAX_LINKS)
        supplied = _sequence(links, max_links, "links")
        by_id = {}
        definitions = {}
        wire_links = []
        wire_bytes = 0
        for link in supplied:
            if type(link) is not RelationLink:
                raise ContractError("invalid_relation", "Expected exact RelationLink entries")
            if link.id in by_id:
                raise ContractError("duplicate_relation", "A link ID may occur only once in an index")
            by_id[link.id] = link
            for value in link.dimensions:
                key = value.scale.id, value.scale.version
                previous = definitions.get(key)
                if previous is not None and previous != value.scale:
                    raise ContractError("scale_conflict", "One scale ID/version has conflicting definitions")
                definitions[key] = value.scale
            # Bound materialisation before assembling the entire document. The
            # sum omits wrappers, so it is only a conservative early rejection;
            # the full codec check below remains authoritative for admission.
            wire = link.to_wire()
            wire_bytes += len(codec.dumps(wire).encode("utf-8"))
            if wire_bytes > codec.MAX_BYTES:
                raise ContractError("json_size", f"Relation links exceed {codec.MAX_BYTES} encoded bytes")
            wire_links.append((link.id, wire))
        ordered = tuple(sorted(supplied, key=lambda link: _id_order(link.id)))
        snapshot = {"schema": "noyau.relation_index", "version": WIRE_VERSION,
                    "id": id.to_wire(), "max_links": str(max_links),
                    "links": [wire for _, wire in sorted(wire_links, key=lambda item: _id_order(item[0]))]}
        codec.dumps(snapshot)
        filters = {name: {} for name in ("source", "target", "kind", "context")}
        for link in ordered:
            for name, values in filters.items():
                values.setdefault(getattr(link, name), []).append(link)
        frozen_filters = MappingProxyType({name: MappingProxyType({key: tuple(value) for key, value in values.items()})
                                          for name, values in filters.items()})
        for name, value in (("id", id), ("links", ordered), ("max_links", max_links),
                            ("_by_id", MappingProxyType(by_id)), ("_filters", frozen_filters)):
            object.__setattr__(self, name, value)

    def get(self, link_id: StableId) -> RelationLink | None:
        checked_id(link_id, "link_id")
        return self._by_id.get(link_id)

    def query(self, *, source: StableId | None = None, target: StableId | None = None,
              kind: StableId | None = None, context: StableId | None = None) -> tuple[RelationLink, ...]:
        """Return existing matching links in stable ID order, without effects.

        None omits a filter; it is not an implicit participant, type or context.
        The smallest supplied filter bucket bounds the scan. Empty filters
        return the already immutable tuple of all present links.
        """
        filters = {name: value for name, value in (("source", source), ("target", target),
                   ("kind", kind), ("context", context)) if value is not None}
        for name, value in filters.items():
            checked_id(value, "query." + name)
        if not filters:
            return self.links
        candidates = min((self._filters[name].get(value, ()) for name, value in filters.items()), key=len)
        return tuple(link for link in candidates if all(getattr(link, name) == value for name, value in filters.items()))

    def read_dimension(self, link_id: StableId, dimension_id: StableId) -> DimensionReading:
        checked_id(link_id, "link_id")
        checked_id(dimension_id, "dimension_id")
        link = self._by_id.get(link_id)
        if link is None:
            return DimensionReading("missing_link")
        value = link.dimension(dimension_id)
        if value is None:
            return DimensionReading("undeclared")
        return DimensionReading("unknown" if value.value is None else "known", value.scale, value.value)

    def to_wire(self) -> dict:
        if type(self) is not RelationIndex:
            raise ContractError("invalid_relations", "Expected an exact RelationIndex")
        return {"schema": "noyau.relation_index", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "max_links": str(self.max_links),
                "links": [link.to_wire() for link in self.links]}

    @classmethod
    def from_wire(cls, value: object) -> RelationIndex:
        row = _record(value, "noyau.relation_index", {"id", "max_links", "links"})
        maximum = parse_integer(row["max_links"], "max_links", 1, MAX_LINKS)
        if type(row["links"]) is not list:
            raise ContractError("invalid_collection", "Wire links require a plain list")
        links = _sequence(row["links"], maximum, "links")
        return cls(StableId.from_wire(row["id"]), tuple(RelationLink.from_wire(link) for link in links), max_links=maximum)
