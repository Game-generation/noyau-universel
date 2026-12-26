"""Necessary revision bounds for complete histories, including real paths."""

import unittest

from noyau import codec
from noyau.commands import Accept, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue, ScheduledItem


def ident(value):
    return StableId("revision-test", value)


class RevisionBoundsTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"))
        self.origin = Origin("initial", ident("source"), ident("config"))

        def transition(state, command):
            return Reject("negative") if command.payload < 0 else Accept(state + 1, None)

        def validate(state):
            if type(state) is not int or state < 0:
                raise ContractError("invalid_counter", "Expected a nonnegative integer")

        self.model = OwnerModel(ident("model"), 1,
                                (Capability(ident("add"), 1, transition),), validate)

    def queue(self):
        return EventQueue(ident("queue"), self.clock)

    def flow(self):
        return ScheduledCommands(ident("flow"), self.queue(),
                                 CommandOwner(ident("owner"), self.model, 0, self.origin))

    def item(self, name, tick):
        return ScheduledItem(ident(name), self.clock.instant(tick), 0,
                             ident("owner"), ident("kind"), None, self.origin)

    def command(self, name, revision, payload=1):
        return Command(ident(name), ident("owner"), ident("add"), 1, revision,
                       payload, Origin("input", ident("source"), ident(name)))

    def assert_invalid(self, action, *args):
        with self.assertRaises(ContractError) as caught:
            action(*args)
        self.assertEqual(caught.exception.code, "invalid_state")

    def assert_queue_roundtrip(self, queue):
        wire = codec.loads(codec.dumps(queue.export_state()))
        self.assertEqual(EventQueue.from_state(wire).export_state(), wire)

    def assert_flow_roundtrip(self, flow):
        wire = codec.loads(codec.dumps(flow.export_state()))
        self.assertEqual(ScheduledCommands.from_state(wire, self.model).export_state(), wire)

    def test_empty_tick_zero_has_no_possible_revision(self):
        queue, flow = self.queue(), self.flow()
        self.assert_queue_roundtrip(queue)
        self.assert_flow_roundtrip(flow)
        for revision in (1, INT64_MAX):
            with self.subTest(revision=revision):
                queue_wire, flow_wire = queue.export_state(), flow.export_state()
                queue_wire["revision"] = flow_wire["queue"]["revision"] = str(revision)
                self.assert_invalid(EventQueue.from_state, queue_wire)
                self.assert_invalid(ScheduledCommands.from_state, flow_wire, self.model)

    def test_batch_commit_and_cancellation_have_valid_distinct_revision_costs(self):
        queue = self.queue()
        for name, tick in (("a", 0), ("b", 3), ("c", 3), ("d", 5)):
            queue.schedule(self.item(name, tick))
        queue.cancel(ident("c"))
        queue.commit(queue.preview_until(self.clock.instant(5), 10))
        self.assertEqual(queue.revision, 6)  # Four admissions, cancellation, one batch.
        self.assert_queue_roundtrip(queue)
        wire = queue.export_state()
        wire["revision"] = "5"
        self.assert_invalid(EventQueue.from_state, wire)
        wire["revision"] = "14"  # N + C + D + T = 4 + 1 + 3 + 5 = 13.
        self.assert_invalid(EventQueue.from_state, wire)

    def test_individual_acknowledgements_require_more_than_one_batch(self):
        flow = self.flow()
        for index, name in enumerate(("a", "b")):
            flow.schedule(self.command(name, index), self.clock.instant(5))
        for name in ("a", "b"):
            outcome = flow.process_next(self.clock.instant(5))
            self.assertEqual(outcome.command_id, ident(name))
            self.assert_flow_roundtrip(flow)  # In-flight processing is not a delivery.
            flow.acknowledge(outcome.command_id)
            self.assert_flow_roundtrip(flow)
        wire = flow.export_state()
        self.assertEqual(wire["queue"]["revision"], "4")
        wire["queue"]["revision"] = "3"
        self.assertEqual(EventQueue.from_state(wire["queue"]).revision, 3)
        self.assert_invalid(ScheduledCommands.from_state, wire, self.model)

    def test_empty_advances_at_minimum_and_maximum_cost_are_both_valid(self):
        jump, steps = self.flow(), self.flow()
        jump.advance_to(self.clock.instant(7))
        for tick in range(1, 8):
            steps.advance_to(self.clock.instant(tick))
        self.assertEqual(jump.export_state()["queue"]["revision"], "1")
        self.assertEqual(steps.export_state()["queue"]["revision"], "7")
        for flow in (jump, steps):
            self.assert_flow_roundtrip(flow)
            before = flow.export_state()
            flow.advance_to(self.clock.instant(7))
            self.assertEqual(flow.export_state(), before)  # Equal target is a no-op.
            altered = flow.export_state()
            altered["queue"]["revision"] = "8"
            self.assert_invalid(ScheduledCommands.from_state, altered, self.model)

    def test_refusals_and_cancellations_at_zero_count_without_owner_acceptance(self):
        flow = self.flow()
        at = self.clock.instant(0)
        flow.schedule(self.command("refusal", 0, -1), at)
        flow.schedule(self.command("cancelled", 0), at)
        self.assertEqual(flow.cancel(ident("cancelled")), "cancelled")
        outcome = flow.process_next(at)
        self.assertEqual(outcome.owner_revision, 0)
        self.assertEqual(flow.export_state()["queue"]["revision"], "3")
        self.assert_flow_roundtrip(flow)
        flow.acknowledge(outcome.command_id)
        self.assertEqual(flow.export_state()["queue"]["revision"], "4")
        self.assert_flow_roundtrip(flow)
        before = flow.export_state()
        flow.cancel(ident("cancelled"))
        flow.acknowledge(outcome.command_id)
        self.assertEqual(flow.export_state(), before)
        for revision in (3, 5):
            wire = flow.export_state()
            wire["queue"]["revision"] = str(revision)
            self.assert_invalid(ScheduledCommands.from_state, wire, self.model)

    def test_upper_bound_arithmetic_does_not_overflow_at_maximum_tick(self):
        queue = self.queue()
        queue.schedule(self.item("a", 0))
        queue.commit(queue.preview_until(self.clock.instant(INT64_MAX), 1))
        self.assertEqual(queue.revision, 2)
        self.assert_queue_roundtrip(queue)
        # Necessary bounds are not a full replay proof. A huge count can be
        # compatible with many unit advances even though we do not run them.
        wire = queue.export_state()
        wire["revision"] = str(INT64_MAX)
        self.assertEqual(EventQueue.from_state(wire).revision, INT64_MAX)


if __name__ == "__main__":
    unittest.main()
