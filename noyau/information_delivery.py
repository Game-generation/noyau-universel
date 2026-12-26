"""Bounded delivery of notices to one inbox, with a shared commit boundary.

An immutable notice is scheduled, not a command with a predicted revision.
Only at arrival is a receive command formed against the inbox's current
revision. EventQueue and CommandOwner remain responsible for their protocols;
this composition publishes their private candidates together. Reception and
queue acknowledgement are one operation here, unlike ScheduledCommands.

The host serializes calls, supplies trusted pure model callbacks, and persists
the exported bundle if durable storage is needed. This is not a transaction
between arbitrary owners or a security boundary around a Python process.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Mapping

from . import codec
from ._wire import freeze, object_node
from .commands import AcceptedReceipt, Command, CommandOwner, OwnerModel, Reject
from .contracts import (
    ContractError, Origin, StableId, checked_id, parse_integer, require_fields,
)
from .information import INBOX_MODEL, RECEIVE_NOTICE, Notice
from .temporal import Clock, EventQueue, Instant, ScheduledItem


NOTICE_KIND = StableId("noyau", "scheduled-notice-v1")


@dataclass(frozen=True, slots=True)
class _Committed:
    queue: EventQueue
    owner: CommandOwner
    notices: Mapping[StableId, Notice]
    received: tuple[Notice, ...]
    received_by_id: Mapping[StableId, Notice]


class NoticeDelivery:
    """One receiver and one bounded notice stream, without space or graphics.

    ``owner`` must use ``make_inbox_model`` and an empty ``inbox_state``.
    The supplied queue and owner are copied; their later mutation cannot
    affect this composition. Keep the model to restore an exported bundle.

    A new notice is admitted only if its retained identity fits both the
    inbox and receipt capacities. Cancelled identities still occupy this
    bound. A rule's result or the complete checkpoint can nevertheless exceed
    a codec budget at delivery; that failure leaves both components unchanged.
    """

    SCHEMA = "noyau.notice_delivery"
    VERSION = 1
    __slots__ = (
        "_id", "_model", "_committed", "_mutating", "_wire_header",
        "_recipient", "_capacity", "_rule_manifest",
    )

    def __init__(self, id: StableId, queue: EventQueue, owner: CommandOwner):
        if type(self) is not NoticeDelivery:
            raise ContractError("invalid_components", "Expected an exact NoticeDelivery")
        if type(queue) is not EventQueue or type(owner) is not CommandOwner:
            raise ContractError("invalid_components", "Expected an EventQueue and CommandOwner")
        self._initialize(id, owner.model)
        queue_state = queue.export_state()
        owner_state = owner.export_state()
        if (queue.revision != 0 or queue.now.ticks != 0 or queue_state["records"]
                or owner.revision != 0):
            raise ContractError("nonempty_components", "New delivery requires fresh components")
        private_queue = EventQueue.from_state(queue_state)
        private_owner = CommandOwner.from_state(owner_state, self._model)
        candidate = self._read_bundle(private_queue, private_owner)
        self._check_budget(candidate)
        self._committed = candidate

    def _initialize(self, id: StableId, model: OwnerModel) -> None:
        self._id = checked_id(id, "delivery.id")
        if (type(model) is not OwnerModel or model.id != INBOX_MODEL
                or model.version != 1 or len(model.capabilities) != 1):
            raise ContractError("model_mismatch", "Notice delivery requires the inbox model")
        model.capability(RECEIVE_NOTICE, 1)
        self._model, self._mutating = model, False
        self._wire_header = tuple((key, freeze(value)) for key, value in (
            ("schema", self.SCHEMA), ("version", self.VERSION), ("id", id.to_wire()),
        ))

    @property
    def id(self) -> StableId:
        return self._id

    @property
    def recipient(self) -> StableId:
        return self._recipient

    @property
    def clock(self) -> Clock:
        return self._committed.queue.clock

    @property
    def now(self) -> Instant:
        """Acknowledged stream boundary, not a world-wide simulation date."""
        return self._committed.queue.now

    @property
    def revision(self) -> int:
        """Number of accepted receptions, including explicitly refused effects."""
        return self._committed.owner.revision

    @contextmanager
    def _mutation(self):
        if self._mutating:
            raise ContractError("reentrant_write", "A notice stream cannot be mutated reentrantly")
        self._mutating = True
        try:
            yield
        finally:
            self._mutating = False

    @staticmethod
    def _target(state: _Committed, target: Instant) -> None:
        if type(target) is not Instant:
            raise ContractError("invalid_time", "Target requires an exact Instant")
        if target.clock_id != state.queue.clock.id:
            raise ContractError("clock_mismatch", "Target belongs to another clock")
        if target.ticks < state.queue.now.ticks:
            raise ContractError("past_target", "Cannot target the acknowledged past")

    def _command(self, notice: Notice, owner: CommandOwner) -> Command:
        return Command(
            notice.id, owner.id, RECEIVE_NOTICE, 1, owner.revision,
            notice.to_wire(), Origin("event", self._id, notice.id),
        )

    def _check_result(self, receipt: AcceptedReceipt, notice: Notice) -> None:
        row = require_fields(receipt.result, {"notice_id", "received_at", "effect"}, "notice result")
        if (StableId.from_wire(row["notice_id"]) != notice.id
                or Instant.from_wire(row["received_at"]) != notice.receive_at):
            raise ContractError("invalid_state", "The result belongs to another reception")
        effect = require_fields(row["effect"], {"status", "rule", "result"}, "notice effect")
        if codec.dumps(effect["rule"]) != codec.dumps(self._rule_manifest):
            raise ContractError("model_mismatch", "The effect rule differs from the inbox rule")
        if self._rule_manifest is None:
            if effect["status"] != "none" or effect["result"] is not None:
                raise ContractError("invalid_state", "An inbox without a rule cannot report an effect")
        elif type(effect["status"]) is not str or effect["status"] not in {"accepted", "refused"}:
            raise ContractError("invalid_state", "Unknown reception effect status")
        elif effect["status"] == "refused":
            Reject.from_wire(effect["result"])

    def _read_bundle(self, queue: EventQueue, owner: CommandOwner) -> _Committed:
        """Full import/initialization validation; no effect rule is executed."""
        inbox = require_fields(owner.query(), {
            "schema", "version", "recipient", "clock_id", "max_notices", "rule", "received", "data",
        }, "inbox")
        if (inbox["schema"] != "noyau.inbox" or type(inbox["version"]) is not int
                or inbox["version"] != 1):
            raise ContractError("unsupported_schema", "Unsupported inbox schema or version")
        self._recipient = StableId.from_wire(inbox["recipient"])
        clock_id = StableId.from_wire(inbox["clock_id"])
        if clock_id != queue.clock.id:
            raise ContractError("clock_mismatch", "Queue and inbox clocks differ")
        self._capacity = min(
            parse_integer(inbox["max_notices"], "max_notices", 1),
            owner.revision + owner.remaining_receipts,
        )
        self._rule_manifest = inbox["rule"]
        records = tuple(queue._iter_records())
        if len(records) > self._capacity:
            raise ContractError("capacity_exceeded", "Retained notices exceed the inbox/receipt bound")
        # This adapter commits one reception at a time, never an entire batch.
        delivered = sorted((row for row in records if row.status == "delivered"), key=lambda row: row.order)
        minimum = len(records) + len(delivered) + sum(row.status == "cancelled" for row in records)
        if not minimum <= queue.revision <= minimum + queue.now.ticks:
            raise ContractError("invalid_state", "Queue revision disagrees with individual receptions")
        notices = {}
        assertions = {}
        for entry in records:
            item = entry.item
            notice = Notice.from_wire(item.payload)
            if (item.kind != NOTICE_KIND or item.id != notice.id or item.target != owner.id
                    or item.at != notice.receive_at or item.origin != notice.origin
                    or notice.recipient != self._recipient or notice.receive_at.clock_id != clock_id):
                raise ContractError("invalid_state", "Scheduled envelope and notice disagree")
            previous = assertions.get(notice.assertion.id)
            if previous is not None and previous != notice.assertion:
                raise ContractError("assertion_conflict", "An assertion identity has conflicting contents")
            assertions[notice.assertion.id] = notice.assertion
            notices[notice.id] = notice
        if type(inbox["received"]) is not list:
            raise ContractError("invalid_state", "Received notices must be a plain list")
        received = tuple(Notice.from_wire(value) for value in inbox["received"])
        receipts = tuple(owner._iter_receipts())
        if not len(received) == len(receipts) == len(delivered) == owner.revision:
            raise ContractError("invalid_state", "Received notices, receipts and deliveries disagree")
        for index, (entry, notice, receipt) in enumerate(zip(delivered, received, receipts)):
            scheduled = notices[entry.item.id]
            command = receipt.command
            if (notice != scheduled or command.id != notice.id or command.target != owner.id
                    or command.capability != RECEIVE_NOTICE or command.capability_version != 1
                    or command.expected_revision != index
                    or command.origin != Origin("event", self._id, notice.id)
                    or Notice.from_wire(command.payload) != notice):
                raise ContractError("invalid_state", "A reception and its command history disagree")
            self._check_result(receipt, notice)
        # Reuse the cached scheduled values instead of retaining duplicate
        # Python objects for each received view. Export still records every
        # occurrence required by the two underlying protocols.
        received = tuple(notices[notice.id] for notice in received)
        return _Committed(queue, owner, MappingProxyType(notices), received,
                          MappingProxyType({notice.id: notice for notice in received}))

    def _snapshot(self, state: _Committed) -> dict:
        return {"schema": self.SCHEMA, "version": self.VERSION, "id": self._id.to_wire(),
                "queue": state.queue.export_state(), "owner": state.owner.export_state()}

    def _check_budget(self, state: _Committed) -> None:
        # Reuse validated C01e fragments; a successful budget check does not
        # encode old notices or receipts again. Admission reserves queue control
        # growth, not an unknown future effect or new receipt's payload.
        for bound in (False, True):
            object_node((*self._wire_header,
                ("queue", state.queue._wire_snapshot(bound)),
                ("owner", state.owner._wire_snapshot()),
            )).check()

    def _publish(self, state: _Committed) -> None:
        self._check_budget(state)
        self._committed = state

    def schedule(self, notice: Notice, phase: int = 0) -> int:
        """Admit an immutable notice, or recover its existing exact identity."""
        with self._mutation():
            if type(notice) is not Notice:
                raise ContractError("invalid_notice", "Expected an exact Notice")
            current = self._committed
            if notice.recipient != self._recipient:
                raise ContractError("wrong_recipient", "The notice addresses another inbox")
            if notice.receive_at.clock_id != self.clock.id:
                raise ContractError("clock_mismatch", "The notice belongs to another clock")
            previous = current.notices.get(notice.id)
            if previous is None and len(current.notices) >= self._capacity:
                raise ContractError("capacity_exceeded", "The retained notice history is full")
            if previous is None and any(
                old.assertion.id == notice.assertion.id and old.assertion != notice.assertion
                for old in current.notices.values()
            ):
                raise ContractError("assertion_conflict", "An assertion identity has conflicting contents")
            queue = current.queue._fork()
            item = ScheduledItem(notice.id, notice.receive_at, phase, current.owner.id,
                                 NOTICE_KIND, notice.to_wire(), notice.origin)
            rank = queue.schedule(item)
            notices = current.notices
            if previous is None:
                notices = MappingProxyType({**notices, notice.id: notice})
            self._publish(replace(current, queue=queue, notices=notices))
            return rank

    def deliver_next(self, target: Instant) -> AcceptedReceipt | None:
        """Receive at most one due notice and acknowledge it in the same commit.

        ``target`` is a cutoff, not the reception date. A notice due at 12
        remains dated 12 when this method is called with a target of 30.
        No clock advance occurs when nothing is due; use ``advance_to``.
        """
        with self._mutation():
            current = self._committed
            self._target(current, target)
            preview = current.queue.preview_until(target, 1)
            if not preview.records:
                if preview.reason == "instant_limit":
                    raise ContractError("instant_limit", "The current instant's delivery budget is exhausted")
                return None
            entry = preview.records[0]
            notice = current.notices[entry.item.id]
            owner = current.owner._fork()
            command = self._command(notice, owner)
            receipt = owner.apply(command)
            if type(receipt) is Reject:
                # The inbox model accepts a valid reception even when its
                # optional effect refuses. A reception refusal blocks this
                # delivery and is not mistaken for received information.
                raise ContractError(receipt.code, "Inbox refused the reception before publication")
            self._check_result(receipt, notice)
            queue = current.queue._fork()
            batch = queue.preview_until(notice.receive_at, 1)
            if len(batch.records) != 1 or batch.records[0].item.id != notice.id:
                raise ContractError("invalid_state", "The selected notice is no longer first")
            queue.commit(batch)
            candidate = _Committed(
                queue, owner, current.notices, current.received + (notice,),
                MappingProxyType({**current.received_by_id, notice.id: notice}),
            )
            self._publish(candidate)
            return receipt

    def cancel(self, notice_id: StableId) -> str:
        """Cancel a notice before reception; retained identities are not erased."""
        with self._mutation():
            checked_id(notice_id, "notice_id")
            current = self._committed
            queue = current.queue._fork()
            result = queue.cancel(notice_id)
            self._publish(replace(current, queue=queue))
            return result

    def advance_to(self, target: Instant) -> Instant:
        """Advance only over an interval with no pending notice due by target."""
        with self._mutation():
            current = self._committed
            self._target(current, target)
            queue = current.queue._fork()
            preview = queue.preview_until(target, 1)
            if preview.reason == "instant_limit":
                raise ContractError("instant_limit", "A due notice is blocked by the instant budget")
            if preview.records:
                raise ContractError("pending_delivery", "Receive or cancel the due notice before advancing")
            queue.commit(preview)
            self._publish(replace(current, queue=queue))
            return queue.now

    def received(self) -> tuple[Notice, ...]:
        """Immutable received-only view; no time progression or rule execution."""
        return self._committed.received

    def received_notice(self, notice_id: StableId) -> Notice | None:
        checked_id(notice_id, "notice_id")
        return self._committed.received_by_id.get(notice_id)

    def receipt(self, notice_id: StableId) -> AcceptedReceipt | None:
        checked_id(notice_id, "notice_id")
        return self._committed.owner.receipt(notice_id)

    def query_state(self) -> dict:
        """Received data only; the copy of domain data can cost O(inbox size)."""
        state = self._committed
        return {"recipient": self._recipient, "received": state.received,
                "data": state.owner.query()["data"], "owner_revision": state.owner.revision,
                "acknowledged_until": state.queue.now}

    def query_progress(self, target: Instant | None = None) -> dict:
        """Host inspection of the stream, not a recipient knowledge view."""
        state = self._committed
        if target is not None:
            self._target(state, target)
        entry = state.queue.next_record()
        status, blocker = "empty", None
        if entry is not None:
            status = "ready"
            if target is not None and entry.item.at.ticks > target.ticks:
                status = "not_due"
            elif entry.item.at.ticks == state.queue.now.ticks and state.queue.instant_remaining == 0:
                status, blocker = "blocked", "instant_limit"
        return {"status": status, "blocker": blocker, "acknowledged_until": state.queue.now,
                "owner_revision": state.owner.revision,
                "next_notice": None if entry is None else {
                    "id": entry.item.id, "at": entry.item.at, "phase": entry.item.phase, "rank": entry.rank,
                }}

    def export_state(self) -> dict:
        """Full host checkpoint, including notices that have not arrived."""
        return self._snapshot(self._committed)

    @classmethod
    def from_state(cls, value: object, model: OwnerModel) -> NoticeDelivery:
        """Restore structure and cross-links without re-executing any effect."""
        if cls is not NoticeDelivery:
            raise ContractError("invalid_components", "Expected an exact NoticeDelivery")
        codec.dumps(value)
        row = require_fields(value, {"schema", "version", "id", "queue", "owner"}, "notice delivery")
        if (row["schema"] != cls.SCHEMA or type(row["version"]) is not int
                or row["version"] != cls.VERSION):
            raise ContractError("unsupported_schema", "Unsupported notice delivery schema or version")
        result = cls.__new__(cls)
        result._initialize(StableId.from_wire(row["id"]), model)
        queue = EventQueue.from_state(row["queue"])
        owner = CommandOwner.from_state(row["owner"], model)
        candidate = result._read_bundle(queue, owner)
        result._check_budget(candidate)
        result._committed = candidate
        return result
