"""Small value contracts shared by independent components (profile E)."""

from __future__ import annotations

from dataclasses import dataclass
import re


INT64_MIN = -(2**63)
INT64_MAX = 2**63 - 1
JSON_SAFE_INT = 2**53 - 1


class ContractError(ValueError):
    """An invalid boundary value; clients should branch on ``code``."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def checked_int(
    value: object,
    name: str,
    minimum: int = INT64_MIN,
    maximum: int = INT64_MAX,
) -> int:
    """Accept real Python integers, excluding bool, within explicit bounds."""
    if type(value) is not int:
        raise ContractError("invalid_integer", f"{name} must be an integer")
    if not minimum <= value <= maximum:
        raise ContractError("integer_range", f"{name} is outside [{minimum}, {maximum}]")
    return value


def parse_integer(
    value: object,
    name: str,
    minimum: int = INT64_MIN,
    maximum: int = INT64_MAX,
) -> int:
    """Parse a canonical decimal string, without coercion or unbounded input."""
    if (
        type(value) is not str
        or len(value) > 20
        or re.fullmatch(r"(?:0|[1-9][0-9]*|-[1-9][0-9]*)", value) is None
    ):
        raise ContractError("invalid_integer", f"{name} must be a canonical decimal string")
    return checked_int(int(value), name, minimum, maximum)


def require_fields(value: object, fields: set[str], name: str) -> dict:
    """Version 1 records reject missing and unrecognised fields."""
    if type(value) is not dict or set(value) != fields:
        raise ContractError("invalid_record", f"{name} requires exactly {sorted(fields)}")
    return value


@dataclass(frozen=True, slots=True)
class StableId:
    """Opaque identity, independent of names, positions and storage indices.

    Namespace: 1..64 ASCII characters, starts with a lowercase letter.
    Value: 1..128 ASCII characters, starts with a letter or digit.
    The registry or host, not this value type, guarantees non-reassignment.
    Consumers require this exact value type. A Python subclass is not a new
    portable identifier kind: the wire format has no field for its class.
    """

    namespace: str
    value: str

    def __post_init__(self) -> None:
        if (
            type(self.namespace) is not str
            or re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", self.namespace) is None
            or type(self.value) is not str
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", self.value) is None
        ):
            raise ContractError("invalid_id", "Invalid stable identifier")

    def to_wire(self) -> dict:
        return {"namespace": self.namespace, "value": self.value}

    @classmethod
    def from_wire(cls, value: object) -> StableId:
        record = require_fields(value, {"namespace", "value"}, "identifier")
        return cls(record["namespace"], record["value"])


def checked_id(value: object, name: str, *, code: str = "invalid_id") -> StableId:
    """Admit only the canonical ID, without silently erasing a client subtype.

    Dataclass equality includes the Python class; the portable record does
    not. Allowing a subclass into a key therefore changes its identity after
    restoration. The optional code preserves the enclosing value's existing
    diagnostic (for example ``invalid_origin`` for an origin's source).
    """
    if type(value) is not StableId:
        raise ContractError(code, f"{name} requires an exact StableId")
    return value


@dataclass(frozen=True, slots=True)
class Origin:
    """Declared origin of an input; this is not proof of causal validity.

    ``source`` identifies the producer or boundary. ``cause`` identifies its
    input, event or configuration record. No recursive history is embedded.
    """

    kind: str
    source: StableId
    cause: StableId

    def __post_init__(self) -> None:
        if type(self.kind) is not str or self.kind not in {
            "initial", "input", "event", "boundary"
        }:
            raise ContractError("invalid_origin", "Unknown origin kind")
        checked_id(self.source, "origin.source", code="invalid_origin")
        checked_id(self.cause, "origin.cause", code="invalid_origin")

    def to_wire(self) -> dict:
        return {
            "kind": self.kind,
            "source": self.source.to_wire(),
            "cause": self.cause.to_wire(),
        }

    @classmethod
    def from_wire(cls, value: object) -> Origin:
        record = require_fields(value, {"kind", "source", "cause"}, "origin")
        return cls(
            record["kind"],
            StableId.from_wire(record["source"]),
            StableId.from_wire(record["cause"]),
        )
