"""Portable timeline: accepted/refused work, pending acknowledgements and gaps."""

from pathlib import Path
import unittest

from noyau import codec
from noyau.commands import Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, Origin, StableId, parse_integer
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue


def ident(value):
    return StableId("vector", value)


class DeliveryVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).parent / "fixtures" / "c01c-vectors.json"
        cls.vectors = codec.loads(path.read_text(encoding="utf-8"))

    def replay(self, restore):
        calls = 0

        def validate(state):
            if type(state) is not int or not 0 <= state <= 9:
                raise ContractError("invalid_state", "Test state must be an integer in [0,9]")

        def shift(state, command):
            nonlocal calls
            calls += 1
            value = state + command.payload
            return Accept(value, value) if 0 <= value <= 9 else Reject("outside_range")

        capability = Capability(ident("shift"), 1, shift)
        model = OwnerModel(ident("bounded-integer"), 1, (capability,), validate)
        clock = Clock(ident("clock"), ident("epoch"))
        owner = CommandOwner(ident("owner"), model, 0,
                             Origin("initial", ident("source"), ident("definition")))
        flow = ScheduledCommands(ident("flow"), EventQueue(ident("queue"), clock), owner)
        for row in self.vectors["commands"]:
            command = Command(ident(row["id"]), owner.id, capability.id, 1,
                              parse_integer(row["revision"], "revision", 0), row["delta"],
                              Origin("input", ident("source"), ident(row["id"])))
            flow.schedule(command, clock.instant(parse_integer(row["at"], "at", 0)),
                          parse_integer(row["phase"], "phase", 0))

        for index, step in enumerate(self.vectors["steps"]):
            with self.subTest(step=index, restore=restore):
                before = codec.dumps(flow.export_state())
                result = None
                if step["op"] == "restore":
                    if restore:
                        flow = ScheduledCommands.from_state(codec.loads(before), model)
                    self.assertEqual(codec.dumps(flow.export_state()), before)
                else:
                    if step["op"] == "process":
                        action = lambda: flow.process_next(clock.instant(parse_integer(step["target"], "target", 0)))
                    elif step["op"] == "advance":
                        action = lambda: flow.advance_to(clock.instant(parse_integer(step["target"], "target", 0)))
                    elif step["op"] == "acknowledge":
                        action = lambda: flow.acknowledge(ident(step["id"]))
                    elif step["op"] == "cancel":
                        action = lambda: flow.cancel(ident(step["id"]))
                    else:
                        self.fail("Unknown fixture operation")
                    if "error" in step:
                        with self.assertRaises(ContractError) as error:
                            action()
                        self.assertEqual(error.exception.code, step["error"])
                        self.assertEqual(codec.dumps(flow.export_state()), before)
                    else:
                        result = action()
                if "outcome_id" in step:
                    self.assertEqual(result.command_id, ident(step["outcome_id"]))
                    self.assertEqual(result.acknowledged, step["op"] == "acknowledge")
                    if "accepted" in step:
                        self.assertIsInstance(result.result, AcceptedReceipt)
                        self.assertEqual(result.result.result, step["accepted"])
                    else:
                        self.assertEqual(result.result, Reject(step["rejected"]))
                if step.get("none", False):
                    self.assertIsNone(result)
                if "cancel_status" in step:
                    self.assertEqual(result, step["cancel_status"])
                view = flow.query_state()
                pending = view["pending_outcome"]
                actual = [view["state"], view["owner_revision"], str(view["acknowledged_until"].ticks),
                          None if pending is None else pending.command_id.value, calls]
                self.assertEqual(actual, step["expected"])
        self.assertIsNone(flow.query_delivery(ident("d")))
        self.assertEqual(owner.query(), 0)
        return codec.dumps(flow.export_state())

    def test_timeline_matches_independent_expected_values(self):
        self.replay(restore=True)

    def test_intermediate_checkpoints_preserve_the_complete_final_state(self):
        self.assertEqual(self.replay(restore=True), self.replay(restore=False))


if __name__ == "__main__":
    unittest.main()
