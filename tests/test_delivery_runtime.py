"""Runtime composition keeps immutable history and atomic cached candidates."""

from contextlib import ExitStack, contextmanager
import unittest
from unittest.mock import patch

from noyau import codec, delivery
from noyau.commands import Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue, ScheduledItem, ScheduledRecord


def ident(value):
    return StableId("delivery-runtime", value)


def validate(state):
    if type(state) is not dict or set(state) != {"count"} or type(state["count"]) is not int:
        raise ContractError("invalid_count", "Expected one integer count")


@contextmanager
def forbid_serialization():
    with ExitStack() as stack:
        for owner, method in ((codec, "loads"), (codec, "dumps"),
                              (Command, "to_wire"), (Command, "from_wire"),
                              (AcceptedReceipt, "to_wire"), (ScheduledRecord, "to_wire"),
                              (EventQueue, "export_state"), (CommandOwner, "export_state")):
            stack.enter_context(patch.object(owner, method,
                                             side_effect=AssertionError("Read converted portable data")))
        yield


class DeliveryRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"))
        self.origin = Origin("initial", ident("source"), ident("definition"))
        self.calls = []

        def transition(state, command):
            self.calls.append(command.id)
            payload = command.payload
            state["count"] += payload.get("delta", 1)
            if payload.get("refuse"):
                return Reject("refused", {"labels": [command.id.value]})
            return Accept(state, {"counts": [state["count"]]})

        self.model = self.make_model(transition)

    def make_model(self, transition):
        return OwnerModel(ident("model"), 1,
                          (Capability(ident("count"), 1, transition),), validate)

    def flow(self, model=None):
        queue = EventQueue(ident("queue"), self.clock)
        owner = CommandOwner(ident("owner"), model or self.model, {"count": 0}, self.origin)
        return ScheduledCommands(ident("flow"), queue, owner)

    def command(self, name, revision=0, payload=None):
        return Command(ident(name), ident("owner"), ident("count"), 1, revision,
                       {"delta": 1} if payload is None else payload,
                       Origin("input", ident("source"), ident(name)))

    def assert_cached(self, flow):
        portable = flow.export_state()
        self.assertEqual(flow._wire_snapshot(flow._committed).to_plain(), portable)
        queue = portable["queue"]
        for field in ("revision", "next_rank", "phase", "cursor_rank", "delivered_at_tick"):
            queue[field] = str(INT64_MAX)
        queue["now"]["ticks"] = str(INT64_MAX)
        for row in queue["records"]:
            row["status"] = "cancelled"
        self.assertEqual(flow._wire_snapshot(flow._committed, bound=True).to_plain(), portable)

    def assert_code(self, code, action):
        with self.assertRaises(ContractError) as caught:
            action()
        self.assertEqual(caught.exception.code, code)

    def test_stable_cycle_never_converts_retained_items_commands_or_receipts(self):
        flow = self.flow()
        revision = 0
        for index in range(12):
            name, tick = f"old-{index}", self.clock.instant(index + 1)
            command = self.command(name, revision, {"delta": 1, "refuse": index % 3 == 1})
            flow.schedule(command, tick)
            if index % 3 == 2:
                flow.cancel(command.id)
            else:
                outcome = flow.process_next(tick)
                revision = outcome.owner_revision
                flow.acknowledge(command.id)
        flow.schedule(self.command("old-pending", revision), self.clock.instant(20))
        old_state, old_wire = flow._committed, flow.export_state()
        old_calls = tuple(self.calls)
        fresh = self.command("fresh", revision)
        allowed = fresh.id
        conversions = []

        def only_new(method, identity):
            def convert(value):
                key = identity(value)
                if key != allowed:
                    raise AssertionError("Retained historical value was converted")
                conversions.append((method.__name__, key))
                return method(value)
            return convert

        command_from_wire = Command.from_wire

        def decode_new(value):
            if value["id"] != allowed.to_wire():
                raise AssertionError("Retained command was decoded")
            return command_from_wire(value)

        with ExitStack() as stack:
            for owner, method, replacement in (
                (Command, "to_wire", only_new(Command.to_wire, lambda row: row.id)),
                (ScheduledItem, "to_wire", only_new(ScheduledItem.to_wire, lambda row: row.id)),
                (AcceptedReceipt, "to_wire", only_new(AcceptedReceipt.to_wire, lambda row: row.command.id)),
            ):
                stack.enter_context(patch.object(owner, method, replacement))
            stack.enter_context(patch.object(Command, "from_wire", side_effect=decode_new))
            for owner, method in ((ScheduledRecord, "to_wire"), (AcceptedReceipt, "from_wire"),
                                  (ScheduledItem, "from_wire"), (Reject, "to_wire"),
                                  (EventQueue, "export_state"), (EventQueue, "from_state"),
                                  (CommandOwner, "export_state"), (CommandOwner, "from_state")):
                stack.enter_context(patch.object(owner, method,
                                                 side_effect=AssertionError("Historical conversion")))
            flow.schedule(fresh, self.clock.instant(30))
            self.assertEqual(flow.cancel(ident("old-pending")), "cancelled")
            self.assertEqual(flow.query_progress()["status"], "ready")
            pending = flow.process_next(self.clock.instant(30))
            self.assertEqual(flow.process_next(self.clock.instant(40)), pending)
            self.assertTrue(flow.acknowledge(fresh.id).acknowledged)
            flow.advance_to(self.clock.instant(40))
            self.assertEqual(flow.query_progress()["status"], "empty")

        self.assertTrue(conversions)
        self.assertEqual(tuple(self.calls), old_calls + (fresh.id,))
        self.assertEqual(flow.query_state()["owner_revision"], revision + 1)
        self.assertEqual(flow._wire_snapshot(old_state).to_plain(), old_wire)
        self.assert_cached(flow)

    def test_cached_documents_follow_ordered_outcomes_and_import(self):
        flow = self.flow()
        self.assert_cached(flow)
        rows = (("c", 5, 2, 1, {"delta": 2}),
                ("a", 3, 1, 0, {"delta": 1}),
                ("b", 3, 2, 1, {"delta": 100, "refuse": True}),
                ("cancel", 1, 0, 0, {"delta": 9}))
        for name, tick, phase, revision, payload in rows:
            flow.schedule(self.command(name, revision, payload), self.clock.instant(tick), phase)
            self.assert_cached(flow)
        flow.cancel(ident("cancel"))
        flow.advance_to(self.clock.instant(2))
        self.assert_cached(flow)
        for name, count in (("a", 1), ("b", 1), ("c", 3)):
            outcome = flow.process_next(self.clock.instant(9))
            self.assertEqual(outcome.command_id, ident(name))
            self.assertEqual(flow.query_state()["state"], {"count": count})
            self.assert_cached(flow)
            restored = ScheduledCommands.from_state(flow.export_state(), self.model)
            self.assert_cached(restored)
            self.assertEqual(restored.process_next(self.clock.instant(9)), outcome)
            flow.acknowledge(ident(name))
            self.assert_cached(flow)
        flow.advance_to(self.clock.instant(100))
        plain = flow._wire_snapshot(flow._committed).to_plain()
        plain["owner"]["state"]["count"] = -100
        plain["queue"]["records"].clear()
        self.assert_cached(flow)
        self.assertEqual(self.calls, [ident(name) for name in ("a", "b", "c")])

    def test_imported_branches_and_old_commits_remain_independent(self):
        source = self.flow()
        source.schedule(self.command("a"), self.clock.instant(1))
        source.schedule(self.command("b", 1, {"delta": 2}), self.clock.instant(2))
        pending = source.process_next(self.clock.instant(2))
        frozen = source.export_state()
        left = ScheduledCommands.from_state(frozen, self.model)
        right = ScheduledCommands.from_state(frozen, self.model)
        source_before = source.export_state()
        frozen["owner"]["state"]["count"] = -99
        frozen["queue"]["records"][0]["item"]["payload"]["payload"]["delta"] = 999

        left.acknowledge(ident("a"))
        left.cancel(ident("b"))
        left.advance_to(self.clock.instant(5))
        left.schedule(self.command("left", 1, {"delta": 7}), self.clock.instant(6))
        left.process_next(self.clock.instant(6))
        left_result = left.acknowledge(ident("left"))
        left_before = left.export_state()
        self.assertEqual(right.process_next(self.clock.instant(2)), pending)
        right.acknowledge(ident("a"))
        right.process_next(self.clock.instant(2))
        right.acknowledge(ident("b"))
        right.schedule(self.command("right", 2, {"delta": 4}), self.clock.instant(4))
        right.process_next(self.clock.instant(4))
        right.acknowledge(ident("right"))
        left.query_state()["state"]["count"] = 123
        left_result.result.result["counts"].append(123)

        self.assertEqual(source.export_state(), source_before)
        self.assertEqual(left.export_state(), left_before)
        self.assertEqual(left.query_state()["state"], {"count": 8})
        self.assertEqual(right.query_state()["state"], {"count": 7})
        self.assertIsNone(left.query_delivery(ident("right")))
        self.assertIsNone(right.query_delivery(ident("left")))
        self.assertEqual(self.calls, [ident(name) for name in ("a", "left", "b", "right")])
        for flow in (source, left, right):
            self.assert_cached(flow)

    def test_new_refusal_reuses_history_and_discards_speculative_state(self):
        flow = self.flow()
        for name, tick in (("old", 1), ("new", 2)):
            flow.schedule(self.command(name, payload={"delta": 100, "refuse": True}),
                          self.clock.instant(tick))
        flow.process_next(self.clock.instant(1))
        flow.acknowledge(ident("old"))
        before_state, before_wire = flow._committed, flow.export_state()
        original = delivery._Refusal.to_wire

        def encode_new(row):
            self.assertEqual(row.command_id, ident("new"))
            return original(row)

        with (patch.object(delivery._Refusal, "to_wire", encode_new),
              patch.object(Command, "from_wire", side_effect=AssertionError("No command import")),
              patch.object(Command, "to_wire", side_effect=AssertionError("No command export"))):
            outcome = flow.process_next(self.clock.instant(2))
            self.assertEqual(flow.process_next(self.clock.instant(3)), outcome)
            flow.acknowledge(ident("new"))
        outcome.result.details["labels"].append("outside")
        self.assertEqual(flow.query_delivery(ident("new")).result.details, {"labels": ["new"]})
        self.assertEqual(flow.query_state()["state"], {"count": 0})
        self.assertEqual(flow.query_state()["owner_revision"], 0)
        self.assertEqual(flow._wire_snapshot(before_state).to_plain(), before_wire)
        self.assertEqual([row["command_id"]["value"] for row in flow.export_state()["refusals"]],
                         ["old", "new"])
        self.assert_cached(flow)

    def test_fixed_profile_outcome_budget_failure_keeps_every_cache_atomic(self):
        for refuse in (False, True):
            with self.subTest(refuse=refuse):
                def transition(state, command):
                    state["count"] += 1
                    details = {"blob": "é" * 900}
                    return Reject("refused", details) if refuse else Accept(state, details)

                model = self.make_model(transition)
                command = self.command("large")
                probe = self.flow(model)
                probe.schedule(command, self.clock.instant(5))
                probe.process_next(self.clock.instant(5))
                pending = probe.export_state()
                budget = len(codec.dumps(pending).encode("utf-8")) - 1
                with patch.object(codec, "MAX_BYTES", budget):
                    # Each component fits by itself; the whole checkpoint is
                    # what must reject this speculative outcome atomically.
                    EventQueue.from_state(pending["queue"])
                    CommandOwner.from_state(pending["owner"], model)
                    flow = self.flow(model)
                    flow.schedule(command, self.clock.instant(5))
                    committed, before = flow._committed, flow.export_state()
                    for _ in range(2):
                        self.assert_code("json_size", lambda: flow.process_next(self.clock.instant(5)))
                        self.assertIs(flow._committed, committed)
                        self.assertEqual(flow.export_state(), before)
                        self.assertIsNone(flow.pending_outcome())
                        self.assertIsNone(flow.query_delivery(command.id))
                        self.assertEqual(flow.query_progress()["status"], "ready")
                        self.assert_cached(flow)
                    self.assertEqual(flow.cancel(command.id), "cancelled")
                    flow.advance_to(self.clock.instant(10))
                    self.assertEqual(flow.query_state()["state"], {"count": 0})
                    self.assert_cached(flow)

    def test_fixed_profile_admission_failure_preserves_retained_components(self):
        with patch.object(codec, "MAX_BYTES", 5000):
            flow = self.flow()
            admitted = []
            for index in range(20):
                command = self.command(f"entry-{index}")
                committed, before = flow._committed, flow.export_state()
                try:
                    flow.schedule(command, self.clock.instant(index + 1))
                except ContractError as error:
                    self.assertEqual(error.code, "json_size")
                    self.assertIs(flow._committed, committed)
                    self.assertEqual(flow.export_state(), before)
                    self.assert_cached(flow)
                    break
                admitted.append(command.id)
            else:
                self.fail("A fixed complete-document budget must stop admission")
            self.assertTrue(admitted)
            for command_id in admitted:
                self.assertEqual(flow.cancel(command_id), "cancelled")
            flow.advance_to(self.clock.instant(30))
            self.assert_cached(flow)

    def test_progress_reads_use_no_codec_or_portable_conversion(self):
        flow = self.flow()
        flow.schedule(self.command("accepted"), self.clock.instant(1))
        flow.schedule(self.command("refused", 1, {"refuse": True}), self.clock.instant(2))
        flow.schedule(self.command("next", 1), self.clock.instant(5))
        for name in ("accepted", "refused"):
            flow.process_next(self.clock.instant(2))
            flow.acknowledge(ident(name))
        before, calls = flow.export_state(), tuple(self.calls)
        with forbid_serialization():
            self.assertEqual(flow.query_progress()["status"], "ready")
            self.assertEqual(flow.query_progress(self.clock.instant(4))["status"], "not_due")
            self.assertEqual(flow.query_progress(self.clock.instant(5))["next"]["command_id"], ident("next"))
            self.assertTrue(flow.query_delivery(ident("accepted")).acknowledged)
            self.assertIsInstance(flow.query_delivery(ident("refused")).result, Reject)
        self.assertEqual(flow.export_state(), before)
        self.assertEqual(tuple(self.calls), calls)
        flow.process_next(self.clock.instant(5))
        with forbid_serialization():
            self.assertEqual(flow.query_progress()["status"], "awaiting_acknowledgement")
            self.assertEqual(flow.query_progress(self.clock.instant(4))["blocker"], "pending_after_target")
        flow.acknowledge(ident("next"))
        with forbid_serialization():
            self.assertEqual(flow.query_progress()["status"], "empty")
        self.assert_cached(flow)


if __name__ == "__main__":
    unittest.main()
