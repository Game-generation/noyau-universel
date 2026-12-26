"""Exact local time and a bounded queue of deliveries, without domain effects.

A preview is a pure proposal. Committing it acknowledges queue delivery only;
it does not execute, roll back or make atomic any external application effect.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import codec
from ._wire import Node, array_node, freeze, limits, object_node
from .contracts import (
    ContractError, INT64_MAX, Origin, StableId, checked_int,
    parse_integer, require_fields, checked_id as _identity,
)


def _rational(value: object, name: str, *, positive: bool = False) -> Fraction:
    if type(value) not in (int, Fraction):
        raise ContractError("invalid_rational", f"{name} requires an exact rational")
    result = Fraction(value)
    checked_int(result.numerator, f"{name}.numerator")
    checked_int(result.denominator, f"{name}.denominator", 1)
    if positive and result <= 0:
        raise ContractError("invalid_rational", f"{name} must be positive")
    return result


@dataclass(frozen=True, slots=True)
class Instant:
    clock_id: StableId
    ticks: int

    def __post_init__(self) -> None:
        _identity(self.clock_id, "clock_id")
        checked_int(self.ticks, "ticks", 0)

    def compare(self, other: Instant) -> int:
        if type(self) is not Instant or type(other) is not Instant or other.clock_id != self.clock_id:
            raise ContractError("clock_mismatch", "Instants require the same clock")
        return (self.ticks > other.ticks) - (self.ticks < other.ticks)

    def to_wire(self) -> dict:
        return {"clock_id": self.clock_id.to_wire(), "ticks": str(self.ticks)}

    @classmethod
    def from_wire(cls, value: object) -> Instant:
        record = require_fields(value, {"clock_id", "ticks"}, "instant")
        return cls(StableId.from_wire(record["clock_id"]),
                   parse_integer(record["ticks"], "ticks", 0))


@dataclass(frozen=True, slots=True)
class Duration:
    clock_id: StableId
    ticks: int

    def __post_init__(self) -> None:
        _identity(self.clock_id, "clock_id")
        checked_int(self.ticks, "ticks", 0)

    def to_wire(self) -> dict:
        return {"clock_id": self.clock_id.to_wire(), "ticks": str(self.ticks)}

    @classmethod
    def from_wire(cls, value: object) -> Duration:
        record = require_fields(value, {"clock_id", "ticks"}, "duration")
        return cls(StableId.from_wire(record["clock_id"]),
                   parse_integer(record["ticks"], "ticks", 0))


@dataclass(frozen=True, slots=True)
class Clock:
    id: StableId
    epoch: StableId
    quantum_seconds: Fraction | None = None

    def __post_init__(self) -> None:
        _identity(self.id, "clock.id")
        _identity(self.epoch, "clock.epoch")
        if self.quantum_seconds is not None:
            object.__setattr__(self, "quantum_seconds",
                               _rational(self.quantum_seconds, "quantum_seconds", positive=True))

    def instant(self, ticks: int) -> Instant:
        return Instant(self.id, ticks)

    def duration(self, ticks: int) -> Duration:
        return Duration(self.id, ticks)

    def _check(self, value: Instant | Duration) -> None:
        if type(value) not in (Instant, Duration) or value.clock_id != self.id:
            raise ContractError("clock_mismatch", "A conversion between clocks is not defined")

    def duration_from_seconds(self, seconds: Fraction | int) -> Duration:
        if self.quantum_seconds is None:
            raise ContractError("no_time_scale", "This logical clock has no scale in seconds")
        seconds = _rational(seconds, "seconds")
        ticks = seconds / self.quantum_seconds
        if ticks.denominator != 1:
            raise ContractError("unrepresentable_time", "The duration is not an exact number of ticks")
        return self.duration(ticks.numerator)

    def seconds(self, duration: Duration) -> Fraction:
        if type(duration) is not Duration:
            raise ContractError("invalid_duration", "Expected a duration")
        self._check(duration)
        if self.quantum_seconds is None:
            raise ContractError("no_time_scale", "This logical clock has no scale in seconds")
        return _rational(duration.ticks * self.quantum_seconds, "seconds")

    def add(self, instant: Instant, duration: Duration) -> Instant:
        if type(instant) is not Instant or type(duration) is not Duration:
            raise ContractError("invalid_time", "Expected an instant and a duration")
        self._check(instant)
        self._check(duration)
        return self.instant(instant.ticks + duration.ticks)

    def between(self, start: Instant, end: Instant) -> Duration:
        if type(start) is not Instant or type(end) is not Instant:
            raise ContractError("invalid_time", "Expected two instants")
        self._check(start)
        self._check(end)
        return self.duration(end.ticks - start.ticks)

    def to_wire(self) -> dict:
        quantum = None if self.quantum_seconds is None else {
            "numerator": str(self.quantum_seconds.numerator),
            "denominator": str(self.quantum_seconds.denominator),
        }
        return {"id": self.id.to_wire(), "epoch": self.epoch.to_wire(),
                "quantum_seconds": quantum}

    @classmethod
    def from_wire(cls, value: object) -> Clock:
        record = require_fields(value, {"id", "epoch", "quantum_seconds"}, "clock")
        quantum = record["quantum_seconds"]
        if quantum is not None:
            fields = require_fields(quantum, {"numerator", "denominator"}, "quantum")
            numerator = parse_integer(fields["numerator"], "quantum.numerator", 1)
            denominator = parse_integer(fields["denominator"], "quantum.denominator", 1)
            quantum = Fraction(numerator, denominator)
            if quantum.numerator != numerator or quantum.denominator != denominator:
                raise ContractError("invalid_rational", "The clock quantum must be reduced")
        return cls(StableId.from_wire(record["id"]),
                   StableId.from_wire(record["epoch"]), quantum)


@dataclass(frozen=True, slots=True, init=False)
class ScheduledItem:
    """Immutable scheduled input; reading ``payload`` returns a fresh value."""

    id: StableId
    at: Instant
    phase: int
    target: StableId
    kind: StableId
    origin: Origin
    _payload_json: str

    def __init__(self, id: StableId, at: Instant, phase: int, target: StableId,
                 kind: StableId, payload: object, origin: Origin):
        _identity(id, "item.id")
        _identity(target, "item.target")
        _identity(kind, "item.kind")
        if type(at) is not Instant:
            raise ContractError("invalid_time", "Scheduled input requires an instant")
        checked_int(phase, "phase", 0)
        if type(origin) is not Origin:
            raise ContractError("invalid_origin", "Scheduled input requires an origin")
        payload_json = codec.dumps(payload)
        for field, value in (("id", id), ("at", at), ("phase", phase),
                             ("target", target), ("kind", kind), ("origin", origin),
                             ("_payload_json", payload_json)):
            object.__setattr__(self, field, value)

    @property
    def payload(self) -> object:
        return codec.loads(self._payload_json)

    def to_wire(self) -> dict:
        return {"id": self.id.to_wire(), "at": self.at.to_wire(), "phase": str(self.phase),
                "target": self.target.to_wire(), "kind": self.kind.to_wire(),
                "payload": self.payload, "origin": self.origin.to_wire()}

    @classmethod
    def from_wire(cls, value: object) -> ScheduledItem:
        record = require_fields(value, {"id", "at", "phase", "target", "kind", "payload", "origin"}, "item")
        return cls(StableId.from_wire(record["id"]), Instant.from_wire(record["at"]),
                   parse_integer(record["phase"], "phase", 0),
                   StableId.from_wire(record["target"]), StableId.from_wire(record["kind"]),
                   record["payload"], Origin.from_wire(record["origin"]))


@dataclass(frozen=True, slots=True)
class ScheduledRecord:
    item: ScheduledItem
    rank: int
    status: str

    def __post_init__(self) -> None:
        if type(self.item) is not ScheduledItem:
            raise ContractError("invalid_item", "A record requires a scheduled input")
        checked_int(self.rank, "rank", 0)
        if type(self.status) is not str or self.status not in {"pending", "delivered", "cancelled"}:
            raise ContractError("invalid_state", "Unknown scheduled record status")

    @property
    def order(self) -> tuple[int, int, int]:
        return self.item.at.ticks, self.item.phase, self.rank

    def to_wire(self) -> dict:
        return {"item": self.item.to_wire(), "rank": str(self.rank), "status": self.status}


@dataclass(frozen=True, slots=True)
class DeliveryBatch:
    queue_id: StableId
    revision: int
    target: Instant
    limit: int
    records: tuple[ScheduledRecord, ...]
    reached: Instant
    phase: int
    cursor_rank: int
    delivered_at_tick: int
    reason: str

    def __post_init__(self) -> None:
        _identity(self.queue_id, "queue_id")
        checked_int(self.revision, "revision", 0)
        checked_int(self.limit, "limit", 1, 1_000_000)
        checked_int(self.phase, "phase", -1)
        checked_int(self.cursor_rank, "cursor_rank", -1)
        checked_int(self.delivered_at_tick, "delivered_at_tick", 0, 1_000_000)
        if type(self.target) is not Instant or type(self.reached) is not Instant:
            raise ContractError("invalid_time", "A batch requires target and reached instants")
        if self.target.clock_id != self.reached.clock_id:
            raise ContractError("clock_mismatch", "A batch belongs to one clock")
        if type(self.records) is not tuple or any(type(row) is not ScheduledRecord for row in self.records):
            raise ContractError("invalid_batch", "Delivery records must be an immutable tuple")
        if type(self.reason) is not str or self.reason not in {"target_reached", "work_limit", "instant_limit"}:
            raise ContractError("invalid_batch", "Unknown delivery stop reason")


@dataclass(frozen=True, slots=True)
class _RecordWire:
    """Shared immutable item/rank plus normal and reserved status wrappers."""

    item: Node
    rank: Node
    value: Node
    bound: Node


def _record_wire(record: ScheduledRecord, previous: _RecordWire | None = None) -> _RecordWire:
    item = freeze(record.item.to_wire()) if previous is None else previous.item
    rank = freeze(str(record.rank)) if previous is None else previous.rank
    bound = (object_node((("item", item), ("rank", rank), ("status", freeze("cancelled"))))
             if previous is None else previous.bound)
    value = (bound if record.status == "cancelled" else
             object_node((("item", item), ("rank", rank), ("status", freeze(record.status)))))
    return _RecordWire(item, rank, value, bound)


class EventQueue:
    """Single-owner queue with explicit preview/commit and complete history.

    Records (including cancelled and delivered ones) are retained for ID
    consistency, within ``max_entries`` and the codec's document limit.
    Capacity exhaustion is an error, never silent loss of deduplication.
    Pending records are still sorted and dictionaries copied on mutation.
    Immutable wire fragments avoid reconverting retained payloads; aggregate
    budgets preserve the complete snapshot limit without exporting its tree.
    It is deliberately single-threaded; hosts must serialize its mutations.
    """

    SCHEMA = "noyau.event_queue"
    VERSION = 1

    def __init__(self, id: StableId, clock: Clock, *, max_entries: int = 1024,
                 instant_limit: int = 1024):
        self._id = _identity(id, "queue.id")
        if type(clock) is not Clock:
            raise ContractError("invalid_clock", "Expected a clock definition")
        self._clock = clock
        self._max_entries = checked_int(max_entries, "max_entries", 1, 1_000_000)
        self._instant_limit = checked_int(instant_limit, "instant_limit", 1, 1_000_000)
        self._revision = 0
        self._now = clock.instant(0)
        self._phase = -1
        self._cursor_rank = -1
        self._delivered_at_tick = 0
        self._next_rank = 0
        self._entries: dict[StableId, ScheduledRecord] = {}
        self._wire_entries: dict[StableId, _RecordWire] = {}
        self._wire_header = tuple((key, freeze(value)) for key, value in (
            ("schema", self.SCHEMA), ("version", self.VERSION),
            ("id", self._id.to_wire()), ("clock", self._clock.to_wire()),
            ("max_entries", str(self._max_entries)), ("instant_limit", str(self._instant_limit)),
        ))
        self._wire_state = self._build_wire(self._wire_entries)
        self._wire_bound = self._build_wire(self._wire_entries, bound=True)
        self._wire_bound.check()
        # A current document can fit a changed profile while its reservation
        # does not. Only full capacity checks can renew this fork guarantee.
        self._capacity_limits = limits()

    @property
    def id(self) -> StableId:
        return self._id

    @property
    def clock(self) -> Clock:
        return self._clock

    @property
    def now(self) -> Instant:
        return self._now

    @property
    def revision(self) -> int:
        return self._revision

    def query(self, item_id: StableId) -> ScheduledRecord | None:
        _identity(item_id, "item_id")
        return self._entries.get(item_id)

    def next_record(self) -> ScheduledRecord | None:
        """Earliest pending immutable record, without encoding or copying history.

        This reference implementation scans retained history in O(H) time and
        O(1) auxiliary space. A record's payload is copied only if read.
        """
        return min((record for record in self._entries.values()
                    if record.status == "pending"), key=lambda record: record.order,
                   default=None)

    @property
    def instant_remaining(self) -> int:
        """Delivery budget left at ``now``; a later tick starts a fresh budget."""
        return self._instant_limit - self._delivered_at_tick

    def next_boundary(self) -> Instant | None:
        record = self.next_record()
        return None if record is None else record.item.at

    def _fork(self) -> EventQueue:
        """Private runtime copy; all mutable maps are replaced on write.

        A changed codec profile deliberately uses the old import boundary.
        Under a stable profile, already checked state and wire nodes can be
        shared without running payload parsers or rebuilding historical rows.
        """
        if self._capacity_limits != limits():
            return EventQueue.from_state(self.export_state())
        result = EventQueue.__new__(EventQueue)
        result.__dict__.update(self.__dict__)
        return result

    def _iter_records(self):
        """Private immutable-record iterator in retained rank order."""
        return iter(self._entries.values())

    def _wire_snapshot(self, bound: bool = False) -> Node:
        """Private already-aggregated checkpoint or future-control budget."""
        return self._wire_bound if bound else self._wire_state

    def _build_wire(self, entries: dict[StableId, _RecordWire], *,
                    revision: int | None = None, next_rank: int | None = None,
                    batch: DeliveryBatch | None = None, bound: bool = False) -> Node:
        now = self._now if batch is None else batch.reached
        return object_node((*self._wire_header,
            ("revision", freeze(str(INT64_MAX if bound else
                                   self._revision if revision is None else revision))),
            ("next_rank", freeze(str(INT64_MAX if bound else
                                    self._next_rank if next_rank is None else next_rank))),
            ("now", freeze({"clock_id": now.clock_id.to_wire(),
                            "ticks": str(INT64_MAX if bound else now.ticks)})),
            ("phase", freeze(str(INT64_MAX if bound else
                                self._phase if batch is None else batch.phase))),
            ("cursor_rank", freeze(str(INT64_MAX if bound else
                                      self._cursor_rank if batch is None else batch.cursor_rank))),
            ("delivered_at_tick", freeze(str(INT64_MAX if bound else
                                            self._delivered_at_tick if batch is None else batch.delivered_at_tick))),
            ("records", array_node(row.bound if bound else row.value for row in entries.values())),
        ))

    def _snapshot(self, *, entries: dict | None = None, revision: int | None = None,
                  next_rank: int | None = None, batch: DeliveryBatch | None = None) -> dict:
        entries = self._entries if entries is None else entries
        return {
            "schema": self.SCHEMA, "version": self.VERSION,
            "id": self._id.to_wire(), "clock": self._clock.to_wire(),
            "max_entries": str(self._max_entries), "instant_limit": str(self._instant_limit),
            "revision": str(self._revision if revision is None else revision),
            "next_rank": str(self._next_rank if next_rank is None else next_rank),
            "now": (self._now if batch is None else batch.reached).to_wire(),
            "phase": str(self._phase if batch is None else batch.phase),
            "cursor_rank": str(self._cursor_rank if batch is None else batch.cursor_rank),
            "delivered_at_tick": str(self._delivered_at_tick if batch is None else batch.delivered_at_tick),
            "records": [record.to_wire() for record in sorted(entries.values(), key=lambda record: record.rank)],
        }

    def _check_capacity(self, entries: dict[StableId, ScheduledRecord]) -> None:
        """Reserve wire space for all future status and cursor enlargements.

        The bounding document is only a byte/node budget, not an importable
        state. Without this reservation a full pending queue could no longer
        acknowledge or cancel its records, because those status names are
        longer and clock/revision counters may later need more digits.
        """
        bound = self._snapshot(entries=entries, revision=INT64_MAX, next_rank=INT64_MAX)
        bound["now"]["ticks"] = str(INT64_MAX)
        for field in ("phase", "cursor_rank", "delivered_at_tick"):
            bound[field] = str(INT64_MAX)
        for row in bound["records"]:
            row["status"] = "cancelled"  # Nine bytes, also the length of 'delivered'.
        codec.dumps(bound)

    def schedule(self, item: ScheduledItem) -> int:
        if type(item) is not ScheduledItem:
            raise ContractError("invalid_item", "Expected a scheduled input")
        existing = self._entries.get(item.id)
        if existing is not None:
            if existing.item != item:
                raise ContractError("id_conflict", "An input ID cannot be reused with different content")
            return existing.rank
        self._clock._check(item.at)
        if item.at.ticks < self._now.ticks or (
            item.at.ticks == self._now.ticks and item.phase < self._phase
        ):
            raise ContractError("past_event", "An input cannot enter a committed past phase")
        if len(self._entries) >= self._max_entries:
            raise ContractError("capacity_exceeded", "The retained input history is full")
        revision = checked_int(self._revision + 1, "revision", 0)
        next_rank = checked_int(self._next_rank + 1, "next_rank", 0)
        record = ScheduledRecord(item, self._next_rank, "pending")
        candidate = {**self._entries, item.id: record}
        if self._capacity_limits != limits():
            self._check_capacity(candidate)
        wire_entries = {**self._wire_entries, item.id: _record_wire(record)}
        wire_bound = self._build_wire(wire_entries, bound=True)
        wire_bound.check()
        wire_state = self._build_wire(wire_entries, revision=revision, next_rank=next_rank)
        self._entries, self._wire_entries = candidate, wire_entries
        self._wire_state, self._wire_bound = wire_state, wire_bound
        self._revision, self._next_rank = revision, next_rank
        self._capacity_limits = limits()
        return record.rank

    def cancel(self, item_id: StableId) -> str:
        _identity(item_id, "item_id")
        existing = self._entries.get(item_id)
        if existing is None:
            return "unknown"
        if existing.status != "pending":
            return existing.status
        revision = checked_int(self._revision + 1, "revision", 0)
        record = ScheduledRecord(existing.item, existing.rank, "cancelled")
        candidate = {**self._entries, item_id: record}
        if self._capacity_limits != limits():
            codec.dumps(self._snapshot(entries=candidate, revision=revision))
        wire_entries = {**self._wire_entries, item_id: _record_wire(record, self._wire_entries[item_id])}
        wire_state = self._build_wire(wire_entries, revision=revision)
        wire_state.check()
        self._entries, self._revision = candidate, revision
        self._wire_entries, self._wire_state = wire_entries, wire_state
        return "cancelled"

    def preview_until(self, target: Instant, limit: int) -> DeliveryBatch:
        if type(target) is not Instant:
            raise ContractError("invalid_time", "Target requires an instant")
        self._clock._check(target)
        if target.ticks < self._now.ticks:
            raise ContractError("past_target", "Cannot advance into the committed past")
        checked_int(limit, "limit", 1, 1_000_000)
        eligible = sorted(
            (record for record in self._entries.values()
             if record.status == "pending" and record.item.at.ticks <= target.ticks),
            key=lambda record: record.order,
        )
        delivered: list[ScheduledRecord] = []
        tick, phase, rank = self._now.ticks, self._phase, self._cursor_rank
        count = self._delivered_at_tick
        reason = "target_reached"
        for record in eligible:
            if len(delivered) == limit:
                reason = "work_limit"
                break
            if record.item.at.ticks != tick:
                tick, phase, rank, count = record.item.at.ticks, -1, -1, 0
            if count == self._instant_limit:
                reason = "instant_limit"
                break
            delivered.append(record)
            count += 1
            phase, rank = record.item.phase, record.rank
        else:
            if target.ticks != tick:
                tick, phase, rank, count = target.ticks, -1, -1, 0
        return DeliveryBatch(self._id, self._revision, target, limit, tuple(delivered),
                             self._clock.instant(tick), phase, rank, count, reason)

    def commit(self, batch: DeliveryBatch) -> None:
        if type(batch) is not DeliveryBatch or batch.queue_id != self._id:
            raise ContractError("invalid_batch", "Delivery belongs to another queue")
        if batch.revision != self._revision:
            raise ContractError("stale_revision", "Queue changed after the preview")
        expected = self.preview_until(batch.target, batch.limit)
        if batch != expected:
            raise ContractError("invalid_batch", "Delivery proposal has been altered")
        if not batch.records and batch.reached == self._now:
            return
        revision = checked_int(self._revision + 1, "revision", 0)
        candidate = self._entries.copy()
        for record in batch.records:
            candidate[record.item.id] = ScheduledRecord(record.item, record.rank, "delivered")
        if self._capacity_limits != limits():
            codec.dumps(self._snapshot(entries=candidate, revision=revision, batch=batch))
        wire_entries = self._wire_entries.copy()
        for record in batch.records:
            wire_entries[record.item.id] = _record_wire(candidate[record.item.id], wire_entries[record.item.id])
        wire_state = self._build_wire(wire_entries, revision=revision, batch=batch)
        wire_state.check()
        self._entries, self._revision = candidate, revision
        self._wire_entries, self._wire_state = wire_entries, wire_state
        self._now, self._phase = batch.reached, batch.phase
        self._cursor_rank, self._delivered_at_tick = batch.cursor_rank, batch.delivered_at_tick

    def export_state(self) -> dict:
        """Fresh portable data. Export is a read operation."""
        return self._snapshot()

    @classmethod
    def from_state(cls, value: object) -> EventQueue:
        """Validate in isolation; a failure cannot change an existing queue."""
        codec.dumps(value)
        record = require_fields(value, {
            "schema", "version", "id", "clock", "max_entries", "instant_limit",
            "revision", "next_rank", "now", "phase", "cursor_rank",
            "delivered_at_tick", "records",
        }, "queue state")
        if (record["schema"] != cls.SCHEMA or type(record["version"]) is not int
                or record["version"] != cls.VERSION):
            raise ContractError("unsupported_schema", "Unsupported queue schema or version")
        queue = cls(StableId.from_wire(record["id"]), Clock.from_wire(record["clock"]),
                    max_entries=parse_integer(record["max_entries"], "max_entries", 1, 1_000_000),
                    instant_limit=parse_integer(record["instant_limit"], "instant_limit", 1, 1_000_000))
        queue._now = Instant.from_wire(record["now"])
        queue._clock._check(queue._now)
        queue._revision = parse_integer(record["revision"], "revision", 0)
        queue._next_rank = parse_integer(record["next_rank"], "next_rank", 0)
        queue._phase = parse_integer(record["phase"], "phase", -1)
        queue._cursor_rank = parse_integer(record["cursor_rank"], "cursor_rank", -1)
        queue._delivered_at_tick = parse_integer(record["delivered_at_tick"], "delivered_at_tick", 0, queue._instant_limit)
        rows = record["records"]
        if type(rows) is not list or len(rows) > queue._max_entries:
            raise ContractError("invalid_state", "Invalid retained history")
        delivered_here: list[ScheduledRecord] = []
        delivered_per_tick: dict[int, int] = {}
        cancelled_count = 0
        delivered_count = 0
        for index, row in enumerate(rows):
            data = require_fields(row, {"item", "rank", "status"}, "record")
            item = ScheduledItem.from_wire(data["item"])
            queue._clock._check(item.at)
            rank = parse_integer(data["rank"], "rank", 0)
            status = data["status"]
            if rank != index or item.id in queue._entries or status not in ("pending", "delivered", "cancelled"):
                raise ContractError("invalid_state", "Duplicate, unordered or invalid history entry")
            entry = ScheduledRecord(item, rank, status)
            if status == "pending" and entry.order <= (queue._now.ticks, queue._phase, queue._cursor_rank):
                raise ContractError("invalid_state", "A pending input is in the committed past")
            if status == "delivered":
                delivered_count += 1
                count = delivered_per_tick.get(item.at.ticks, 0) + 1
                delivered_per_tick[item.at.ticks] = count
                if count > queue._instant_limit:
                    raise ContractError("invalid_state", "Historical instant limit was exceeded")
                if item.at.ticks > queue._now.ticks:
                    raise ContractError("invalid_state", "An input was delivered in the future")
                if item.at.ticks == queue._now.ticks:
                    delivered_here.append(entry)
            if status == "cancelled":
                cancelled_count += 1
            queue._entries[item.id] = entry
        if queue._next_rank != len(rows):
            raise ContractError("invalid_state", "Next rank is inconsistent with retained history")
        # Schema v1 retains every scheduled, cancelled and delivered entry.
        # A nonempty commit delivers >= 1 entry or advances >= 1 integer tick;
        # repeated previews/commits and duplicate inputs do not add revisions.
        minimum_revision = len(rows) + cancelled_count + bool(delivered_count or queue._now.ticks)
        maximum_revision = len(rows) + cancelled_count + delivered_count + queue._now.ticks
        if not minimum_revision <= queue._revision <= maximum_revision:
            raise ContractError("invalid_state", "Revision is incompatible with retained transitions")
        if queue._delivered_at_tick != len(delivered_here):
            raise ContractError("invalid_state", "Instant delivery count does not match history")
        cursor = (-1, -1) if not delivered_here else max(
            (entry.item.phase, entry.rank) for entry in delivered_here
        )
        if (queue._phase, queue._cursor_rank) != cursor:
            raise ContractError("invalid_state", "Phase cursor does not match deliveries")
        # Import remains a full validation boundary. Only after all history
        # checks are satisfied are immutable runtime fragments reconstructed.
        queue._check_capacity(queue._entries)
        queue._wire_entries = {key: _record_wire(entry) for key, entry in queue._entries.items()}
        queue._wire_state = queue._build_wire(queue._wire_entries)
        queue._wire_bound = queue._build_wire(queue._wire_entries, bound=True)
        queue._capacity_limits = limits()
        return queue
