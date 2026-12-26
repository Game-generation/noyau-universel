"""Owner runtime sharing must preserve the observable command contract."""

import unittest
from unittest.mock import patch

from noyau import codec
from noyau._wire import Node
from noyau.commands import (
    Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject,
)
from noyau.contracts import ContractError, Origin, StableId


def ident(value):
    return StableId("owner-runtime", value)


class OwnerRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.validations = []
        self.transitions = []

        def validate(state):
            self.validations.append(state["count"])
            if type(state) is not dict or set(state) != {"count"} or type(state["count"]) is not int:
                raise ContractError("invalid_counter", "Expected a counter record")

        def increment(state, command):
            self.transitions.append(command.id)
            if command.payload == "refuse":
                return Reject("test_refusal")
            state["count"] += 1
            return Accept(state, {"value": state["count"]})

        self.model = OwnerModel(ident("model"), 1,
                                (Capability(ident("increment"), 1, increment),), validate)
        self.initial = Origin("initial", ident("source"), ident("configuration"))

    def owner(self):
        return CommandOwner(ident("owner"), self.model, {"count": 0}, self.initial)

    def command(self, name="first", revision=0, payload=None):
        return Command(ident(name), ident("owner"), ident("increment"), 1, revision,
                       payload, Origin("input", ident("source"), ident(name)))

    def assert_code(self, code, action):
        with self.assertRaises(ContractError) as caught:
            action()
        self.assertEqual(caught.exception.code, code)

    def test_runtime_fork_shares_values_without_export_import_or_validation(self):
        source = self.owner()
        first = source.apply(self.command())
        before = source.export_state()
        validations = len(self.validations)
        with (patch.object(CommandOwner, "export_state", side_effect=AssertionError("No export")),
              patch.object(CommandOwner, "from_state", side_effect=AssertionError("No import")),
              patch.object(AcceptedReceipt, "to_wire", side_effect=AssertionError("No receipt rebuild"))):
            branch = source._fork()
            self.assertIs(branch.receipt(first.command.id), first)
            self.assertEqual(branch.query(), {"count": 1})
        self.assertEqual(len(self.validations), validations)
        branch.apply(self.command("branch", 1))
        self.assertEqual(source.export_state(), before)
        source.apply(self.command("source", 1))
        self.assertIsNone(source.receipt(ident("branch")))
        self.assertIsNone(branch.receipt(ident("source")))
        self.assertEqual((source.revision, branch.revision), (2, 2))

    def test_new_acceptance_does_not_materialize_or_encode_old_receipts(self):
        subject = self.owner()
        historical_ids = set()
        for index in range(8):
            command = self.command(f"old-{index}", index)
            subject.apply(command)
            historical_ids.add(command.id)
        encoded = []
        original = AcceptedReceipt.to_wire

        def encode(receipt):
            self.assertNotIn(receipt.command.id, historical_ids)
            encoded.append(receipt.command.id)
            return original(receipt)

        with (patch.object(AcceptedReceipt, "to_wire", encode),
              patch.object(Command, "from_wire", side_effect=AssertionError("No command import")),
              patch.object(Node, "to_plain", side_effect=AssertionError("No tree materialisation"))):
            accepted = subject.apply(self.command("new", 8))
        self.assertEqual(encoded, [ident("new")])
        self.assertEqual(subject.query(), {"count": 9})
        self.assertIs(subject.receipt(ident("new")), accepted)

    def test_receipt_lookup_does_not_scan_the_retained_sequence(self):
        subject = self.owner()
        for index in range(40):
            subject.apply(self.command(f"command-{index}", index))
        comparisons = []
        original = StableId.__eq__

        def equal(left, right):
            comparisons.append((left, right))
            return original(left, right)

        with patch.object(StableId, "__eq__", equal):
            first = subject.receipt(ident("command-0"))
            last = subject.receipt(ident("command-39"))
            missing = subject.receipt(ident("unknown"))
        self.assertEqual((first.after_revision, last.after_revision, missing), (1, 40, None))
        self.assertLessEqual(len(comparisons), 6)

    def test_typed_receipt_iteration_keeps_its_published_view(self):
        subject = self.owner()
        first = subject.apply(self.command())
        published = subject._iter_receipts()
        second = subject.apply(self.command("second", 1))
        self.assertEqual(list(published), [first])
        self.assertEqual(list(subject._iter_receipts()), [first, second])

    def test_public_and_internal_materialisations_do_not_alias_cached_state(self):
        source = self.owner()
        source.apply(self.command(payload={"notes": ["original"]}))
        before = source.export_state()
        branch = source._fork()
        for value in (source.export_state(), branch._wire_snapshot().to_plain()):
            value["state"]["count"] = 999
            value["receipts"][0]["command"]["payload"]["notes"].clear()
            value["receipts"][0]["result"]["value"] = 999
            value["model"]["capabilities"].clear()
        self.assertEqual(source.export_state(), before)
        self.assertEqual(branch.export_state(), before)
        self.assertEqual(source._wire_snapshot().to_plain(), before)

    def test_restore_rebuilds_index_and_fragments_before_a_runtime_branch(self):
        source = self.owner()
        first = source.apply(self.command())
        source.apply(self.command("second", 1))
        document = codec.loads(codec.dumps(source.export_state()))
        restored = CommandOwner.from_state(document, self.model)
        document["receipts"].clear()
        document["state"]["count"] = 100
        self.assertEqual(restored.export_state(), source.export_state())
        self.assertEqual(restored.apply(first.command), first)
        historical_ids = {row.command.id for row in restored._iter_receipts()}
        original = AcceptedReceipt.to_wire

        def encode(receipt):
            self.assertNotIn(receipt.command.id, historical_ids)
            return original(receipt)

        with patch.object(AcceptedReceipt, "to_wire", encode):
            branch = restored._fork()
            branch.apply(self.command("third", 2))
        self.assertEqual((source.revision, restored.revision, branch.revision), (2, 2, 3))

    def test_changed_profile_uses_complete_fork_validation(self):
        subject = self.owner()
        first = subject.apply(self.command())
        before = subject.export_state()
        validations = len(self.validations)
        with patch.object(codec, "MAX_BYTES", codec.MAX_BYTES - 1):
            branch = subject._fork()
        self.assertEqual(len(self.validations), validations + 1)
        self.assertEqual(branch.export_state(), before)
        with patch.object(codec, "MAX_BYTES", 0):
            # Exact replay has priority over admission and capacity checks.
            self.assertIs(subject.apply(first.command), first)
            self.assert_code("json_size", subject._fork)
        self.assertEqual(subject.export_state(), before)

    def test_changed_profile_preserves_legacy_getter_error_precedence(self):
        subject = self.owner()
        first = subject.apply(self.command(payload="x" * 600))
        before = subject.export_state()
        command = self.command("second", 1)
        # A global metrics-first rejection would say json_nodes. The original
        # snapshot reads the old payload first and rejects its string limit.
        with (patch.object(codec, "MAX_STRING_BYTES", 100),
              patch.object(codec, "MAX_NODES", 10)):
            self.assertIs(subject.apply(first.command), first)
            self.assert_code("json_string", lambda: subject.apply(command))
            self.assert_code("json_string", subject._fork)
        self.assertEqual(subject.export_state(), before)
        self.assertIsNone(subject.receipt(command.id))

    def test_exact_snapshot_byte_boundary_and_failed_admission_keep_the_index(self):
        reference = self.owner()
        command = self.command(payload={"text": "é\n\""})
        reference.apply(command)
        expected = reference.export_state()
        size = len(codec.dumps(expected).encode("utf-8"))
        with patch.object(codec, "MAX_BYTES", size - 1):
            subject = self.owner()
            before = subject.export_state()
            self.assert_code("json_size", lambda: subject.apply(command))
            self.assertEqual(subject.export_state(), before)
            self.assertIsNone(subject.receipt(command.id))
            self.assertEqual(subject._wire_snapshot().to_plain(), before)
        with patch.object(codec, "MAX_BYTES", size):
            subject = self.owner()
            subject.apply(command)
            self.assertEqual(subject.export_state(), expected)

    def test_refusal_does_not_reserve_an_index_entry_or_change_a_fork(self):
        subject = self.owner()
        branch = subject._fork()
        before = subject.export_state()
        rejected = subject.apply(self.command(payload="refuse"))
        self.assertEqual(rejected, Reject("test_refusal"))
        self.assertIsNone(subject.receipt(ident("first")))
        self.assertEqual(subject.export_state(), before)
        self.assertEqual(branch.export_state(), before)
        accepted = subject.apply(self.command())
        self.assertIs(subject.receipt(ident("first")), accepted)
        self.assertIsNone(branch.receipt(ident("first")))


if __name__ == "__main__":
    unittest.main()
