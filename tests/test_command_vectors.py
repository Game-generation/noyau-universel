"""Portable command fixtures with independently stated outcomes and wire bytes."""

from pathlib import Path
import unittest

from noyau import codec
from noyau.commands import Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, Origin, StableId, parse_integer


def ident(value):
    return StableId("vector", value)


class CommandVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).parent / "fixtures" / "c01b-vectors.json"
        cls.vectors = codec.loads(path.read_text(encoding="utf-8"))

    def test_command_wire_bytes_and_large_revision(self):
        command = Command.from_wire(self.vectors["wire_command"])
        self.assertEqual(command.expected_revision, 9007199254740993)
        self.assertIs(command.payload["flag"], True)
        self.assertEqual(codec.dumps(command.to_wire()), self.vectors["expected_canonical_command"])

    def test_protocol_outcomes_survive_restore_without_reexecution(self):
        calls = 0

        def validate(state):
            if type(state) is not int or not 0 <= state <= 10:
                raise ContractError("invalid_state", "Test model requires an integer in [0,10]")

        def transition(state, command):
            nonlocal calls
            calls += 1
            candidate = state + command.payload
            if not 0 <= candidate <= 10:
                return Reject("outside_range")
            return Accept(candidate, candidate)

        capability = Capability(ident("add"), 1, transition)
        model = OwnerModel(ident("bounded-integer"), 1, (capability,), validate)
        owner = CommandOwner(
            ident("owner"), model, self.vectors["initial_state"],
            Origin("initial", ident("source"), ident("definition")),
            max_receipts=parse_integer(self.vectors["max_receipts"], "max_receipts", 1),
        )
        for index, step in enumerate(self.vectors["steps"]):
            with self.subTest(step=index):
                command = Command(
                    ident(step["id"]), owner.id, capability.id, 1,
                    parse_integer(step["revision"], "revision", 0), step["payload"],
                    Origin("input", ident("source"), ident(step["id"])),
                )
                if "error" in step:
                    with self.assertRaises(ContractError) as error:
                        owner.apply(command)
                    self.assertEqual(error.exception.code, step["error"])
                else:
                    result = owner.apply(command)
                    if "rejected" in step:
                        self.assertEqual(result, Reject(step["rejected"]))
                    else:
                        self.assertIsInstance(result, AcceptedReceipt)
                        self.assertEqual(result.result, step["accepted_result"])
                        self.assertEqual(str(result.after_revision), step["receipt_revision"])
                self.assertEqual(owner.query(), step["state"])
                self.assertEqual(str(owner.revision), step["owner_revision"])
                self.assertEqual(calls, step["transition_calls"])
                if step.get("resume_after", False):
                    checkpoint = codec.dumps(owner.export_state())
                    owner = CommandOwner.from_state(codec.loads(checkpoint), model)
                    self.assertEqual(codec.dumps(owner.export_state()), checkpoint)
                    self.assertEqual(calls, step["transition_calls"])


if __name__ == "__main__":
    unittest.main()
