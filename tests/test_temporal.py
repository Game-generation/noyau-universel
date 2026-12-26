"""Conformance risks for exact time, delivery and checkpoint boundaries."""

from dataclasses import replace
from fractions import Fraction
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.temporal import Clock, Duration, EventQueue, Instant, ScheduledItem


def ident(value: str) -> StableId:
    return StableId("test", value)


class TemporalTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"))
        self.origin = Origin("initial", ident("source"), ident("configuration"))

    def item(self, name="a", tick=1, phase=0, payload=None):
        return ScheduledItem(ident(name), self.clock.instant(tick), phase,
                             ident("consumer"), ident("input"), payload, self.origin)

    def queue(self, **limits):
        return EventQueue(ident("queue"), self.clock, **limits)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_logical_clock_does_not_invent_seconds(self):
        self.assert_code("no_time_scale", self.clock.duration_from_seconds, 1)
        self.assert_code("no_time_scale", self.clock.seconds, self.clock.duration(1))
        self.assertEqual(self.clock.add(self.clock.instant(7), self.clock.duration(3)), self.clock.instant(10))
        self.assertEqual(self.clock.between(self.clock.instant(7), self.clock.instant(10)), self.clock.duration(3))

    def test_quantum_conversion_is_exact_and_optional(self):
        clock = Clock(ident("fine"), ident("epoch"), Fraction(1, 120))
        self.assertEqual(clock.duration_from_seconds(Fraction(3, 2)), clock.duration(180))
        self.assertEqual(clock.seconds(clock.duration(3)), Fraction(1, 40))
        self.assert_code("unrepresentable_time", clock.duration_from_seconds, Fraction(1, 121))
        self.assertEqual(Clock.from_wire(clock.to_wire()), clock)

    def test_cross_clock_operations_require_a_conversion(self):
        other = Clock(ident("other"), ident("epoch"))
        self.assert_code("clock_mismatch", self.clock.instant(0).compare, other.instant(0))
        self.assert_code("clock_mismatch", self.clock.add, self.clock.instant(0), other.duration(1))
        self.assert_code("clock_mismatch", self.queue().preview_until, other.instant(2), 1)
        self.assertEqual(self.clock.instant(1).compare(self.clock.instant(2)), -1)

    def test_integer_and_rational_boundaries(self):
        for value in (True, 1.0, -1, INT64_MAX + 1):
            with self.subTest(value=value), self.assertRaises(ContractError):
                self.clock.instant(value)
        self.assert_code("integer_range", self.clock.add, self.clock.instant(INT64_MAX), self.clock.duration(1))
        self.assert_code("integer_range", self.clock.between, self.clock.instant(2), self.clock.instant(1))
        for quantum in (0, -1, 0.1, True, Fraction(1, INT64_MAX + 1)):
            with self.subTest(quantum=quantum), self.assertRaises(ContractError):
                Clock(ident("invalid"), ident("epoch"), quantum)

    def test_large_ticks_roundtrip_without_json_numeric_loss(self):
        tick = 2**53 + 1
        instant = self.clock.instant(tick)
        self.assertEqual(instant.to_wire()["ticks"], str(tick))
        self.assertEqual(Instant.from_wire(codec.loads(codec.dumps(instant.to_wire()))), instant)
        self.assertEqual(Duration.from_wire(self.clock.duration(tick).to_wire()).ticks, tick)
        queue = self.queue()
        queue.commit(queue.preview_until(instant, 1))
        restored = EventQueue.from_state(codec.loads(codec.dumps(queue.export_state())))
        self.assertEqual(restored.now, instant)

    def test_preview_reads_do_not_move_time_or_revision(self):
        queue = self.queue()
        queue.schedule(self.item())
        before = queue.export_state()
        batch = queue.preview_until(self.clock.instant(10), 5)
        self.assertEqual(batch.reason, "target_reached")
        self.assertEqual(queue.next_boundary(), self.clock.instant(1))
        self.assertEqual(queue.query(ident("a")).status, "pending")
        self.assertEqual(queue.export_state(), before)
        queue.commit(batch)
        self.assertEqual(queue.now, self.clock.instant(10))
        self.assertEqual(queue.query(ident("a")).status, "delivered")

    def test_order_is_tick_then_phase_then_persisted_rank(self):
        queue = self.queue()
        for item in (self.item("a", 5, 2), self.item("b", 5, 1), self.item("c", 5, 1), self.item("d", 2)):
            queue.schedule(item)
        batch = queue.preview_until(self.clock.instant(8), 10)
        self.assertEqual([row.item.id.value for row in batch.records], ["d", "b", "c", "a"])
        restored = EventQueue.from_state(queue.export_state())
        self.assertEqual(restored.preview_until(self.clock.instant(8), 10), batch)

    def test_work_budget_reports_actual_boundary(self):
        queue = self.queue()
        queue.schedule(self.item("a", 5))
        queue.schedule(self.item("b", 7))
        batch = queue.preview_until(self.clock.instant(100), 1)
        self.assertEqual((batch.reached.ticks, batch.reason), (5, "work_limit"))
        queue.commit(batch)
        self.assertEqual(queue.now.ticks, 5)
        batch = queue.preview_until(self.clock.instant(100), 1)
        self.assertEqual((batch.reached.ticks, batch.reason), (100, "target_reached"))
        self.assertEqual([row.item.id.value for row in batch.records], ["b"])

    def test_duplicate_identity_is_stable_after_delivery_and_cancellation(self):
        queue = self.queue()
        first, second = self.item("a"), self.item("b", 2)
        rank = queue.schedule(first)
        queue.schedule(second)
        queue.cancel(second.id)
        queue.commit(queue.preview_until(self.clock.instant(10), 10))
        before = queue.export_state()
        self.assertEqual(queue.schedule(first), rank)
        self.assertEqual(queue.schedule(second), 1)
        self.assertEqual(queue.cancel(first.id), "delivered")
        self.assertEqual(queue.cancel(second.id), "cancelled")
        self.assertEqual(queue.cancel(ident("absent")), "unknown")
        self.assert_code("id_conflict", queue.schedule, self.item("a", payload={"value": 4}))
        self.assertEqual(queue.export_state(), before)

    def test_cancelled_input_does_not_return_after_resume(self):
        queue = self.queue()
        queue.schedule(self.item())
        queue.cancel(ident("a"))
        restored = EventQueue.from_state(queue.export_state())
        batch = restored.preview_until(self.clock.instant(100), 10)
        self.assertFalse(batch.records)
        restored.commit(batch)
        self.assertEqual(restored.query(ident("a")).status, "cancelled")

    def test_stale_and_modified_batches_reject_without_mutation(self):
        queue = self.queue()
        queue.schedule(self.item())
        batch = queue.preview_until(self.clock.instant(2), 10)
        before = queue.export_state()
        self.assert_code("invalid_batch", queue.commit, replace(batch, phase=9))
        self.assertEqual(queue.export_state(), before)
        queue.schedule(self.item("b", 3))
        before = queue.export_state()
        self.assert_code("stale_revision", queue.commit, batch)
        self.assertEqual(queue.export_state(), before)

    def test_current_phase_cannot_be_reopened(self):
        queue = self.queue()
        queue.schedule(self.item("a", 5, 2))
        queue.commit(queue.preview_until(self.clock.instant(5), 10))
        before = queue.export_state()
        self.assert_code("past_event", queue.schedule, self.item("past", 4, 9))
        self.assert_code("past_event", queue.schedule, self.item("phase", 5, 1))
        self.assertEqual(queue.export_state(), before)
        queue.schedule(self.item("same", 5, 2))
        queue.schedule(self.item("next", 5, 3))
        batch = queue.preview_until(self.clock.instant(5), 10)
        self.assertEqual([row.item.id.value for row in batch.records], ["same", "next"])

    def test_batch_types_cannot_exploit_boolean_integer_equality(self):
        queue = self.queue()
        queue.schedule(self.item())
        batch = queue.preview_until(self.clock.instant(1), 1)
        before = queue.export_state()
        for field in ("revision", "phase", "cursor_rank", "delivered_at_tick"):
            with self.subTest(field=field), self.assertRaises(ContractError):
                queue.commit(replace(batch, **{field: bool(getattr(batch, field))}))
        with self.assertRaises(ContractError):
            row = replace(batch.records[0], rank=False)
            queue.commit(replace(batch, records=(row,)))
        self.assertEqual(queue.export_state(), before)

    def test_instant_budget_survives_repeated_previews_and_resume(self):
        queue = self.queue(instant_limit=2)
        for name in ("a", "b", "c"):
            queue.schedule(self.item(name, 5))
        batch = queue.preview_until(self.clock.instant(9), 20)
        self.assertEqual((len(batch.records), batch.reached.ticks, batch.reason), (2, 5, "instant_limit"))
        queue.commit(batch)
        restored = EventQueue.from_state(queue.export_state())
        blocked = restored.preview_until(self.clock.instant(9), 20)
        self.assertEqual((len(blocked.records), blocked.reached.ticks, blocked.reason), (0, 5, "instant_limit"))
        before = restored.export_state()
        restored.commit(blocked)
        self.assertEqual(restored.export_state(), before)
        restored.cancel(ident("c"))
        restored.commit(restored.preview_until(self.clock.instant(9), 20))
        restored.schedule(self.item("d", 9))
        self.assertEqual(len(restored.preview_until(self.clock.instant(9), 20).records), 1)

    def test_snapshot_resume_matches_uninterrupted_same_operations(self):
        queue = self.queue()
        for index in range(7):
            queue.schedule(self.item(f"e{index}", index // 2, index % 2))
        queue.cancel(ident("e3"))
        queue.commit(queue.preview_until(self.clock.instant(20), 2))
        restored = EventQueue.from_state(codec.loads(codec.dumps(queue.export_state())))
        for limit in (1, 2, 9):
            a = queue.preview_until(self.clock.instant(20), limit)
            b = restored.preview_until(self.clock.instant(20), limit)
            self.assertEqual(a, b)
            queue.commit(a)
            restored.commit(b)
            self.assertEqual(queue.export_state(), restored.export_state())

    def test_batch_partition_preserves_deliveries_but_not_technical_revision_count(self):
        queue = self.queue()
        for index in range(7):
            queue.schedule(self.item(f"e{index}", index // 2, index % 2))
        queue.cancel(ident("e3"))
        split = EventQueue.from_state(queue.export_state())
        full = queue.preview_until(self.clock.instant(20), 20)
        expected = [r.item.id for r in full.records]
        queue.commit(full)
        actual = []
        for _ in range(10):
            batch = split.preview_until(self.clock.instant(20), 1)
            actual.extend(r.item.id for r in batch.records)
            split.commit(batch)
            if batch.reason == "target_reached":
                break
        self.assertEqual(actual, expected)
        a, b = queue.export_state(), split.export_state()
        self.assertNotEqual(a.pop("revision"), b.pop("revision"))
        self.assertEqual(a, b)

    def test_payload_and_export_are_isolated_from_mutable_callers(self):
        source = {"values": [1, 2]}
        item = self.item(payload=source)
        source["values"].append(99)
        queue = self.queue()
        queue.schedule(item)
        item.payload["values"].append(88)
        exported = queue.export_state()
        exported["records"][0]["item"]["payload"]["values"].append(77)
        self.assertEqual(queue.query(item.id).item.payload, {"values": [1, 2]})

    def test_history_capacity_does_not_forget_prior_identities(self):
        queue = self.queue(max_entries=1)
        queue.schedule(self.item())
        queue.cancel(ident("a"))
        before = queue.export_state()
        self.assert_code("capacity_exceeded", queue.schedule, self.item("b"))
        self.assertEqual(queue.export_state(), before)
        self.assertEqual(queue.schedule(self.item()), 0)

    def test_document_capacity_is_checked_before_mutation(self):
        queue = self.queue(max_entries=100)
        for index in range(100):
            before = queue.export_state()
            try:
                queue.schedule(self.item(f"large{index}", payload="x" * 60_000))
            except ContractError:
                self.assertEqual(queue.export_state(), before)
                self.assertEqual(EventQueue.from_state(before).export_state(), before)
                break
        else:
            self.fail("The bounded snapshot limit was never enforced")

    def test_capacity_reserves_future_delivery_and_cancellation_space(self):
        # Find the largest admitted payload under a deliberately small document
        # limit. A queue admitted at that boundary must remain operable.
        with patch.object(codec, "MAX_BYTES", 2048):
            low, high = 0, 2048
            while low < high:
                middle = (low + high + 1) // 2
                candidate = self.queue()
                try:
                    candidate.schedule(self.item(payload="x" * middle))
                except ContractError as error:
                    self.assertEqual(error.code, "json_size")
                    high = middle - 1
                else:
                    low = middle
            queue = self.queue()
            queue.schedule(self.item(payload="x" * low))
            original = queue.export_state()
            cancelled = EventQueue.from_state(original)
            cancelled.cancel(ident("a"))
            cancelled.commit(cancelled.preview_until(self.clock.instant(INT64_MAX), 1))
            self.assertEqual(EventQueue.from_state(cancelled.export_state()).now.ticks, INT64_MAX)
            delivered = EventQueue.from_state(original)
            delivered.commit(delivered.preview_until(self.clock.instant(INT64_MAX), 1))
            self.assertEqual(EventQueue.from_state(delivered.export_state()).query(ident("a")).status, "delivered")

    def test_import_checks_the_limit_at_past_instants_too(self):
        queue = self.queue(instant_limit=2)
        queue.schedule(self.item("a", 1))
        queue.schedule(self.item("b", 1))
        queue.commit(queue.preview_until(self.clock.instant(5), 10))
        state = queue.export_state()
        self.assertEqual(state["delivered_at_tick"], "0")
        state["instant_limit"] = "1"
        self.assert_code("invalid_state", EventQueue.from_state, state)

    def test_import_rejects_advanced_time_with_initial_revision(self):
        state = self.queue().export_state()
        state["now"]["ticks"] = "1"
        self.assert_code("invalid_state", EventQueue.from_state, state)

    def test_schema_version_is_a_small_integer_not_a_boolean(self):
        queue = self.queue()
        state = queue.export_state()
        self.assertEqual((state["schema"], state["version"]), ("noyau.event_queue", 1))
        for version in (True, "1", 1.0, 2):
            with self.subTest(version=version), self.assertRaises(ContractError):
                EventQueue.from_state({**state, "version": version})

    def test_import_rejects_inconsistent_temporal_state(self):
        queue = self.queue()
        queue.schedule(self.item("a", 1, 2))
        queue.schedule(self.item("b", 2))
        queue.commit(queue.preview_until(self.clock.instant(1), 1))
        original = queue.export_state()

        def altered(path, value):
            state = codec.loads(codec.dumps(original))
            part = state
            for key in path[:-1]:
                part = part[key]
            part[path[-1]] = value
            return state

        invalid = [
            altered(["version"], "2"),
            altered(["next_rank"], "9"),
            altered(["revision"], "0"),
            altered(["records", 1, "rank"], "0"),
            altered(["records", 1, "item", "id"], ident("a").to_wire()),
            altered(["records", 1, "item", "at", "ticks"], "0"),
            altered(["records", 1, "status"], "delivered"),
            altered(["phase"], "0"),
            altered(["cursor_rank"], "-1"),
            altered(["delivered_at_tick"], "0"),
            altered(["now", "clock_id"], ident("other").to_wire()),
            altered(["now", "ticks"], "00"),
        ]
        for index, state in enumerate(invalid):
            with self.subTest(index=index), self.assertRaises(ContractError):
                EventQueue.from_state(state)
        self.assertEqual(queue.export_state(), original)

    def test_limits_and_past_targets_reject_without_mutation(self):
        queue = self.queue()
        queue.commit(queue.preview_until(self.clock.instant(5), 1))
        before = queue.export_state()
        self.assert_code("past_target", queue.preview_until, self.clock.instant(4), 1)
        for limit in (0, -1, True, 1.0, 1_000_001):
            with self.subTest(limit=limit), self.assertRaises(ContractError):
                queue.preview_until(self.clock.instant(6), limit)
        self.assertEqual(queue.export_state(), before)


if __name__ == "__main__":
    unittest.main()
