"""One bounded command stream with explicit processing and acknowledgement.

The composition owns private copies of a queue and a command owner. A processed
outcome may be checkpointed before its queue acknowledgement; that intermediate
phase is always visible in query_state. This is neither a transaction across
arbitrary owners nor durable storage. Host callbacks must remain pure and calls
must be serialized, as in the underlying components.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Mapping

from . import codec
from .commands import AcceptedReceipt, Command, CommandOwner, OwnerModel, Reject
from .contracts import (ContractError, INT64_MAX, StableId, checked_int,
                        parse_integer, require_fields, checked_id as _identity)
from .temporal import Clock, EventQueue, Instant, ScheduledItem, ScheduledRecord
from ._wire import Node, array_node, freeze, limits, object_node


COMMAND_KIND = StableId("noyau", "scheduled-command-v1")


@dataclass(frozen=True, slots=True)
class DeliveryOutcome:
    """Immutable view; accepted results refer to the owner's retained receipt."""

    command_id: StableId
    at: Instant
    result: AcceptedReceipt | Reject
    owner_revision: int
    acknowledged: bool

    def __post_init__(self) -> None:
        _identity(self.command_id, "command_id")
        if type(self.at) is not Instant:
            raise ContractError("invalid_time", "A delivery outcome requires its scheduled instant")
        if type(self.result) not in (AcceptedReceipt, Reject):
            raise ContractError("invalid_outcome", "Expected an accepted receipt or explicit refusal")
        checked_int(self.owner_revision, "owner_revision", 0)
        if type(self.acknowledged) is not bool:
            raise ContractError("invalid_outcome", "Acknowledgement must be a boolean")
        if type(self.result) is AcceptedReceipt and (
            self.result.command.id != self.command_id
            or self.result.after_revision != self.owner_revision
        ):
            raise ContractError("invalid_outcome", "The accepted receipt belongs to a different outcome")


@dataclass(frozen=True, slots=True)
class _Refusal:
    command_id: StableId
    owner_revision: int
    result: Reject

    def to_wire(self) -> dict:
        return {"command_id": self.command_id.to_wire(),
                "owner_revision": str(self.owner_revision), "result": self.result.to_wire()}


@dataclass(frozen=True, slots=True)
class _Committed:
    queue: EventQueue
    owner: CommandOwner
    refusals: tuple[_Refusal, ...]
    pending_command_id: StableId | None
    commands: Mapping[StableId, Command]
    refusal_index: Mapping[StableId, _Refusal]
    refusal_wire: Node
    refusal_wires: tuple[Node, ...]
    codec_limits: tuple[int, ...]


class ScheduledCommands:
    """Optional composition of one fresh queue and one fresh command owner.

    Only private copies of the supplied components are retained. The immutable
    internal bundle is replaced after validation of the whole candidate and,
    when an outcome awaits acknowledgement, of its exact post-acknowledgement
    state. No live mutable component is exposed by this API.

    Refusals are final outcomes of this scheduled delivery, unlike standalone
    CommandOwner refusals which are not retained. A new attempt after a refused
    delivery requires a new scheduled command ID. Errors remain blocking and
    do not create an outcome. No command revision is rewritten by the adapter.
    """

    SCHEMA = "noyau.scheduled_commands"
    VERSION = 1
    __slots__ = ("_id", "_model", "_committed", "_mutating", "_wire_header")

    def __init__(self, id: StableId, queue: EventQueue, owner: CommandOwner):
        self._id = _identity(id, "composition.id")
        if type(queue) is not EventQueue or type(owner) is not CommandOwner:
            raise ContractError("invalid_components", "Expected an EventQueue and CommandOwner")
        queue_state = queue.export_state()
        if queue.revision != 0 or queue.now.ticks != 0 or queue_state["records"] or owner.revision != 0:
            raise ContractError("nonempty_components", "New composition requires fresh components")
        self._model, self._mutating = owner.model, False
        self._wire_header = tuple((key, freeze(value)) for key, value in (
            ("schema", self.SCHEMA), ("version", self.VERSION), ("id", self._id.to_wire()),
        ))
        candidate = _Committed(EventQueue.from_state(queue_state),
                               CommandOwner.from_state(owner.export_state(), self._model), (), None,
                               MappingProxyType({}), MappingProxyType({}), array_node(()), (), limits())
        self._check_candidate(candidate, exhaustive=True)
        self._committed = candidate

    @property
    def id(self) -> StableId:
        return self._id

    @property
    def clock(self) -> Clock:
        return self._committed.queue.clock

    @contextmanager
    def _mutation(self):
        if self._mutating:
            raise ContractError("reentrant_write", "A composition cannot be mutated reentrantly")
        self._mutating = True
        try:
            yield
        finally:
            self._mutating = False

    @staticmethod
    def _records(queue: EventQueue) -> list[ScheduledRecord]:
        return [ScheduledRecord(ScheduledItem.from_wire(row["item"]),
                                parse_integer(row["rank"], "rank", 0), row["status"])
                for row in queue.export_state()["records"]]

    @staticmethod
    def _idle(state: _Committed) -> None:
        if state.pending_command_id is not None:
            raise ContractError("pending_acknowledgement", "A processed delivery must be acknowledged first")

    @staticmethod
    def _target(state: _Committed, target: Instant) -> None:
        if type(target) is not Instant:
            raise ContractError("invalid_time", "Target requires an instant")
        if target.clock_id != state.queue.clock.id:
            raise ContractError("clock_mismatch", "Target belongs to another clock")
        if target.ticks < state.queue.now.ticks:
            raise ContractError("past_target", "Cannot target the acknowledged past")

    def _snapshot(self, state: _Committed) -> dict:
        return {"schema": self.SCHEMA, "version": self.VERSION, "id": self._id.to_wire(),
                "queue": state.queue.export_state(), "owner": state.owner.export_state(),
                "refusals": [row.to_wire() for row in state.refusals],
                "pending_command_id": (None if state.pending_command_id is None
                                       else state.pending_command_id.to_wire())}

    def _wire_snapshot(self, state: _Committed, *, bound: bool = False) -> Node:
        """Compose already validated fragments; no historical JSON conversion."""
        return object_node((*self._wire_header,
            ("queue", state.queue._wire_snapshot(bound)),
            ("owner", state.owner._wire_snapshot()),
            ("refusals", state.refusal_wire),
            ("pending_command_id", freeze(None if state.pending_command_id is None
                                         else state.pending_command_id.to_wire())),
        ))

    @staticmethod
    def _outcome(state: _Committed, command_id: StableId) -> DeliveryOutcome | None:
        entry = state.queue.query(command_id)
        if entry is None:
            return None
        receipt = state.owner.receipt(command_id)
        if receipt is not None:
            result, revision = receipt, receipt.after_revision
        else:
            refusal = state.refusal_index.get(command_id)
            if refusal is None:
                return None
            result, revision = refusal.result, refusal.owner_revision
        return DeliveryOutcome(command_id, entry.item.at, result, revision, entry.status == "delivered")

    def query_delivery(self, command_id: StableId) -> DeliveryOutcome | None:
        return self._outcome(self._committed, _identity(command_id, "command_id"))

    def pending_outcome(self) -> DeliveryOutcome | None:
        state = self._committed
        return None if state.pending_command_id is None else self._outcome(state, state.pending_command_id)

    def query_state(self) -> dict:
        """Read view, not a wire schema; its boundary does not date all state.

        owner_revision counts acceptances; acknowledged_until is the queue's
        frontier. pending_outcome explicitly exposes an effect/refusal whose
        scheduled instant has not yet been acknowledged by the queue.
        """
        state = self._committed
        return {"state": state.owner.query(), "owner_revision": state.owner.revision,
                "acknowledged_until": state.queue.now,
                "pending_outcome": (None if state.pending_command_id is None
                                    else self._outcome(state, state.pending_command_id))}

    def query_progress(self, target: Instant | None = None) -> dict:
        """Inspect the next delivery and known protocol blockers, without effects.

        This is a local read view, not a wire schema or a promise of domain
        acceptance. It scans retained queue entries once and reads a cached
        immutable command. It never exports history, copies domain state or
        executes a transition. ``ready`` only means that the checks described
        here found no blocker; domain callbacks and candidate-size validation
        can still refuse or fail when processing is attempted.

        Precedence: target validation raises; an in-flight result then requires
        acknowledgement (or lies after target); otherwise no entry, an entry
        after target, the current tick quota, command revision, receipt quota
        and queue-revision exhaustion are checked in that order. No status
        closes a phase or guarantees that a producer will not subsequently
        schedule more work.
        """
        state = self._committed
        if target is not None:
            self._target(state, target)
        entry = state.queue.next_record()
        next_entry = None if entry is None else {
            "command_id": entry.item.id, "at": entry.item.at,
            "phase": entry.item.phase, "rank": entry.rank,
        }
        status, blocker = "empty", None
        if state.pending_command_id is not None:
            status, blocker = "awaiting_acknowledgement", "pending_acknowledgement"
            if target is not None and entry.item.at.ticks > target.ticks:
                status, blocker = "blocked", "pending_after_target"
        elif entry is not None:
            if target is not None and entry.item.at.ticks > target.ticks:
                status = "not_due"
            elif (entry.item.at.ticks == state.queue.now.ticks
                  and state.queue.instant_remaining == 0):
                status, blocker = "blocked", "instant_limit"
            else:
                command = (Command.from_wire(entry.item.payload)
                           if state.codec_limits != limits() else state.commands[entry.item.id])
                if command.expected_revision != state.owner.revision:
                    status, blocker = "blocked", "stale_revision"
                elif state.owner.remaining_receipts == 0:
                    status, blocker = "blocked", "capacity_exceeded"
                elif state.queue.revision == INT64_MAX:
                    status, blocker = "blocked", "integer_range"
                else:
                    status = "ready"
        return {"status": status, "blocker": blocker, "next": next_entry,
                "pending_command_id": state.pending_command_id,
                "queue_revision": state.queue.revision,
                "owner_revision": state.owner.revision,
                "acknowledged_until": state.queue.now}

    def _check_links(self, state: _Committed) -> None:
        """Full import verifier; runtime transitions preserve these links locally.

        A changed codec profile deliberately restores the previous conversion
        order, including payload getter checks before the aggregate budgets.
        """
        records = sorted(self._records(state.queue), key=lambda row: row.order)
        # Unlike the standalone queue, this adapter acknowledges one entry at
        # a time. An in-flight result has not contributed an acknowledgement.
        minimum_revision = (len(records)
                            + sum(row.status == "cancelled" for row in records)
                            + sum(row.status == "delivered" for row in records))
        if not minimum_revision <= state.queue.revision <= minimum_revision + state.queue.now.ticks:
            raise ContractError("invalid_state", "Queue revision is incompatible with individual acknowledgements")
        receipt_values = (AcceptedReceipt.from_wire(row)
                          for row in state.owner.export_state()["receipts"])
        receipts = {receipt.command.id: receipt for receipt in receipt_values}
        refusals = {row.command_id: row for row in state.refusals}
        if len(refusals) != len(state.refusals):
            raise ContractError("invalid_state", "A delivery has duplicate refusal records")
        pending = [row for row in records if row.status == "pending"]
        if state.pending_command_id is not None and (
            not pending or pending[0].item.id != state.pending_command_id
        ):
            raise ContractError("invalid_state", "The in-flight outcome must be the first pending delivery")
        revision = 0
        refusal_order: list[StableId] = []
        pending_found = False
        for entry in records:
            item = entry.item
            command = Command.from_wire(item.payload)
            if (item.kind != COMMAND_KIND or item.id != command.id
                    or item.target != state.owner.id or command.target != state.owner.id
                    or item.origin != command.origin):
                raise ContractError("invalid_state", "Scheduled envelope and command disagree")
            self._model.capability(command.capability, command.capability_version)
            receipt = receipts.pop(command.id, None)
            refusal = refusals.pop(command.id, None)
            if receipt is not None and refusal is not None:
                raise ContractError("invalid_state", "A delivery cannot be both accepted and refused")
            has_outcome = receipt is not None or refusal is not None
            if entry.status == "delivered" and not has_outcome:
                raise ContractError("invalid_state", "An acknowledged delivery needs its outcome")
            if entry.status == "cancelled" and has_outcome:
                raise ContractError("invalid_state", "A cancelled delivery cannot have an outcome")
            if entry.status == "pending":
                expected = command.id == state.pending_command_id
                if has_outcome != expected:
                    raise ContractError("invalid_state", "Pending outcome and delivery phase disagree")
                pending_found = pending_found or expected
            if receipt is not None:
                if (receipt.command != command or receipt.before_revision != revision
                        or receipt.after_revision != revision + 1):
                    raise ContractError("invalid_state", "Accepted receipts violate scheduled order")
                revision += 1
            if refusal is not None:
                if refusal.owner_revision != revision or command.expected_revision != revision:
                    raise ContractError("invalid_state", "Refusal revision violates scheduled order")
                refusal_order.append(command.id)
        if receipts or refusals or revision != state.owner.revision:
            raise ContractError("invalid_state", "An outcome is orphaned or the owner history disagrees")
        if (state.pending_command_id is not None) != pending_found:
            raise ContractError("invalid_state", "The in-flight delivery has no outcome")
        if refusal_order != [row.command_id for row in state.refusals]:
            raise ContractError("invalid_state", "Refusals must be in canonical scheduled order")

    def _after_acknowledgement(self, state: _Committed) -> _Committed:
        command_id = state.pending_command_id
        if command_id is None:
            raise ContractError("no_pending_outcome", "No delivery awaits acknowledgement")
        entry = state.queue.query(command_id)
        if entry is None:
            raise ContractError("invalid_state", "The pending delivery is absent")
        queue = state.queue._fork()
        batch = queue.preview_until(entry.item.at, 1)
        if len(batch.records) != 1 or batch.records[0].item.id != command_id:
            raise ContractError("invalid_state", "The pending delivery cannot be acknowledged")
        queue.commit(batch)
        return replace(state, queue=queue, pending_command_id=None)

    def _check_legacy_candidate(self, state: _Committed) -> None:
        self._check_links(state)
        codec.dumps(self._snapshot(state))
        # A codec budget only, not an importable history. Reserve the queue's
        # future control growth inside the complete composition, including its
        # unchanged owner and refusals. Otherwise admission could fill the
        # document and prevent even cancellation (pending -> cancelled).
        bound = self._snapshot(state)
        queue_bound = bound["queue"]
        for field in ("revision", "next_rank", "phase", "cursor_rank", "delivered_at_tick"):
            queue_bound[field] = str(INT64_MAX)
        queue_bound["now"]["ticks"] = str(INT64_MAX)
        for row in queue_bound["records"]:
            row["status"] = "cancelled"  # Nine bytes, also the length of delivered.
        codec.dumps(bound)
        if state.pending_command_id is not None:
            after = self._after_acknowledgement(state)
            self._check_links(after)
            codec.dumps(self._snapshot(after))

    def _check_candidate(self, state: _Committed, *, exhaustive: bool = False) -> None:
        if exhaustive or state.codec_limits != limits():
            self._check_legacy_candidate(state)
            return
        self._wire_snapshot(state).check()
        self._wire_snapshot(state, bound=True).check()
        if state.pending_command_id is not None:
            # Keep the original guarantee: before publishing an effect, its
            # exact acknowledgement must fit and satisfy the queue protocol.
            after = self._after_acknowledgement(state)
            self._wire_snapshot(after).check()

    def _publish(self, state: _Committed) -> None:
        self._check_candidate(state)
        self._committed = replace(state, codec_limits=limits())

    def schedule(self, command: Command, at: Instant, phase: int = 0) -> int:
        with self._mutation():
            current = self._committed
            self._idle(current)
            if type(command) is not Command:
                raise ContractError("invalid_command", "Expected a frozen command envelope")
            if command.target != current.owner.id:
                raise ContractError("wrong_target", "The command targets another owner")
            self._model.capability(command.capability, command.capability_version)
            item = ScheduledItem(command.id, at, phase, command.target, COMMAND_KIND,
                                 command.to_wire(), command.origin)
            queue = current.queue._fork()
            rank = queue.schedule(item)
            commands = current.commands
            if command.id not in commands:
                # Canonicalise the new envelope once; processing never has to
                # decode this or earlier commands again under a stable profile.
                cached = Command.from_wire(item.payload)
                commands = MappingProxyType({**commands, command.id: cached})
            self._publish(replace(current, queue=queue, commands=commands))
            return rank

    def process_next(self, target: Instant) -> DeliveryOutcome | None:
        """Process at most one due command, without advancing queue time.

        None means no delivery is due by target. Instant exhaustion is the
        distinct ContractError('instant_limit'), never permission to skip time.
        A repeated processing request returns the current outcome unchanged.
        """
        with self._mutation():
            current = self._committed
            self._target(current, target)
            if current.pending_command_id is not None:
                outcome = self._outcome(current, current.pending_command_id)
                if target.ticks < outcome.at.ticks:
                    raise ContractError("pending_after_target", "The in-flight delivery is after this target")
                return outcome
            batch = current.queue.preview_until(target, 1)
            if not batch.records:
                if batch.reason == "instant_limit":
                    raise ContractError("instant_limit", "The logical instant delivery budget is exhausted")
                return None
            entry = batch.records[0]
            command = (Command.from_wire(entry.item.payload)
                       if current.codec_limits != limits() else current.commands[entry.item.id])
            owner = current.owner._fork()
            decision = owner.apply(command)
            refusals = current.refusals
            refusal_index = current.refusal_index
            refusal_wire = current.refusal_wire
            refusal_wires = current.refusal_wires
            if type(decision) is Reject:
                refusal = _Refusal(command.id, owner.revision, decision)
                refusals += (refusal,)
                refusal_index = MappingProxyType({**refusal_index, command.id: refusal})
                # Only the new refusal is converted. Old fragments remain
                # immutable; the array wrapper accounts for each occurrence.
                refusal_wires += (freeze(refusal.to_wire()),)
                refusal_wire = array_node(refusal_wires)
            candidate = replace(current, owner=owner, refusals=refusals,
                                pending_command_id=command.id, refusal_index=refusal_index,
                                refusal_wire=refusal_wire, refusal_wires=refusal_wires)
            self._publish(candidate)
            return self._outcome(candidate, command.id)

    def acknowledge(self, command_id: StableId) -> DeliveryOutcome:
        with self._mutation():
            _identity(command_id, "command_id")
            current = self._committed
            entry = current.queue.query(command_id)
            if entry is not None and entry.status == "delivered":
                return self._outcome(current, command_id)
            if current.pending_command_id != command_id:
                raise ContractError("no_pending_outcome", "This delivery has no pending outcome to acknowledge")
            candidate = self._after_acknowledgement(current)
            self._publish(candidate)
            return self._outcome(candidate, command_id)

    def cancel(self, command_id: StableId) -> str:
        with self._mutation():
            _identity(command_id, "command_id")
            current = self._committed
            self._idle(current)
            queue = current.queue._fork()
            result = queue.cancel(command_id)
            self._publish(replace(current, queue=queue))
            return result

    def advance_to(self, target: Instant) -> Instant:
        """Advance across an interval containing no pending delivery."""
        with self._mutation():
            current = self._committed
            self._idle(current)
            self._target(current, target)
            boundary = current.queue.next_boundary()
            if boundary is not None and boundary.ticks <= target.ticks:
                raise ContractError("pending_delivery", "A due delivery prevents advancing the frontier")
            queue = current.queue._fork()
            queue.commit(queue.preview_until(target, 1))
            self._publish(replace(current, queue=queue))
            return queue.now

    def export_state(self) -> dict:
        return self._snapshot(self._committed)

    @classmethod
    def from_state(cls, value: object, model: OwnerModel) -> ScheduledCommands:
        """Restore a coherent protocol checkpoint without executing transitions.

        Validators still check current domain state. The structure of history
        is checked, not the truth of past callbacks or external effects.
        """
        codec.dumps(value)
        row = require_fields(value, {"schema", "version", "id", "queue", "owner",
                                     "refusals", "pending_command_id"}, "scheduled commands")
        if (type(row["schema"]) is not str or row["schema"] != cls.SCHEMA
                or type(row["version"]) is not int or row["version"] != cls.VERSION):
            raise ContractError("unsupported_schema", "Unsupported scheduled command schema or version")
        if type(row["refusals"]) is not list:
            raise ContractError("invalid_state", "Refusals require a bounded JSON list")
        composition = cls.__new__(cls)
        composition._id = StableId.from_wire(row["id"])
        composition._model, composition._mutating = model, False
        composition._wire_header = tuple((key, freeze(value)) for key, value in (
            ("schema", cls.SCHEMA), ("version", cls.VERSION), ("id", composition._id.to_wire()),
        ))
        queue = EventQueue.from_state(row["queue"])
        owner = CommandOwner.from_state(row["owner"], model)
        refusals = []
        for value in row["refusals"]:
            data = require_fields(value, {"command_id", "owner_revision", "result"}, "retained refusal")
            refusals.append(_Refusal(StableId.from_wire(data["command_id"]),
                                    parse_integer(data["owner_revision"], "owner_revision", 0),
                                    Reject.from_wire(data["result"])))
        pending = None if row["pending_command_id"] is None else StableId.from_wire(row["pending_command_id"])
        refusal_wires = tuple(freeze(refusal.to_wire()) for refusal in refusals)
        candidate = _Committed(queue, owner, tuple(refusals), pending, MappingProxyType({}),
                               MappingProxyType({refusal.command_id: refusal for refusal in refusals}),
                               array_node(refusal_wires), refusal_wires, limits())
        composition._check_candidate(candidate, exhaustive=True)
        # Rebuild private indexes only after the exhaustive historical
        # admission order has accepted the checkpoint and all cross-links.
        commands = MappingProxyType({entry.item.id: Command.from_wire(entry.item.payload)
                                     for entry in queue._iter_records()})
        composition._committed = replace(candidate, commands=commands)
        return composition
