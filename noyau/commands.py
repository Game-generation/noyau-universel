"""Exact commands and accepted receipts for one optional state owner.

Transitions receive a working copy and return Accept or Reject. State,
revision and receipt are published together, by replacing one committed value.
No field-patch language, scheduler, external effect or storage transaction is
provided. The host serializes calls and supplies pure, versioned definitions.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from types import MappingProxyType
from typing import Callable, Iterator, Mapping

from . import codec
from ._wire import Node, array_node, freeze, limits as _codec_limits, object_node
from .contracts import (
    ContractError, Origin, StableId, checked_id, checked_int, parse_integer, require_fields,
)


WIRE_VERSION = 1
MAX_CAPABILITIES = 1024
MAX_RECEIPTS = 1_000_000


class TransitionError(RuntimeError):
    """An unexpected transition or validator failure, with its original cause."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _record(value: object, schema: str, fields: set[str]) -> dict:
    data = require_fields(value, fields | {"schema", "version"}, schema)
    if type(data["schema"]) is not str or data["schema"] != schema:
        raise ContractError("unsupported_schema", f"Expected schema {schema}")
    if type(data["version"]) is not int or data["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", f"Unsupported version of {schema}")
    return data


@dataclass(frozen=True, slots=True, init=False)
class Command:
    id: StableId
    target: StableId
    capability: StableId
    capability_version: int
    expected_revision: int
    origin: Origin
    _payload_json: str

    def __init__(self, id: StableId, target: StableId, capability: StableId,
                 capability_version: int, expected_revision: int,
                 payload: object, origin: Origin):
        checked_id(id, "command.id")
        checked_id(target, "command.target")
        checked_id(capability, "command.capability")
        checked_int(capability_version, "capability_version", 1)
        checked_int(expected_revision, "expected_revision", 0)
        if type(origin) is not Origin:
            raise ContractError("invalid_origin", "A command requires its declared origin")
        payload_json = codec.dumps(payload)
        for field, value in (("id", id), ("target", target), ("capability", capability),
                             ("capability_version", capability_version),
                             ("expected_revision", expected_revision), ("origin", origin),
                             ("_payload_json", payload_json)):
            object.__setattr__(self, field, value)

    @property
    def payload(self) -> object:
        return codec.loads(self._payload_json)

    def to_wire(self) -> dict:
        return {"schema": "noyau.command", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "target": self.target.to_wire(),
                "capability": self.capability.to_wire(),
                "capability_version": str(self.capability_version),
                "expected_revision": str(self.expected_revision),
                "payload": self.payload, "origin": self.origin.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> Command:
        row = _record(value, "noyau.command", {
            "id", "target", "capability", "capability_version", "expected_revision", "payload", "origin",
        })
        return cls(StableId.from_wire(row["id"]), StableId.from_wire(row["target"]),
                   StableId.from_wire(row["capability"]),
                   parse_integer(row["capability_version"], "capability_version", 1),
                   parse_integer(row["expected_revision"], "expected_revision", 0),
                   row["payload"], Origin.from_wire(row["origin"]))


@dataclass(frozen=True, slots=True, init=False)
class Accept:
    """An immutable candidate; constructing it does not commit any state."""

    _state_json: str
    _result_json: str

    def __init__(self, state: object, result: object):
        object.__setattr__(self, "_state_json", codec.dumps(state))
        object.__setattr__(self, "_result_json", codec.dumps(result))

    @property
    def state(self) -> object:
        return codec.loads(self._state_json)

    @property
    def result(self) -> object:
        return codec.loads(self._result_json)


@dataclass(frozen=True, slots=True, init=False)
class Reject:
    """An explicit domain refusal; it is not retained by CommandOwner."""

    code: str
    _details_json: str

    def __init__(self, code: str, details: object = None):
        if type(code) is not str or re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", code) is None:
            raise ContractError("invalid_rejection", "A rejection requires a bounded diagnostic code")
        object.__setattr__(self, "code", code)
        object.__setattr__(self, "_details_json", codec.dumps(details))

    @property
    def details(self) -> object:
        return codec.loads(self._details_json)

    def to_wire(self) -> dict:
        return {"schema": "noyau.rejection", "version": WIRE_VERSION,
                "code": self.code, "details": self.details}

    @classmethod
    def from_wire(cls, value: object) -> Reject:
        row = _record(value, "noyau.rejection", {"code", "details"})
        return cls(row["code"], row["details"])


@dataclass(frozen=True, slots=True, init=False)
class AcceptedReceipt:
    command: Command
    before_revision: int
    after_revision: int
    _result_json: str

    def __init__(self, command: Command, before_revision: int,
                 after_revision: int, result: object):
        if type(command) is not Command:
            raise ContractError("invalid_command", "A receipt requires a Command")
        checked_int(before_revision, "before_revision", 0)
        checked_int(after_revision, "after_revision", 1)
        if (after_revision != before_revision + 1
                or command.expected_revision != before_revision):
            raise ContractError("invalid_receipt", "Receipt revisions do not describe one accepted command")
        object.__setattr__(self, "command", command)
        object.__setattr__(self, "before_revision", before_revision)
        object.__setattr__(self, "after_revision", after_revision)
        object.__setattr__(self, "_result_json", codec.dumps(result))

    @property
    def result(self) -> object:
        return codec.loads(self._result_json)

    def to_wire(self) -> dict:
        return {"schema": "noyau.accepted_receipt", "version": WIRE_VERSION,
                "command": self.command.to_wire(),
                "before_revision": str(self.before_revision),
                "after_revision": str(self.after_revision), "result": self.result}

    @classmethod
    def from_wire(cls, value: object) -> AcceptedReceipt:
        row = _record(value, "noyau.accepted_receipt", {
            "command", "before_revision", "after_revision", "result",
        })
        return cls(Command.from_wire(row["command"]),
                   parse_integer(row["before_revision"], "before_revision", 0),
                   parse_integer(row["after_revision"], "after_revision", 1), row["result"])


@dataclass(frozen=True, slots=True)
class Capability:
    id: StableId
    version: int
    transition: Callable[[object, Command], Accept | Reject]

    def __post_init__(self) -> None:
        checked_id(self.id, "capability.id")
        checked_int(self.version, "capability.version", 1)
        if not callable(self.transition):
            raise ContractError("invalid_transition", "A capability requires a callable transition")

    def manifest(self) -> dict:
        return {"id": self.id.to_wire(), "version": str(self.version)}


@dataclass(frozen=True, slots=True)
class OwnerModel:
    id: StableId
    version: int
    capabilities: tuple[Capability, ...]
    validate_state: Callable[[object], None]

    def __post_init__(self) -> None:
        checked_id(self.id, "model.id")
        checked_int(self.version, "model.version", 1)
        if type(self.capabilities) not in (tuple, list) or len(self.capabilities) > MAX_CAPABILITIES:
            raise ContractError("invalid_capabilities", "Capabilities require a bounded list or tuple")
        if not callable(self.validate_state):
            raise ContractError("invalid_validator", "A model requires a state validator")
        identities: set[tuple[StableId, int]] = set()
        for capability in self.capabilities:
            if type(capability) is not Capability:
                raise ContractError("invalid_capability", "Expected a Capability definition")
            key = capability.id, capability.version
            if key in identities:
                raise ContractError("duplicate_capability", "A capability/version is declared more than once")
            identities.add(key)
        object.__setattr__(self, "capabilities", tuple(sorted(
            self.capabilities, key=lambda cap: (cap.id.namespace, cap.id.value, cap.version),
        )))

    def manifest(self) -> dict:
        return {"id": self.id.to_wire(), "version": str(self.version),
                "capabilities": [capability.manifest() for capability in self.capabilities]}

    def capability(self, id: StableId, version: int) -> Capability:
        checked_id(id, "capability.id")
        checked_int(version, "capability.version", 1)
        candidates = [cap for cap in self.capabilities if cap.id == id]
        if not candidates:
            raise ContractError("unknown_capability", "The model does not provide this capability")
        for candidate in candidates:
            if candidate.version == version:
                return candidate
        raise ContractError("unsupported_capability_version", "The requested capability version is unavailable")


def _validate_state(model: OwnerModel, data_json: str) -> None:
    """Validate a fresh view and reject validator mutation or bad protocol."""
    view = codec.loads(data_json)
    error: Exception | None = None
    returned = None
    try:
        returned = model.validate_state(view)
    except Exception as exc:
        error = exc
    try:
        after = codec.dumps(view)
    except ContractError as exc:
        cause = error if error is not None else exc
        raise ContractError("validator_mutated_state", "The validator made its state view invalid") from cause
    if after != data_json:
        raise ContractError("validator_mutated_state", "A state validator must not modify its input") from error
    if error is not None:
        if isinstance(error, ContractError):
            raise error
        raise TransitionError("validator_failed", "The state validator failed unexpectedly") from error
    if returned is not None:
        raise ContractError("invalid_validator_result", "A successful state validator must return None")


@dataclass(frozen=True, slots=True)
class _Committed:
    data_json: str
    revision: int
    receipts: tuple[AcceptedReceipt, ...]
    receipt_index: Mapping[StableId, AcceptedReceipt]
    state_wire: Node
    receipt_wires: tuple[Node, ...]
    snapshot_wire: Node
    codec_limits: tuple[int, ...]


class CommandOwner:
    """Optional, bounded reference owner for exact JSON-domain states.

    The host owns the meaning of its state and its model definitions. Functions
    must depend only on state, command and immutable versioned definitions.
    Mutable influential configuration belongs in state or input. This class
    neither proves callable purity nor authenticates a model implementation.

    Rejected commands are not retained and consume no identity. Every accepted
    command advances revision once, even if its domain state remains equal.
    Receipts are never silently evicted. Calls must be serialized by the host;
    this object is not a transaction manager for other objects, I/O or threads.
    """

    SCHEMA = "noyau.command_owner"
    VERSION = WIRE_VERSION
    __slots__ = ("_id", "_model", "_initial_origin", "_max_receipts", "_committed",
                 "_applying", "_wire_header")

    def __init__(self, id: StableId, model: OwnerModel, initial_state: object,
                 initial_origin: Origin, *, max_receipts: int = 1024):
        checked_id(id, "owner.id")
        if type(model) is not OwnerModel:
            raise ContractError("invalid_model", "An owner requires an OwnerModel")
        if type(initial_origin) is not Origin:
            raise ContractError("invalid_origin", "An initial state requires its declared origin")
        checked_int(max_receipts, "max_receipts", 1, MAX_RECEIPTS)
        data_json = codec.dumps(initial_state)
        _validate_state(model, data_json)
        self._id, self._model = id, model
        self._initial_origin, self._max_receipts = initial_origin, max_receipts
        self._wire_header = tuple((key, freeze(value)) for key, value in (
            ("schema", self.SCHEMA), ("version", self.VERSION),
            ("id", self._id.to_wire()), ("model", self._model.manifest()),
            ("initial_origin", self._initial_origin.to_wire()),
            ("max_receipts", str(self._max_receipts)),
        ))
        self._committed = self._make_committed(data_json, 0, (), MappingProxyType({}), ())
        self._applying = False
        self._committed.snapshot_wire.check()

    @property
    def id(self) -> StableId:
        return self._id

    @property
    def model(self) -> OwnerModel:
        return self._model

    @property
    def revision(self) -> int:
        return self._committed.revision

    @property
    def remaining_receipts(self) -> int:
        """Unused retained-receipt slots; other admission limits still apply."""
        return self._max_receipts - len(self._committed.receipts)

    def query(self) -> object:
        return codec.loads(self._committed.data_json)

    def receipt(self, command_id: StableId) -> AcceptedReceipt | None:
        checked_id(command_id, "command_id")
        return self._committed.receipt_index.get(command_id)

    def _snapshot_parts(self, data_json: str, revision: int,
                        receipts: tuple[AcceptedReceipt, ...]) -> dict:
        """Complete reference export, including public payload validations."""
        return {"schema": self.SCHEMA, "version": self.VERSION,
                "id": self._id.to_wire(), "model": self._model.manifest(),
                "initial_origin": self._initial_origin.to_wire(),
                "max_receipts": str(self._max_receipts), "revision": str(revision),
                "state": codec.loads(data_json),
                "receipts": [receipt.to_wire() for receipt in receipts]}

    def _snapshot(self, state: _Committed) -> dict:
        return self._snapshot_parts(state.data_json, state.revision, state.receipts)

    def _make_committed(self, data_json: str, revision: int,
                        receipts: tuple[AcceptedReceipt, ...],
                        receipt_index: Mapping[StableId, AcceptedReceipt],
                        receipt_wires: tuple[Node, ...], *, state_wire: Node | None = None) -> _Committed:
        if state_wire is None:
            state_wire = freeze(codec.loads(data_json))
        snapshot_wire = object_node((*self._wire_header,
                                     ("revision", freeze(str(revision))),
                                     ("state", state_wire),
                                     ("receipts", array_node(receipt_wires))))
        return _Committed(data_json, revision, receipts, receipt_index, state_wire,
                          receipt_wires, snapshot_wire, _codec_limits())

    def _wire_snapshot(self, state: _Committed | None = None) -> Node:
        """Internal immutable snapshot; explicit public exports remain fresh."""
        return (self._committed if state is None else state).snapshot_wire

    def _iter_receipts(self) -> Iterator[AcceptedReceipt]:
        """Read the immutable published sequence without reconstructing records."""
        return iter(self._committed.receipts)

    def _fork(self) -> CommandOwner:
        """Private copy-on-write branch, with no transition or historical export.

        Fragments and accepted values are immutable; the receipt index is a
        read-only mapping whose underlying dictionary is never modified. The
        next successful write replaces the entire committed value. A changed
        codec profile retains the original export/import validation path.
        """
        if _codec_limits() != self._committed.codec_limits:
            return CommandOwner.from_state(self.export_state(), self._model)
        fork = CommandOwner.__new__(CommandOwner)
        for field in ("_id", "_model", "_initial_origin", "_max_receipts",
                      "_committed", "_wire_header"):
            setattr(fork, field, getattr(self, field))
        fork._applying = False
        return fork

    def apply(self, command: Command) -> AcceptedReceipt | Reject:
        if self._applying:
            raise ContractError("reentrant_write", "A command cannot write reentrantly to this owner")
        if type(command) is not Command:
            raise ContractError("invalid_command", "Expected a Command")
        self._applying = True
        try:
            current = self._committed
            previous = self.receipt(command.id)
            if previous is not None:
                if previous.command != command:
                    raise ContractError("id_conflict", "An accepted command ID cannot acquire different contents")
                return previous
            if command.target != self._id:
                raise ContractError("wrong_target", "The command targets another owner")
            capability = self._model.capability(command.capability, command.capability_version)
            if command.expected_revision != current.revision:
                raise ContractError("stale_revision", "The owner revision differs from the command precondition")
            if len(current.receipts) >= self._max_receipts:
                raise ContractError("capacity_exceeded", "The accepted command history is full")
            try:
                decision = capability.transition(codec.loads(current.data_json), command)
            except Exception as exc:
                raise TransitionError("transition_failed", "The transition failed before commitment") from exc
            if type(decision) is Reject:
                return decision
            if type(decision) is not Accept:
                raise ContractError("invalid_transition_result", "A transition must return Accept or Reject")
            _validate_state(self._model, decision._state_json)
            revision = checked_int(current.revision + 1, "revision", 0)
            receipt = AcceptedReceipt(command, current.revision, revision, decision.result)
            receipts = current.receipts + (receipt,)
            # Dynamic profile changes are uncommon but observable in the
            # reference. Preserve getter ordering and complete validation at
            # the original admission point; exact replay remains prioritary.
            if _codec_limits() != current.codec_limits:
                codec.dumps(self._snapshot_parts(decision._state_json, revision, receipts))
            receipt_wire = freeze(receipt.to_wire())
            index = MappingProxyType({**current.receipt_index, command.id: receipt})
            candidate = self._make_committed(
                decision._state_json, revision, receipts, index,
                current.receipt_wires + (receipt_wire,),
            )
            candidate.snapshot_wire.check()
            self._committed = candidate
            return receipt
        finally:
            self._applying = False

    def export_state(self) -> dict:
        return self._snapshot(self._committed)

    @classmethod
    def from_state(cls, value: object, model: OwnerModel) -> CommandOwner:
        """Restore in isolation with an exact model manifest and valid ledger.

        This checks the current state and receipt structure, not the truth of
        absent historical states or the identity of supplied Python functions.
        """
        codec.dumps(value)
        if type(model) is not OwnerModel:
            raise ContractError("invalid_model", "Restoration requires an OwnerModel")
        row = _record(value, cls.SCHEMA, {
            "id", "model", "initial_origin", "max_receipts", "revision", "state", "receipts",
        })
        if row["model"] != model.manifest():
            raise ContractError("model_mismatch", "The supplied model manifest differs from the checkpoint")
        owner_id = StableId.from_wire(row["id"])
        initial_origin = Origin.from_wire(row["initial_origin"])
        maximum = parse_integer(row["max_receipts"], "max_receipts", 1, MAX_RECEIPTS)
        revision = parse_integer(row["revision"], "revision", 0)
        records = row["receipts"]
        if type(records) is not list or len(records) > maximum or revision != len(records):
            raise ContractError("invalid_state", "Revision and retained receipt count must agree")
        receipts: list[AcceptedReceipt] = []
        identities: set[StableId] = set()
        for index, data in enumerate(records):
            receipt = AcceptedReceipt.from_wire(data)
            command = receipt.command
            if (command.target != owner_id or receipt.before_revision != index
                    or receipt.after_revision != index + 1 or command.id in identities):
                raise ContractError("invalid_state", "Receipts have inconsistent targets, identities or revisions")
            model.capability(command.capability, command.capability_version)
            identities.add(command.id)
            receipts.append(receipt)
        owner = cls(owner_id, model, row["state"], initial_origin, max_receipts=maximum)
        frozen_receipts = tuple(receipts)
        snapshot = owner._snapshot_parts(owner._committed.data_json, revision, frozen_receipts)
        codec.dumps(snapshot)
        candidate = owner._make_committed(
            owner._committed.data_json, revision, frozen_receipts,
            MappingProxyType({receipt.command.id: receipt for receipt in receipts}),
            tuple(freeze(data) for data in snapshot["receipts"]),
            state_wire=owner._committed.state_wire,
        )
        owner._committed = candidate
        return owner
