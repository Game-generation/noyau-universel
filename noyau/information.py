"""Attributed assertions and an optional, bounded receiver model.

An assertion is reported information, not an authority over its subject.  An
inbox contains only accepted receptions; an optional rule may update its own
data at that same reception.  This module neither schedules delivery nor reads
wall-clock time.  The host or an explicit temporal adapter decides when the
receive capability may run.  No relation, agent, space or renderer is imported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from . import codec
from .commands import Accept, Capability, Command, OwnerModel, Reject, TransitionError
from .contracts import (
    ContractError, Origin, StableId, checked_id, checked_int, parse_integer,
    require_fields,
)
from .temporal import Instant


WIRE_VERSION = 1
MAX_NOTICES = 16_384
RECEIVE_NOTICE = StableId("noyau", "receive-notice-v1")
INBOX_MODEL = StableId("noyau", "inbox-v1")


def _record(value: object, schema: str, fields: set[str]) -> dict:
    codec.dumps(value)
    row = require_fields(value, fields | {"schema", "version"}, schema)
    if type(row["schema"]) is not str or row["schema"] != schema:
        raise ContractError("unsupported_schema", f"Expected schema {schema}")
    if type(row["version"]) is not int or row["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", f"Unsupported version of {schema}")
    return row


def _instant(value: object, name: str) -> Instant:
    if type(value) is not Instant:
        raise ContractError("invalid_time", f"{name} requires an exact Instant")
    return value


@dataclass(frozen=True, slots=True, init=False)
class Assertion:
    """An identified, attributed statement about a subject and context.

    ``at`` is the reported instant of the fact or observation.  ``origin``
    attributes the assertion; it does not certify its truth or grant access to
    the subject.  Reading ``content`` returns a fresh, plain JSON value.
    """

    id: StableId
    subject: StableId
    kind: StableId
    context: StableId
    at: Instant
    origin: Origin
    _content_json: str = field(repr=False)

    def __init__(self, id: StableId, subject: StableId, kind: StableId,
                 context: StableId, content: object, at: Instant, origin: Origin):
        if type(self) is not Assertion:
            raise ContractError("invalid_assertion", "Expected an exact Assertion")
        for name, value in (("id", id), ("subject", subject), ("kind", kind), ("context", context)):
            checked_id(value, "assertion." + name)
        _instant(at, "assertion.at")
        if type(origin) is not Origin:
            raise ContractError("invalid_origin", "An assertion requires an exact Origin")
        content_json = codec.dumps(content)
        for name, value in (("id", id), ("subject", subject), ("kind", kind),
                            ("context", context), ("at", at), ("origin", origin),
                            ("_content_json", content_json)):
            object.__setattr__(self, name, value)
        codec.dumps(self.to_wire())

    @property
    def content(self) -> object:
        return codec.loads(self._content_json)

    def to_wire(self) -> dict:
        if type(self) is not Assertion:
            raise ContractError("invalid_assertion", "Expected an exact Assertion")
        return {"schema": "noyau.assertion", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "subject": self.subject.to_wire(),
                "kind": self.kind.to_wire(), "context": self.context.to_wire(),
                "content": self.content, "at": self.at.to_wire(),
                "origin": self.origin.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> Assertion:
        row = _record(value, "noyau.assertion", {
            "id", "subject", "kind", "context", "content", "at", "origin",
        })
        return cls(*(StableId.from_wire(row[name]) for name in ("id", "subject", "kind", "context")),
                   row["content"], Instant.from_wire(row["at"]), Origin.from_wire(row["origin"]))


@dataclass(frozen=True, slots=True)
class Notice:
    """One addressed delivery of an assertion, on one declared clock.

    This first profile reports an already occurring fact/observation:
    ``assertion.at <= emitted_at <= receive_at``.  The emitter may relay an
    assertion from another source.  Multiple recipients require distinct
    notice identities; neither broadcasting nor knowledge is inferred.
    """

    id: StableId
    assertion: Assertion
    sender: StableId
    recipient: StableId
    emitted_at: Instant
    receive_at: Instant
    origin: Origin

    def __post_init__(self) -> None:
        if type(self) is not Notice:
            raise ContractError("invalid_notice", "Expected an exact Notice")
        for name in ("id", "sender", "recipient"):
            checked_id(getattr(self, name), "notice." + name)
        if type(self.assertion) is not Assertion:
            raise ContractError("invalid_assertion", "A notice requires an exact Assertion")
        _instant(self.emitted_at, "notice.emitted_at")
        _instant(self.receive_at, "notice.receive_at")
        if type(self.origin) is not Origin:
            raise ContractError("invalid_origin", "A notice requires an exact Origin")
        if (self.assertion.at.clock_id != self.emitted_at.clock_id
                or self.emitted_at.clock_id != self.receive_at.clock_id):
            raise ContractError("clock_mismatch", "An assertion and its notice require one clock")
        if not self.assertion.at.ticks <= self.emitted_at.ticks <= self.receive_at.ticks:
            raise ContractError("invalid_chronology", "Expected fact <= emission <= reception")
        codec.dumps(self.to_wire())

    def to_wire(self) -> dict:
        if type(self) is not Notice:
            raise ContractError("invalid_notice", "Expected an exact Notice")
        return {"schema": "noyau.notice", "version": WIRE_VERSION,
                "id": self.id.to_wire(), "assertion": self.assertion.to_wire(),
                "sender": self.sender.to_wire(), "recipient": self.recipient.to_wire(),
                "emitted_at": self.emitted_at.to_wire(), "receive_at": self.receive_at.to_wire(),
                "origin": self.origin.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> Notice:
        row = _record(value, "noyau.notice", {
            "id", "assertion", "sender", "recipient", "emitted_at", "receive_at", "origin",
        })
        return cls(StableId.from_wire(row["id"]), Assertion.from_wire(row["assertion"]),
                   StableId.from_wire(row["sender"]), StableId.from_wire(row["recipient"]),
                   Instant.from_wire(row["emitted_at"]), Instant.from_wire(row["receive_at"]),
                   Origin.from_wire(row["origin"]))


@dataclass(frozen=True, slots=True, init=False)
class ReceptionRule:
    """Trusted, versioned reception effect over the inbox's optional data.

    ``receive(data, notice)`` returns Accept(new_data, result) or Reject.
    Reject still records reception, while preserving the original data.
    Exceptions do not publish reception or data.  Functions and their captured
    environments are trusted code, not serialised or authenticated by the
    manifest.  Influential parameters must agree with the declared manifest.
    """

    id: StableId
    version: int
    receive: Callable[[object, Notice], Accept | Reject] = field(repr=False, compare=False, hash=False)
    validate_data: Callable[[object], None] = field(repr=False, compare=False, hash=False)
    _parameters_json: str = field(repr=False)

    def __init__(self, id: StableId, version: int,
                 receive: Callable[[object, Notice], Accept | Reject],
                 validate_data: Callable[[object], None], parameters: object = None):
        if type(self) is not ReceptionRule:
            raise ContractError("invalid_reception_rule", "Expected an exact ReceptionRule")
        checked_id(id, "rule.id")
        checked_int(version, "rule.version", 1)
        if not callable(receive) or not callable(validate_data):
            raise ContractError("invalid_reception_rule", "A rule requires reception and validation functions")
        parameters_json = codec.dumps(parameters)
        for name, value in (("id", id), ("version", version), ("receive", receive),
                            ("validate_data", validate_data), ("_parameters_json", parameters_json)):
            object.__setattr__(self, name, value)
        codec.dumps(self.manifest())

    @property
    def parameters(self) -> object:
        return codec.loads(self._parameters_json)

    def manifest(self) -> dict:
        if type(self) is not ReceptionRule:
            raise ContractError("invalid_reception_rule", "Expected an exact ReceptionRule")
        return {"id": self.id.to_wire(), "version": str(self.version), "parameters": self.parameters}


def _rule(value: ReceptionRule | None) -> ReceptionRule | None:
    if value is not None and type(value) is not ReceptionRule:
        raise ContractError("invalid_reception_rule", "Expected an exact ReceptionRule or None")
    return value


def _validate_data(rule: ReceptionRule, data: object) -> None:
    # Validation receives a disposable copy.  Mutating even that copy is a
    # protocol error, matching CommandOwner's state-validation contract.
    before = codec.dumps(data)
    view = codec.loads(before)
    error: Exception | None = None
    returned = None
    try:
        returned = rule.validate_data(view)
    except Exception as exc:
        error = exc
    try:
        after = codec.dumps(view)
    except ContractError as exc:
        raise ContractError("validator_mutated_state", "The data validator made its view invalid") from (error or exc)
    if after != before:
        raise ContractError("validator_mutated_state", "A data validator must not modify its input") from error
    if error is not None:
        if isinstance(error, ContractError):
            raise error
        raise TransitionError("validator_failed", "The reception data validator failed unexpectedly") from error
    if returned is not None:
        raise ContractError("invalid_validator_result", "A successful data validator must return None")


def _validate_inbox(state: object, rule: ReceptionRule | None) -> None:
    row = _record(state, "noyau.inbox", {
        "recipient", "clock_id", "max_notices", "rule", "received", "data",
    })
    recipient = StableId.from_wire(row["recipient"])
    clock_id = StableId.from_wire(row["clock_id"])
    maximum = parse_integer(row["max_notices"], "max_notices", 1, MAX_NOTICES)
    expected_manifest = None if rule is None else rule.manifest()
    if codec.dumps(row["rule"]) != codec.dumps(expected_manifest):
        raise ContractError("reception_rule_mismatch", "Inbox and available reception rule disagree")
    if type(row["received"]) is not list:
        raise ContractError("invalid_collection", "Received notices require a plain JSON list")
    if len(row["received"]) > maximum:
        raise ContractError("capacity_exceeded", "The retained reception history is full")
    identities: set[StableId] = set()
    assertions: dict[StableId, Assertion] = {}
    last_tick = -1
    for wire in row["received"]:
        notice = Notice.from_wire(wire)
        if notice.id in identities:
            raise ContractError("duplicate_notice", "An inbox may contain a notice identity only once")
        identities.add(notice.id)
        previous = assertions.get(notice.assertion.id)
        if previous is not None and previous != notice.assertion:
            raise ContractError("assertion_conflict", "An assertion identity cannot change within an inbox")
        assertions[notice.assertion.id] = notice.assertion
        if notice.recipient != recipient:
            raise ContractError("wrong_recipient", "A received notice belongs to another inbox")
        if notice.receive_at.clock_id != clock_id:
            raise ContractError("clock_mismatch", "A received notice belongs to another clock")
        if notice.receive_at.ticks < last_tick:
            raise ContractError("invalid_chronology", "Received notices must follow nondecreasing reception time")
        last_tick = notice.receive_at.ticks
    if rule is not None:
        _validate_data(rule, row["data"])


def inbox_state(recipient: StableId, clock_id: StableId, *, data: object = None,
                max_notices: int = 128, rule: ReceptionRule | None = None) -> dict:
    """Create a fresh, plain JSON inbox state for the matching owner model.

    ``data`` is copied.  No notices, beliefs or relationships are invented.
    Capacity includes every retained reception; there is no silent eviction.
    An assertion identity keeps one definition across this inbox's retained
    notices. This bounded consistency check is not a global identity registry.
    The aggregate codec budget may be reached before ``max_notices``.
    """
    checked_id(recipient, "inbox.recipient")
    checked_id(clock_id, "inbox.clock_id")
    checked_int(max_notices, "max_notices", 1, MAX_NOTICES)
    rule = _rule(rule)
    state = {"schema": "noyau.inbox", "version": WIRE_VERSION,
             "recipient": recipient.to_wire(), "clock_id": clock_id.to_wire(),
             "max_notices": str(max_notices), "rule": None if rule is None else rule.manifest(),
             "received": [], "data": codec.loads(codec.dumps(data))}
    _validate_inbox(state, rule)
    return state


def make_inbox_model(rule: ReceptionRule | None = None) -> OwnerModel:
    """Return the optional C01 owner model for explicit notice reception.

    The owner retains accepted command receipts and handles exact replay.  Its
    identity may differ from the inbox recipient.  This model does not itself
    enforce a current time: its caller must admit a notice only when due.
    """
    rule = _rule(rule)

    def validate(state: object) -> None:
        _validate_inbox(state, rule)

    def receive(state: object, command: Command) -> Accept | Reject:
        # CommandOwner supplies a validated, private state.  Avoid reparsing
        # the whole history here; its candidate validator checks publication.
        if type(command) is not Command:
            raise ContractError("invalid_command", "Reception requires an exact Command")
        notice = Notice.from_wire(command.payload)
        if command.id != notice.id:
            raise ContractError("notice_identity_mismatch", "Command and notice identities must agree")
        if notice.recipient.to_wire() != state["recipient"]:
            return Reject("wrong_recipient")
        if notice.receive_at.clock_id.to_wire() != state["clock_id"]:
            return Reject("clock_mismatch")
        maximum = parse_integer(state["max_notices"], "max_notices", 1, MAX_NOTICES)
        received = state["received"]
        if any(wire["id"] == notice.id.to_wire() for wire in received):
            return Reject("notice_already_received")
        assertion_wire = notice.assertion.to_wire()
        assertion_json = codec.dumps(assertion_wire)
        for wire in received:
            prior_assertion = wire["assertion"]
            if (prior_assertion["id"] == assertion_wire["id"]
                    and codec.dumps(prior_assertion) != assertion_json):
                return Reject("assertion_conflict")
        if len(received) >= maximum:
            return Reject("capacity_exceeded")
        if received and notice.receive_at.ticks < Instant.from_wire(received[-1]["receive_at"]).ticks:
            return Reject("past_reception")
        data = state["data"]
        effect = {"status": "none", "rule": None, "result": None}
        if rule is not None:
            # A rejecting callback cannot leak edits through its working copy.
            decision = rule.receive(codec.loads(codec.dumps(data)), notice)
            if type(decision) is Accept:
                data = decision.state
                effect = {"status": "accepted", "rule": rule.manifest(), "result": decision.result}
            elif type(decision) is Reject:
                effect = {"status": "refused", "rule": rule.manifest(), "result": decision.to_wire()}
            else:
                raise ContractError("invalid_transition_result", "A reception rule must return Accept or Reject")
        next_state = {**state, "received": [*received, notice.to_wire()], "data": data}
        result = {"notice_id": notice.id.to_wire(), "received_at": notice.receive_at.to_wire(),
                  "effect": effect}
        return Accept(next_state, result)

    return OwnerModel(INBOX_MODEL, WIRE_VERSION,
                      (Capability(RECEIVE_NOTICE, WIRE_VERSION, receive),), validate)
