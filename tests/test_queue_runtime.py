"""Runtime queue copies preserve the portable reference's observable contract."""

from contextlib import ExitStack
import unittest
from unittest.mock import patch

from noyau import codec, contracts, temporal
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.temporal import Clock, EventQueue, ScheduledItem, ScheduledRecord
from tests.reference_c01d import codec as old_codec
from tests.reference_c01d import contracts as old_contracts
from tests.reference_c01d import temporal as old_temporal


def ident(value):
    return StableId("queue-runtime", value)


def result(action):
    try:
        return ("ok", action())
    except ValueError as error:
        return ("error", getattr(error, "code", type(error).__name__))


def fixture(temporal, contracts):
    def key(value):
        return contracts.StableId("queue-runtime", value)

    clock = temporal.Clock(key("clock"), key("epoch"))
    origin = contracts.Origin("input", key("source"), key("cause"))
    queue = temporal.EventQueue(key("queue"), clock)

    def item(name, tick=1, payload=None):
        return temporal.ScheduledItem(key(name), clock.instant(tick), 0,
                                      key("owner"), key("kind"), payload, origin)

    return queue, item


class QueueRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"))
        self.origin = Origin("input", ident("source"), ident("cause"))

    def item(self, name, tick=1, payload=None):
        return ScheduledItem(ident(name), self.clock.instant(tick), 0,
                             ident("owner"), ident("kind"), payload, self.origin)

    def queue(self):
        return EventQueue(ident("queue"), self.clock)

    def assert_cached_state(self, queue):
        portable = queue.export_state()
        self.assertEqual(queue._wire_snapshot().to_plain(), portable)
        # Build the capacity reservation from the public schema, not the cache.
        for field in ("revision", "next_rank", "phase", "cursor_rank", "delivered_at_tick"):
            portable[field] = str(INT64_MAX)
        portable["now"]["ticks"] = str(INT64_MAX)
        for entry in portable["records"]:
            entry["status"] = "cancelled"
        self.assertEqual(queue._wire_snapshot(bound=True).to_plain(), portable)

    def test_cached_documents_follow_mutations_and_import_without_aliases(self):
        queue = self.queue()
        self.assert_cached_state(queue)
        for name, tick in (("a", 2), ("b", 3), ("c", 8)):
            queue.schedule(self.item(name, tick, {"values": [name, "é\n\\"]}))
            self.assert_cached_state(queue)
        queue.cancel(ident("b"))
        self.assert_cached_state(queue)
        queue.commit(queue.preview_until(self.clock.instant(5), 1))
        self.assert_cached_state(queue)
        wire = queue.export_state()
        restored = EventQueue.from_state(wire)
        wire["records"][0]["item"]["payload"]["values"].append("outside")
        self.assertEqual(restored.export_state(), queue.export_state())
        self.assert_cached_state(restored)
        restored.commit(restored.preview_until(self.clock.instant(20), 8))
        self.assert_cached_state(restored)

    def test_fork_shares_values_but_divergent_writes_are_isolated(self):
        original = self.queue()
        original.schedule(self.item("a", 2, {"values": [1]}))
        original.schedule(self.item("b", 4))
        frozen = original.export_state()
        with (patch.object(EventQueue, "export_state", side_effect=AssertionError("No export")),
              patch.object(EventQueue, "from_state", side_effect=AssertionError("No import")),
              patch.object(codec, "loads", side_effect=AssertionError("No JSON parse"))):
            fork = original._fork()
            self.assertIs(fork.query(ident("a")), original.query(ident("a")))
        fork.cancel(ident("a"))
        fork.schedule(self.item("fork-only", 9))
        fork.commit(fork.preview_until(self.clock.instant(7), 8))
        self.assertEqual(original.export_state(), frozen)
        fork_frozen = fork.export_state()
        original.cancel(ident("b"))
        original.schedule(self.item("original-only", 8))
        self.assertEqual(fork.export_state(), fork_frozen)
        self.assertIsNone(fork.query(ident("original-only")))
        self.assertIsNone(original.query(ident("fork-only")))
        self.assert_cached_state(original)
        self.assert_cached_state(fork)

    def test_mutations_do_not_reencode_old_items_or_records(self):
        queue = self.queue()
        for index in range(24):
            queue.schedule(self.item(f"old-{index}", index + 1, [index, "é\n\\"]))
        queue.commit(queue.preview_until(self.clock.instant(12), 12))
        new_item = self.item("new", 30, {"small": True})
        original_to_wire = ScheduledItem.to_wire
        encoded = []

        def encode_one(item):
            if item.id != new_item.id:
                raise AssertionError("Historical item was converted")
            encoded.append(item.id)
            return original_to_wire(item)

        with (patch.object(ScheduledItem, "to_wire", encode_one),
              patch.object(ScheduledRecord, "to_wire", side_effect=AssertionError("No old record encoding"))):
            queue.schedule(new_item)
            queue.cancel(ident("old-15"))
            queue.commit(queue.preview_until(self.clock.instant(40), 30))
            queue._wire_snapshot().check()
            queue._wire_snapshot(bound=True).check()
        self.assertEqual(encoded, [new_item.id])
        self.assertEqual(queue.now.ticks, 40)
        self.assert_cached_state(queue)

    def test_failed_candidate_keeps_cached_and_portable_state_unchanged(self):
        with patch.object(codec, "MAX_BYTES", 1600):
            queue = self.queue()
            queue.schedule(self.item("kept", payload="x" * 400))
            before = queue.export_state()
            before_node = queue._wire_snapshot()
            too_large = self.item("denied", payload="é" * 600)
            with self.assertRaises(ContractError) as error:
                queue.schedule(too_large)
            self.assertEqual(error.exception.code, "json_size")
            self.assertEqual(queue.export_state(), before)
            self.assertIs(queue._wire_snapshot(), before_node)
            queue.cancel(ident("kept"))
            self.assert_cached_state(queue)

    def test_budget_admission_and_errors_match_frozen_reference(self):
        profiles = (
            {"MAX_BYTES": 1500},
            {"MAX_NODES": 140},
            {"MAX_DEPTH": 6},
            {"MAX_ITEMS": 14},
            {"MAX_STRING_BYTES": 24},
            {"MAX_BYTES": 1200, "MAX_NODES": 120},
            {"MAX_NODES": 150, "MAX_DEPTH": 6, "MAX_STRING_BYTES": 24},
        )
        payloads = (None, "é\"\n\\" * 12, {"nested": [[0, 1, 2]]},
                    list(range(15)), {"a": "x" * 100}, [False, True, None])
        for profile in profiles:
            with self.subTest(profile=profile), ExitStack() as stack:
                for module in (codec, old_codec):
                    for field, value in profile.items():
                        stack.enter_context(patch.object(module, field, value))
                current, make_current = fixture(temporal, contracts)
                reference, make_reference = fixture(old_temporal, old_contracts)
                for index, payload in enumerate(payloads):
                    name = f"entry-{index}"
                    observed = result(lambda: current.schedule(make_current(name, index + 1, payload)))
                    expected = result(lambda: reference.schedule(make_reference(name, index + 1, payload)))
                    self.assertEqual(observed, expected)
                    self.assertEqual(current.export_state(), reference.export_state())

    def test_changed_limits_keep_old_error_order_and_noop_priority(self):
        current, make_current = fixture(temporal, contracts)
        reference, make_reference = fixture(old_temporal, old_contracts)
        a = make_current("a", payload="long" * 100)
        old_a = make_reference("a", payload="long" * 100)
        current.schedule(a)
        reference.schedule(old_a)
        before = current.export_state()
        with ExitStack() as stack:
            for module in (codec, old_codec):
                for field, value in {"MAX_BYTES": 120, "MAX_NODES": 5,
                                     "MAX_STRING_BYTES": 4}.items():
                    stack.enter_context(patch.object(module, field, value))
            # Idempotent/unknown operations never start a fresh admission check.
            self.assertEqual(current.schedule(a), reference.schedule(old_a))
            self.assertEqual(current.cancel(ident("absent")), "unknown")
            expected = result(lambda: reference.cancel(old_a.id))
            self.assertEqual(result(lambda: current.cancel(a.id)), expected)
            expected_fork = result(lambda: old_temporal.EventQueue.from_state(reference.export_state()))
            self.assertEqual(result(current._fork), expected_fork)
        self.assertEqual(current.export_state(), before)
        self.assertEqual(reference.export_state(), before)
        self.assert_cached_state(current)

    def test_changed_limits_current_success_does_not_skip_fork_reservation(self):
        for operation in ("cancel", "commit"):
            with self.subTest(operation=operation):
                current, make_current = fixture(temporal, contracts)
                reference, make_reference = fixture(old_temporal, old_contracts)
                current.schedule(make_current("a"))
                reference.schedule(make_reference("a"))
                probe = old_temporal.EventQueue.from_state(reference.export_state())

                def mutate(queue):
                    if operation == "cancel":
                        return queue.cancel(queue.next_record().item.id)
                    return queue.commit(queue.preview_until(queue.clock.instant(2), 1))

                mutate(probe)
                size = len(old_codec.dumps(probe.export_state()).encode("utf-8"))
                self.assertLess(size, current._wire_snapshot(bound=True).bytes)
                with (patch.object(codec, "MAX_BYTES", size),
                      patch.object(old_codec, "MAX_BYTES", size)):
                    expected_change = result(lambda: mutate(reference))
                    self.assertEqual(expected_change[0], "ok")
                    self.assertEqual(result(lambda: mutate(current)), expected_change)
                    self.assertEqual(current.export_state(), reference.export_state())
                    expected = result(lambda: old_temporal.EventQueue.from_state(reference.export_state()))
                    self.assertEqual(expected, ("error", "json_size"))
                    self.assertEqual(result(current._fork), expected)
                self.assert_cached_state(current)

    def test_successful_profile_change_returns_to_runtime_copies(self):
        with patch.object(codec, "MAX_BYTES", 1600):
            original = self.queue()
            original.schedule(self.item("a", payload="x" * 100))
        # The unchanged state is revalidated once against the new profile.
        fork = original._fork()
        self.assertEqual(fork.export_state(), original.export_state())
        with patch.object(EventQueue, "from_state", side_effect=AssertionError("No repeated import")):
            second = fork._fork()
        second.cancel(ident("a"))
        self.assertEqual(original.query(ident("a")).status, "pending")
        self.assertEqual(fork.query(ident("a")).status, "pending")
        self.assertEqual(second.query(ident("a")).status, "cancelled")


if __name__ == "__main__":
    unittest.main()
