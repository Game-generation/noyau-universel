"""Conformance of the explicit processing/acknowledgement boundary."""

from dataclasses import FrozenInstanceError
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.commands import Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject, TransitionError
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.delivery import DeliveryOutcome, ScheduledCommands
from noyau.temporal import Clock, EventQueue, ScheduledItem


def ident(value):
    return StableId("test", value)


def validate(state):
    if (type(state) is not dict or set(state) != {"value"}
            or type(state["value"]) is not int or not 0 <= state["value"] <= 10):
        raise ContractError("invalid_value", "Test value requires an integer in [0,10]")


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"))
        self.initial = Origin("initial", ident("source"), ident("definition"))
        self.calls = []

        def transition(state, command):
            self.calls.append(command.id)
            if type(command.payload) is not int:
                return Reject("invalid_payload")
            state["value"] += command.payload
            if not 0 <= state["value"] <= 10:
                return Reject("outside_range", {"candidate": state["value"]})
            return Accept(state, {"value": state["value"]})

        self.transition = transition
        self.model = self.make_model()

    def make_model(self, transition=None, validator=validate):
        return OwnerModel(ident("model"), 1,
                          (Capability(ident("add"), 1, transition or self.transition),), validator)

    def components(self, *, model=None, max_entries=1024, instant_limit=1024, max_receipts=1024):
        queue = EventQueue(ident("queue"), self.clock, max_entries=max_entries, instant_limit=instant_limit)
        owner = CommandOwner(ident("owner"), model or self.model, {"value": 0}, self.initial,
                             max_receipts=max_receipts)
        return queue, owner

    def flow(self, **options):
        return ScheduledCommands(ident("flow"), *self.components(**options))

    def command(self, name="a", revision=0, payload=1, **overrides):
        fields = {"id": ident(name), "target": ident("owner"), "capability": ident("add"),
                  "capability_version": 1, "expected_revision": revision, "payload": payload,
                  "origin": Origin("input", ident("source"), ident(name))}
        fields.update(overrides)
        return Command(**fields)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_components_are_private_copies(self):
        queue, owner = self.components()
        flow = ScheduledCommands(ident("flow"), queue, owner)
        before = flow.export_state()
        owner.apply(self.command("external"))
        queue.schedule(ScheduledItem(ident("other"), self.clock.instant(1), 0,
                                     ident("owner"), ident("unrelated"), None, self.initial))
        self.assertEqual(flow.export_state(), before)
        flow.schedule(self.command(), self.clock.instant(5))
        self.assertIsNone(queue.query(ident("a")))
        self.assertIsNone(owner.receipt(ident("a")))

    def test_constructor_rejects_nonfresh_components(self):
        queue, owner = self.components()
        queue.commit(queue.preview_until(self.clock.instant(1), 1))
        self.assert_code("nonempty_components", ScheduledCommands, ident("flow"), queue, owner)
        queue, owner = self.components()
        owner.apply(self.command())
        self.assert_code("nonempty_components", ScheduledCommands, ident("flow"), queue, owner)
        self.assert_code("invalid_components", ScheduledCommands, ident("flow"), {}, owner)

    def test_processing_publishes_outcome_without_advancing_the_frontier(self):
        flow = self.flow()
        flow.schedule(self.command(payload=3), self.clock.instant(5))
        outcome = flow.process_next(self.clock.instant(100))
        self.assertIsInstance(outcome.result, AcceptedReceipt)
        self.assertEqual((outcome.command_id, outcome.at, outcome.owner_revision, outcome.acknowledged),
                         (ident("a"), self.clock.instant(5), 1, False))
        self.assertEqual(flow.query_state(), {"state": {"value": 3}, "owner_revision": 1,
                                             "acknowledged_until": self.clock.instant(0),
                                             "pending_outcome": outcome})
        self.assertEqual(flow.export_state()["queue"]["records"][0]["status"], "pending")
        before = flow.export_state()
        self.assertEqual(flow.process_next(self.clock.instant(1000)), outcome)
        self.assertEqual(flow.process_next(self.clock.instant(5)), outcome)
        self.assertEqual(flow.export_state(), before)
        self.assertEqual(self.calls, [ident("a")])

    def test_acknowledgement_stops_at_event_before_explicit_idle_advance(self):
        flow = self.flow()
        flow.schedule(self.command(), self.clock.instant(5))
        outcome = flow.process_next(self.clock.instant(100))
        acknowledged = flow.acknowledge(outcome.command_id)
        self.assertTrue(acknowledged.acknowledged)
        self.assertEqual(acknowledged.result, outcome.result)
        self.assertEqual(flow.query_state()["acknowledged_until"], self.clock.instant(5))
        self.assertIsNone(flow.pending_outcome())
        before = flow.export_state()
        self.assertEqual(flow.acknowledge(outcome.command_id), acknowledged)
        self.assertEqual(flow.export_state(), before)
        self.assertEqual(flow.advance_to(self.clock.instant(100)), self.clock.instant(100))
        self.assertEqual(flow.query_state()["owner_revision"], 1)

    def test_resume_after_acceptance_before_ack_does_not_repeat_callback(self):
        flow = self.flow()
        flow.schedule(self.command(payload=4), self.clock.instant(5))
        outcome = flow.process_next(self.clock.instant(100))
        snapshot = codec.loads(codec.dumps(flow.export_state()))

        def forbidden(state, command):
            self.fail("A retained outcome must not execute a transition")

        restored = ScheduledCommands.from_state(snapshot, self.make_model(forbidden))
        self.assertEqual(restored.export_state(), snapshot)
        self.assertEqual(restored.process_next(self.clock.instant(100)), outcome)
        self.assertEqual(restored.query_state()["state"], {"value": 4})
        restored.acknowledge(ident("a"))
        self.assertEqual(restored.query_state()["acknowledged_until"], self.clock.instant(5))
        self.assertEqual(self.calls, [ident("a")])

    def test_refusal_is_retained_and_terminal_after_acknowledgement(self):
        flow = self.flow()
        flow.schedule(self.command(payload=11), self.clock.instant(5))
        outcome = flow.process_next(self.clock.instant(100))
        self.assertEqual(outcome.result, Reject("outside_range", {"candidate": 11}))
        self.assertEqual(flow.query_state()["state"], {"value": 0})
        self.assertEqual(flow.query_state()["owner_revision"], 0)
        self.assertEqual(flow.export_state()["owner"]["receipts"], [])
        snapshot = flow.export_state()
        self.assertEqual(snapshot["refusals"][0]["owner_revision"], "0")
        restored = ScheduledCommands.from_state(snapshot, self.model)
        self.assertEqual(restored.process_next(self.clock.instant(5)), outcome)
        self.assertEqual(self.calls, [ident("a")])
        restored.acknowledge(ident("a"))
        self.assertEqual(restored.query_delivery(ident("a")).result, outcome.result)
        self.assert_code("id_conflict", restored.schedule, self.command(payload=2), self.clock.instant(5))
        restored.schedule(self.command("new", payload=2), self.clock.instant(6))
        restored.process_next(self.clock.instant(6))
        restored.acknowledge(ident("new"))
        self.assertEqual(restored.query_state()["state"], {"value": 2})

    def test_mixed_outcomes_follow_time_phase_and_rank_across_restarts(self):
        flow = self.flow()
        inputs = [("c", 5, 2, 1, 2), ("a", 5, 0, 0, 3), ("b", 5, 1, 1, 9),
                  ("d", 5, 2, 2, 9), ("cancel", 2, 0, 0, 1)]
        for name, tick, phase, revision, payload in inputs:
            flow.schedule(self.command(name, revision, payload), self.clock.instant(tick), phase)
        self.assertEqual(flow.cancel(ident("cancel")), "cancelled")
        for name, expected_revision in (("a", 1), ("b", 1), ("c", 2), ("d", 2)):
            outcome = flow.process_next(self.clock.instant(100))
            self.assertEqual((outcome.command_id, outcome.owner_revision), (ident(name), expected_revision))
            snapshot = codec.loads(codec.dumps(flow.export_state()))
            flow = ScheduledCommands.from_state(snapshot, self.model)
            self.assertEqual(flow.process_next(self.clock.instant(100)), outcome)
            flow.acknowledge(ident(name))
        self.assertEqual(self.calls, [ident(name) for name in ("a", "b", "c", "d")])
        self.assertEqual(flow.query_state()["state"], {"value": 5})
        self.assertEqual([row["command_id"]["value"] for row in flow.export_state()["refusals"]], ["b", "d"])
        self.assertEqual(ScheduledCommands.from_state(flow.export_state(), self.model).export_state(), flow.export_state())

    def test_mutations_are_blocked_until_acknowledgement(self):
        flow = self.flow()
        flow.schedule(self.command(), self.clock.instant(5))
        flow.process_next(self.clock.instant(10))
        before = flow.export_state()
        for operation, args in ((flow.schedule, (self.command("b", 1), self.clock.instant(10))),
                                (flow.cancel, (ident("a"),)),
                                (flow.cancel, (ident("unknown"),)),
                                (flow.advance_to, (self.clock.instant(10),))):
            with self.subTest(operation=operation):
                self.assert_code("pending_acknowledgement", operation, *args)
                self.assertEqual(flow.export_state(), before)
        self.assert_code("pending_after_target", flow.process_next, self.clock.instant(4))
        self.assert_code("no_pending_outcome", flow.acknowledge, ident("other"))
        self.assertEqual(flow.export_state(), before)
        flow.acknowledge(ident("a"))
        flow.schedule(self.command("b", 1), self.clock.instant(10))

    def test_cancellation_and_duplicate_schedule_do_not_reuse_an_identity(self):
        flow = self.flow()
        command = self.command()
        rank = flow.schedule(command, self.clock.instant(5))
        self.assertEqual(flow.schedule(command, self.clock.instant(5)), rank)
        self.assert_code("id_conflict", flow.schedule, command, self.clock.instant(6))
        self.assertEqual(flow.cancel(command.id), "cancelled")
        before = flow.export_state()
        self.assertEqual(flow.cancel(command.id), "cancelled")
        self.assertEqual(flow.schedule(command, self.clock.instant(5)), rank)
        self.assertEqual(flow.cancel(ident("unknown")), "unknown")
        self.assertEqual(flow.export_state(), before)
        self.assertIsNone(flow.query_delivery(command.id))
        self.assertIsNone(flow.process_next(self.clock.instant(100)))
        self.assertEqual(self.calls, [])

    def test_contract_error_is_blocking_and_does_not_rewrite_expected_revision(self):
        flow = self.flow()
        flow.schedule(self.command(revision=1), self.clock.instant(5))
        before = flow.export_state()
        for _ in range(2):
            self.assert_code("stale_revision", flow.process_next, self.clock.instant(100))
            self.assertEqual(flow.export_state(), before)
        self.assertEqual(self.calls, [])
        flow.cancel(ident("a"))
        flow.schedule(self.command("b", 0), self.clock.instant(5))
        self.assertEqual(flow.process_next(self.clock.instant(5)).owner_revision, 1)

    def test_transition_failure_and_invalid_candidate_leave_the_pair_intact(self):
        failure = RuntimeError("failed callback")

        def broken(state, command):
            state["value"] = 9
            raise failure

        flow = self.flow(model=self.make_model(broken))
        flow.schedule(self.command(), self.clock.instant(5))
        before = flow.export_state()
        for _ in range(2):
            with self.assertRaises(TransitionError) as caught:
                flow.process_next(self.clock.instant(100))
            self.assertIs(caught.exception.__cause__, failure)
            self.assertEqual(flow.export_state(), before)
        flow.cancel(ident("a"))

        flow = self.flow(model=self.make_model(lambda state, command: Accept({"value": 99}, None)))
        flow.schedule(self.command(), self.clock.instant(5))
        before = flow.export_state()
        self.assert_code("invalid_value", flow.process_next, self.clock.instant(5))
        self.assertEqual(flow.export_state(), before)

    def test_no_due_delivery_does_not_advance_and_targets_are_checked(self):
        flow = self.flow()
        flow.schedule(self.command(), self.clock.instant(5))
        before = flow.export_state()
        self.assertIsNone(flow.process_next(self.clock.instant(4)))
        self.assertEqual(flow.export_state(), before)
        self.assertEqual(flow.advance_to(self.clock.instant(4)), self.clock.instant(4))
        self.assert_code("pending_delivery", flow.advance_to, self.clock.instant(5))
        self.assert_code("past_target", flow.process_next, self.clock.instant(3))
        other_clock = Clock(ident("other"), ident("epoch"))
        self.assert_code("clock_mismatch", flow.process_next, other_clock.instant(5))
        self.assert_code("invalid_time", flow.process_next, 5)

    def test_instant_limit_is_not_mistaken_for_an_empty_queue(self):
        flow = self.flow(instant_limit=1)
        flow.schedule(self.command(), self.clock.instant(5))
        flow.schedule(self.command("b", 1), self.clock.instant(5))
        flow.process_next(self.clock.instant(100))
        flow.acknowledge(ident("a"))
        flow = ScheduledCommands.from_state(flow.export_state(), self.model)
        before = flow.export_state()
        self.assert_code("instant_limit", flow.process_next, self.clock.instant(100))
        self.assert_code("pending_delivery", flow.advance_to, self.clock.instant(100))
        self.assertEqual(flow.export_state(), before)
        flow.cancel(ident("b"))
        self.assertEqual(flow.advance_to(self.clock.instant(100)), self.clock.instant(100))

    def test_queue_and_owner_capacities_remain_explicit(self):
        flow = self.flow(max_entries=1)
        flow.schedule(self.command(), self.clock.instant(1))
        self.assert_code("capacity_exceeded", flow.schedule, self.command("b"), self.clock.instant(2))
        flow = self.flow(max_receipts=1)
        flow.schedule(self.command(), self.clock.instant(1))
        flow.schedule(self.command("b", 1), self.clock.instant(2))
        flow.process_next(self.clock.instant(2))
        flow.acknowledge(ident("a"))
        before = flow.export_state()
        self.assert_code("capacity_exceeded", flow.process_next, self.clock.instant(2))
        self.assertEqual(flow.export_state(), before)
        self.assertTrue(flow.acknowledge(ident("a")).acknowledged)

    def test_combined_schedule_budget_is_checked_before_publication(self):
        command = self.command(payload="x" * 1000)
        probe = self.flow()
        probe.schedule(command, self.clock.instant(5))
        snapshot = probe.export_state()
        limit = len(codec.dumps(snapshot).encode()) - 1
        flow = self.flow()
        before = flow.export_state()
        with patch.object(codec, "MAX_BYTES", limit):
            EventQueue.from_state(snapshot["queue"])
            CommandOwner.from_state(snapshot["owner"], self.model)
            self.assert_code("json_size", flow.schedule, command, self.clock.instant(5))
            self.assertEqual(flow.export_state(), before)

    def test_combined_outcome_budget_failure_preserves_the_unprocessed_delivery(self):
        probe = self.flow()
        probe.schedule(self.command(), self.clock.instant(5))
        probe.process_next(self.clock.instant(5))
        snapshot = probe.export_state()
        limit = len(codec.dumps(snapshot).encode()) - 1
        flow = self.flow()
        flow.schedule(self.command(), self.clock.instant(5))
        before = flow.export_state()
        with patch.object(codec, "MAX_BYTES", limit):
            EventQueue.from_state(snapshot["queue"])
            CommandOwner.from_state(snapshot["owner"], self.model)
            self.assert_code("json_size", flow.process_next, self.clock.instant(5))
            self.assertEqual(flow.export_state(), before)
            self.assertIsNone(flow.pending_outcome())
        flow.process_next(self.clock.instant(5))
        flow.acknowledge(ident("a"))
        self.assertEqual(flow.query_state()["state"], {"value": 1})

    def test_post_ack_budget_is_reserved_before_processing_and_restoration(self):
        at = self.clock.instant(INT64_MAX)
        probe = self.flow()
        probe.schedule(self.command(), at, INT64_MAX)
        probe.process_next(at)
        in_flight = probe.export_state()
        limit = len(codec.dumps(in_flight).encode())
        probe.acknowledge(ident("a"))
        self.assertGreater(len(codec.dumps(probe.export_state()).encode()), limit)
        flow = self.flow()
        flow.schedule(self.command(), at, INT64_MAX)
        before = flow.export_state()
        with patch.object(codec, "MAX_BYTES", limit):
            codec.dumps(in_flight)  # The intermediate document alone fits.
            self.assert_code("json_size", flow.process_next, at)
            self.assertEqual(flow.export_state(), before)
            self.assert_code("json_size", ScheduledCommands.from_state, in_flight, self.model)

    def test_control_growth_is_reserved_at_admission_with_a_fixed_budget(self):
        with patch.object(codec, "MAX_BYTES", 4096):
            flow = self.flow()
            admitted = []
            for index in range(10):
                command = self.command(f"item-{index}")
                try:
                    flow.schedule(command, self.clock.instant(5))
                except ContractError as error:
                    self.assertEqual(error.code, "json_size")
                    break
                admitted.append(command.id)
            else:
                self.fail("The small complete-document budget must eventually stop admission")
            self.assertTrue(admitted)
            before_cancellation = flow.export_state()
            self.assertEqual(len(before_cancellation["queue"]["records"]), len(admitted))
            for command_id in admitted:
                self.assertEqual(flow.cancel(command_id), "cancelled")
            flow.advance_to(self.clock.instant(INT64_MAX))
            snapshot = codec.loads(codec.dumps(flow.export_state()))
            self.assertEqual(ScheduledCommands.from_state(snapshot, self.model).export_state(), snapshot)

    def test_oversized_result_does_not_remove_the_ability_to_cancel(self):
        model = self.make_model(lambda state, command: Accept(state, "x" * 3000))
        with patch.object(codec, "MAX_BYTES", 4096):
            flow = self.flow(model=model)
            flow.schedule(self.command(), self.clock.instant(5))
            before = flow.export_state()
            self.assert_code("json_size", flow.process_next, self.clock.instant(5))
            self.assertEqual(flow.export_state(), before)
            self.assertEqual(flow.cancel(ident("a")), "cancelled")
            flow.advance_to(self.clock.instant(INT64_MAX))
            codec.dumps(flow.export_state())

    def test_mutable_payloads_results_queries_and_exports_are_isolated(self):
        details = {"items": [1]}
        model = self.make_model(lambda state, command: Reject("blocked", details))
        flow = self.flow(model=model)
        payload = {"items": [2]}
        command = self.command(payload=payload)
        flow.schedule(command, self.clock.instant(5))
        payload["items"].append(99)
        command.payload["items"].append(88)
        outcome = flow.process_next(self.clock.instant(5))
        before = flow.export_state()
        details["items"].append(77)
        outcome.result.details["items"].append(66)
        flow.query_state()["state"]["value"] = 9
        exported = flow.export_state()
        exported["queue"]["records"][0]["item"]["payload"]["payload"]["items"].append(55)
        exported["refusals"].clear()
        self.assertEqual(flow.export_state(), before)
        with self.assertRaises(FrozenInstanceError):
            outcome.acknowledged = True

    def test_reentrant_mutators_fail_and_reads_see_the_previous_bundle(self):
        flow = None
        observed = []
        errors = []

        def transition(state, command):
            state["value"] = 4
            observed.append(flow.query_state())
            for operation, args in ((flow.schedule, (self.command("b"), self.clock.instant(5))),
                                    (flow.cancel, (command.id,)),
                                    (flow.process_next, (self.clock.instant(5),)),
                                    (flow.acknowledge, (command.id,)),
                                    (flow.advance_to, (self.clock.instant(5),))):
                try:
                    operation(*args)
                except ContractError as error:
                    errors.append(error.code)
            return Accept(state, None)

        flow = self.flow(model=self.make_model(transition))
        flow.schedule(self.command(), self.clock.instant(5))
        before = flow.query_state()
        flow.process_next(self.clock.instant(5))
        self.assertEqual(observed, [before])
        self.assertEqual(errors, ["reentrant_write"] * 5)
        self.assertEqual(flow.query_state()["state"], {"value": 4})
        flow.acknowledge(ident("a"))

    def test_snapshot_rejects_cross_links_even_when_components_are_valid(self):
        flow = self.flow()
        flow.schedule(self.command(), self.clock.instant(5))
        flow.process_next(self.clock.instant(5))
        snapshot = flow.export_state()
        snapshot["queue"]["records"][0]["status"] = "cancelled"
        snapshot["queue"]["revision"] = "2"
        snapshot["pending_command_id"] = None
        EventQueue.from_state(snapshot["queue"])
        CommandOwner.from_state(snapshot["owner"], self.model)
        self.assert_code("invalid_state", ScheduledCommands.from_state, snapshot, self.model)

    def test_snapshot_rejects_reordered_acceptance_history(self):
        flow = self.flow()
        for name, revision, tick in (("a", 0, 5), ("b", 1, 10)):
            flow.schedule(self.command(name, revision), self.clock.instant(tick))
            flow.process_next(self.clock.instant(tick))
            flow.acknowledge(ident(name))
        snapshot = flow.export_state()
        snapshot["queue"]["records"][0]["item"]["at"]["ticks"] = "10"
        snapshot["queue"]["records"][1]["item"]["at"]["ticks"] = "5"
        snapshot["queue"]["cursor_rank"] = "0"
        EventQueue.from_state(snapshot["queue"])
        CommandOwner.from_state(snapshot["owner"], self.model)
        self.assert_code("invalid_state", ScheduledCommands.from_state, snapshot, self.model)

    def test_snapshot_checks_closed_format_pending_links_and_refusal_revisions(self):
        flow = self.flow()
        flow.schedule(self.command(payload=11), self.clock.instant(5))
        flow.process_next(self.clock.instant(5))
        original = flow.export_state()

        def changed(path, value):
            snapshot = codec.loads(codec.dumps(original))
            parent = snapshot
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = value
            return snapshot

        corruptions = [
            changed(["extra"], None), changed(["version"], True), changed(["version"], 2),
            changed(["pending_command_id"], None),
            changed(["pending_command_id"], ident("absent").to_wire()),
            changed(["refusals"], []), changed(["refusals"], {}),
            changed(["refusals", 0, "owner_revision"], "1"),
            changed(["refusals", 0, "owner_revision"], True),
            changed(["refusals", 0, "extra"], None),
            changed(["refusals", 0, "command_id"], ident("absent").to_wire()),
            changed(["refusals", 0, "result", "version"], True),
            changed(["queue", "records", 0, "item", "payload", "expected_revision"], "1"),
            changed(["queue", "records", 0, "item", "kind"], ident("other-kind").to_wire()),
            changed(["queue", "records", 0, "item", "target"], ident("other-owner").to_wire()),
            changed(["queue", "records", 0, "item", "origin", "cause"], ident("other").to_wire()),
        ]
        duplicate = codec.loads(codec.dumps(original))
        duplicate["refusals"].append(duplicate["refusals"][0])
        corruptions.append(duplicate)
        for index, snapshot in enumerate(corruptions):
            with self.subTest(index=index), self.assertRaises(ContractError):
                ScheduledCommands.from_state(snapshot, self.model)
        self.assertEqual(flow.export_state(), original)

    def test_snapshot_rejects_missing_outcome_for_delivered_record(self):
        flow = self.flow()
        flow.schedule(self.command(), self.clock.instant(5))
        flow.process_next(self.clock.instant(5))
        flow.acknowledge(ident("a"))
        snapshot = flow.export_state()
        snapshot["owner"]["receipts"] = []
        snapshot["owner"]["revision"] = "0"
        EventQueue.from_state(snapshot["queue"])
        CommandOwner.from_state(snapshot["owner"], self.model)
        self.assert_code("invalid_state", ScheduledCommands.from_state, snapshot, self.model)

    def test_snapshot_rejects_noncanonical_refusal_order(self):
        flow = self.flow()
        for name, tick in (("a", 5), ("b", 10)):
            flow.schedule(self.command(name, payload=11), self.clock.instant(tick))
            flow.process_next(self.clock.instant(tick))
            flow.acknowledge(ident(name))
        snapshot = flow.export_state()
        snapshot["refusals"].reverse()
        self.assert_code("invalid_state", ScheduledCommands.from_state, snapshot, self.model)

    def test_schedule_and_outcome_types_are_strict(self):
        flow = self.flow()
        self.assert_code("invalid_command", flow.schedule, {}, self.clock.instant(5))
        self.assert_code("wrong_target", flow.schedule, self.command(target=ident("other")), self.clock.instant(5))
        self.assert_code("unknown_capability", flow.schedule, self.command(capability=ident("other")), self.clock.instant(5))
        self.assert_code("unsupported_capability_version", flow.schedule, self.command(capability_version=2), self.clock.instant(5))
        self.assert_code("invalid_integer", flow.schedule, self.command(), self.clock.instant(5), True)
        self.assert_code("invalid_outcome", DeliveryOutcome, ident("a"), self.clock.instant(5), Reject("no"), 0, 1)
        self.assertIsNone(flow.query_delivery(ident("unknown")))
        self.assert_code("no_pending_outcome", flow.acknowledge, ident("unknown"))


if __name__ == "__main__":
    unittest.main()
