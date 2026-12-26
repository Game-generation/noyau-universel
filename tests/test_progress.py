"""Pure progress views and reactive scheduling across phase boundaries."""

from dataclasses import FrozenInstanceError, fields
import unittest
from unittest.mock import patch

from noyau.commands import Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.delivery import DeliveryOutcome, ScheduledCommands
from noyau.temporal import (Clock, DeliveryBatch, Duration, EventQueue, Instant,
                            ScheduledItem, ScheduledRecord)


def ident(value):
    return StableId("progress-test", value)


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"))
        self.origin = Origin("initial", ident("source"), ident("config"))
        self.calls = []

        def transition(state, command):
            self.calls.append(command.id.value)
            if command.payload == "refuse":
                return Reject("test_refusal")
            return Accept(state + 1, None)

        def validate(state):
            if type(state) is not int or state < 0:
                raise ContractError("invalid_counter", "Expected a nonnegative integer")

        self.model = OwnerModel(ident("model"), 1,
                                (Capability(ident("add"), 1, transition),), validate)

    def flow(self, *, instant_limit=1024, max_receipts=1024):
        return ScheduledCommands(ident("flow"),
                                 EventQueue(ident("queue"), self.clock, instant_limit=instant_limit),
                                 CommandOwner(ident("owner"), self.model, 0, self.origin,
                                              max_receipts=max_receipts))

    def command(self, name, revision, payload=None):
        return Command(ident(name), ident("owner"), ident("add"), 1, revision,
                       payload, Origin("input", ident("source"), ident(name)))

    def assert_code(self, code, action, *args):
        with self.assertRaises(ContractError) as caught:
            action(*args)
        self.assertEqual(caught.exception.code, code)

    def acknowledge_next(self, flow, tick=5):
        outcome = flow.process_next(self.clock.instant(tick))
        flow.acknowledge(outcome.command_id)
        return outcome

    def test_empty_and_target_validation_are_pure(self):
        flow = self.flow()
        view = flow.query_progress()
        self.assertEqual(view, {
            "status": "empty", "blocker": None, "next": None,
            "pending_command_id": None, "queue_revision": 0,
            "owner_revision": 0, "acknowledged_until": self.clock.instant(0),
        })
        flow.advance_to(self.clock.instant(2))
        before = flow.export_state()
        self.assert_code("past_target", flow.query_progress, self.clock.instant(1))
        other = Clock(ident("other"), ident("epoch"))
        self.assert_code("clock_mismatch", flow.query_progress, other.instant(3))
        self.assert_code("invalid_time", flow.query_progress, 3)
        self.assertEqual(flow.export_state(), before)
        self.assertFalse(self.calls)

    def test_reads_do_not_export_history_copy_state_or_run_callbacks(self):
        flow = self.flow()
        flow.schedule(self.command("a", 0), self.clock.instant(5), 2)
        self.acknowledge_next(flow)
        flow.schedule(self.command("b", 1), self.clock.instant(7), 3)
        before = flow.export_state()
        with (patch.object(EventQueue, "export_state", side_effect=AssertionError("No history export")),
              patch.object(CommandOwner, "export_state", side_effect=AssertionError("No receipt export")),
              patch.object(CommandOwner, "query", side_effect=AssertionError("No state copy")),
              patch.object(ScheduledRecord, "to_wire", side_effect=AssertionError("No record encoding")),
              patch.object(AcceptedReceipt, "to_wire", side_effect=AssertionError("No receipt encoding"))):
            view = flow.query_progress(self.clock.instant(10))
            self.assertEqual(view["status"], "ready")
            self.assertEqual(view["next"], {"command_id": ident("b"), "at": self.clock.instant(7),
                                           "phase": 3, "rank": 1})
            self.assertEqual(view["owner_revision"], 1)
            self.assertEqual(view["queue_revision"], 3)
            with self.assertRaises(FrozenInstanceError):
                view["next"]["at"].ticks = 100
            view["next"].clear()
            view.clear()
            self.assertEqual(flow.query_progress()["next"]["command_id"], ident("b"))
        self.assertEqual(self.calls, ["a"])
        self.assertEqual(flow.export_state(), before)

    def test_target_gate_precedes_command_revision_diagnostic(self):
        flow = self.flow()
        flow.schedule(self.command("future", 8), self.clock.instant(7))
        early = flow.query_progress(self.clock.instant(3))
        self.assertEqual((early["status"], early["blocker"]), ("not_due", None))
        due = flow.query_progress(self.clock.instant(7))
        self.assertEqual((due["status"], due["blocker"]), ("blocked", "stale_revision"))
        self.assertEqual(flow.query_progress()["blocker"], "stale_revision")
        self.assertFalse(self.calls)

    def test_pending_acknowledgement_and_its_instant_are_visible(self):
        flow = self.flow()
        flow.schedule(self.command("a", 0), self.clock.instant(5))
        flow.process_next(self.clock.instant(5))
        before = flow.export_state()
        view = flow.query_progress()
        self.assertEqual((view["status"], view["blocker"]),
                         ("awaiting_acknowledgement", "pending_acknowledgement"))
        self.assertEqual(view["pending_command_id"], ident("a"))
        self.assertEqual(view["next"]["command_id"], ident("a"))
        self.assertEqual((view["owner_revision"], view["acknowledged_until"].ticks), (1, 0))
        early = flow.query_progress(self.clock.instant(3))
        self.assertEqual((early["status"], early["blocker"]), ("blocked", "pending_after_target"))
        self.assertEqual(flow.export_state(), before)
        self.assertEqual(self.calls, ["a"])

    def test_same_phase_can_receive_a_later_rank_after_acknowledgement(self):
        flow = self.flow()
        at = self.clock.instant(5)
        flow.schedule(self.command("a", 0), at)
        self.acknowledge_next(flow)
        old_state = flow.query_state()
        self.assertEqual(flow.query_progress()["status"], "empty")
        self.assertEqual(flow.schedule(self.command("b", 1), at), 1)
        self.assertEqual(flow.query_state(), old_state)
        view = flow.query_progress()
        self.assertEqual(view["status"], "ready")
        self.assertEqual(view["next"], {"command_id": ident("b"), "at": at, "phase": 0, "rank": 1})
        self.assert_code("pending_delivery", flow.advance_to, at)
        self.acknowledge_next(flow)
        self.assertEqual(self.calls, ["a", "b"])

    def test_reactive_phase_one_is_admitted_before_preplanned_phase_two(self):
        flow = self.flow()
        at = self.clock.instant(5)
        # B is submitted first but belongs after the consequence of A.
        flow.schedule(self.command("b", 2), at, 2)
        flow.schedule(self.command("a", 0), at, 0)
        first = flow.query_progress()["next"]
        self.assertEqual((first["command_id"], first["phase"], first["rank"]), (ident("a"), 0, 1))
        self.acknowledge_next(flow)
        flow.schedule(self.command("c", 1), at, 1)
        consequence = flow.query_progress()["next"]
        self.assertEqual((consequence["command_id"], consequence["phase"], consequence["rank"]),
                         (ident("c"), 1, 2))
        self.acknowledge_next(flow)
        self.assertEqual(flow.query_progress()["next"]["command_id"], ident("b"))
        self.acknowledge_next(flow)
        self.assertEqual(self.calls, ["a", "c", "b"])
        self.assertEqual(flow.query_state()["state"], 3)
        self.assertEqual(flow.query_progress()["status"], "empty")

    def test_current_instant_limit_precedes_stale_revision_and_resets_later(self):
        flow = self.flow(instant_limit=1)
        at = self.clock.instant(5)
        flow.schedule(self.command("a", 0), at)
        flow.schedule(self.command("b", 0), at)
        self.acknowledge_next(flow)
        view = flow.query_progress()
        self.assertEqual((view["status"], view["blocker"]), ("blocked", "instant_limit"))
        self.assert_code("instant_limit", flow.process_next, at)
        flow.cancel(ident("b"))
        flow.schedule(self.command("c", 1), self.clock.instant(6))
        self.assertEqual(flow.query_progress()["status"], "ready")
        self.acknowledge_next(flow, 6)
        self.assertEqual(self.calls, ["a", "c"])

    def test_receipt_capacity_is_a_protocol_blocker_before_domain_refusal(self):
        flow = self.flow(max_receipts=1)
        flow.schedule(self.command("a", 0), self.clock.instant(5))
        flow.schedule(self.command("b", 1, "refuse"), self.clock.instant(6))
        self.acknowledge_next(flow)
        view = flow.query_progress()
        self.assertEqual((view["status"], view["blocker"]), ("blocked", "capacity_exceeded"))
        self.assert_code("capacity_exceeded", flow.process_next, self.clock.instant(6))
        self.assertEqual(self.calls, ["a"])

    def test_exhausted_queue_revision_prevents_the_eventual_acknowledgement(self):
        flow = self.flow()
        flow.advance_to(self.clock.instant(INT64_MAX - 1))
        flow.schedule(self.command("a", 0), self.clock.instant(INT64_MAX))
        wire = flow.export_state()
        # Compatible with MAX-1 unit advances then one admission. This is a
        # synthesized boundary checkpoint, not a replay of MAX-1 operations.
        wire["queue"]["revision"] = str(INT64_MAX)
        restored = ScheduledCommands.from_state(wire, self.model)
        before = restored.export_state()
        view = restored.query_progress()
        self.assertEqual((view["status"], view["blocker"]), ("blocked", "integer_range"))
        self.assertFalse(self.calls)
        self.assertEqual(restored.query_progress(self.clock.instant(INT64_MAX - 1))["status"], "not_due")
        self.assert_code("integer_range", restored.process_next, self.clock.instant(INT64_MAX))
        self.assertEqual(restored.export_state(), before)

    def test_instant_subclasses_cannot_enter_scheduling_or_inspection(self):
        class LocalInstant(Instant):
            pass

        flow = self.flow()
        local = LocalInstant(self.clock.id, 5)
        exact = Instant.from_wire(local.to_wire())
        self.assertEqual(local.to_wire(), exact.to_wire())
        self.assertNotEqual(local, exact)
        before = flow.export_state()
        for action, args in (
            (flow.schedule, (self.command("a", 0), local)),
            (flow.process_next, (local,)),
            (flow.advance_to, (local,)),
            (flow.query_progress, (local,)),
        ):
            with self.subTest(method=action.__name__):
                self.assert_code("invalid_time", action, *args)
                self.assertEqual(flow.export_state(), before)
        self.assert_code("clock_mismatch", exact.compare, local)
        self.assert_code("clock_mismatch", local.compare, exact)
        self.assert_code("invalid_time", DeliveryOutcome, ident("a"), local, Reject("no"), 0, False)
        flow.schedule(self.command("a", 0), exact)
        restored = ScheduledCommands.from_state(flow.export_state(), self.model)
        self.assertEqual(flow.query_progress(), restored.query_progress())

    def test_nested_temporal_values_reject_unrepresented_type_distinctions(self):
        class LocalClock(Clock):
            pass

        class LocalDuration(Duration):
            pass

        class LocalOrigin(Origin):
            pass

        class LocalItem(ScheduledItem):
            pass

        at = self.clock.instant(2)
        local_clock = LocalClock(self.clock.id, self.clock.epoch)
        self.assert_code("invalid_clock", EventQueue, ident("queue"), local_clock)
        local_duration = LocalDuration(self.clock.id, 1)
        self.assert_code("invalid_duration", self.clock.seconds, local_duration)
        self.assert_code("invalid_time", self.clock.add, at, local_duration)
        local_origin = LocalOrigin("input", ident("source"), ident("cause"))
        self.assert_code("invalid_origin", ScheduledItem, ident("a"), at, 0,
                         ident("owner"), ident("kind"), None, local_origin)
        local_item = LocalItem(ident("a"), at, 0, ident("owner"), ident("kind"), None, self.origin)
        queue = EventQueue(ident("queue"), self.clock)
        before = queue.export_state()
        self.assert_code("invalid_item", queue.schedule, local_item)
        self.assert_code("invalid_item", ScheduledRecord, local_item, 0, "pending")
        self.assertEqual(queue.export_state(), before)

    def test_batch_and_record_subclasses_are_not_accepted_as_queue_proposals(self):
        class LocalBatch(DeliveryBatch):
            pass

        class LocalRecord(ScheduledRecord):
            pass

        queue = EventQueue(ident("queue"), self.clock)
        item = ScheduledItem(ident("a"), self.clock.instant(2), 0,
                             ident("owner"), ident("kind"), None, self.origin)
        queue.schedule(item)
        batch = queue.preview_until(self.clock.instant(2), 1)
        data = {field.name: getattr(batch, field.name) for field in fields(batch)}
        local_batch = LocalBatch(**data)
        before = queue.export_state()
        self.assert_code("invalid_batch", queue.commit, local_batch)
        self.assertEqual(queue.export_state(), before)
        record = batch.records[0]
        data["records"] = (LocalRecord(record.item, record.rank, record.status),)
        self.assert_code("invalid_batch", lambda: DeliveryBatch(**data))
        queue.commit(batch)
        self.assertEqual(queue.query(ident("a")).status, "delivered")

    def test_ready_does_not_predict_domain_acceptance(self):
        flow = self.flow()
        flow.schedule(self.command("a", 0, "refuse"), self.clock.instant(5))
        self.assertEqual(flow.query_progress()["status"], "ready")
        self.assertFalse(self.calls)
        outcome = flow.process_next(self.clock.instant(5))
        self.assertEqual(outcome.result, Reject("test_refusal"))
        self.assertEqual(self.calls, ["a"])


if __name__ == "__main__":
    unittest.main()
