"""Local type distinctions must never enter a portable identity unnoticed."""

from fractions import Fraction
from typing import NewType
import unittest

from noyau import codec
from noyau.commands import (
    Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject,
)
from noyau.contracts import ContractError, Origin, StableId, checked_id
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue, ScheduledItem
from noyau.values import Quantity, Unit


def ident(value):
    return StableId("canonical", value)


class ClientId(StableId):
    pass


class ClientOrigin(Origin):
    pass


class ClientUnit(Unit):
    pass


class ClientQuantity(Quantity):
    pass


SOURCE = ident("source")
CAUSE = ident("cause")
INITIAL = Origin("initial", SOURCE, CAUSE)
INPUT = Origin("input", SOURCE, CAUSE)
CLOCK = Clock(ident("clock"), ident("epoch"))


def validate(value):
    if type(value) is not int or value < 0:
        raise ContractError("invalid_counter", "Expected a nonnegative integer")


def change(state, command):
    delta = command.payload
    if type(delta) is not int or state + delta < 0:
        return Reject("insufficient")
    return Accept(state + delta, state + delta)


CAPABILITY = Capability(ident("add"), 1, change)
MODEL = OwnerModel(ident("counter"), 1, (CAPABILITY,), validate)


def command(key=None, revision=0, delta=1):
    return Command(key if key is not None else ident("a"), ident("owner"),
                   CAPABILITY.id, 1, revision, delta, INPUT)


def owner(**limits):
    return CommandOwner(ident("owner"), MODEL, 0, INITIAL, **limits)


def session():
    return ScheduledCommands(ident("session"), EventQueue(ident("queue"), CLOCK), owner())


def roundtrip(value):
    return codec.loads(codec.dumps(value))


class CanonicalContractTests(unittest.TestCase):
    def assert_code(self, code, action):
        with self.assertRaises(ContractError) as caught:
            action()
        self.assertEqual(caught.exception.code, code)

    def test_exact_identity_helper_does_not_normalize_subclasses(self):
        exact = ident("a")
        specialised = ClientId("canonical", "a")
        self.assertIs(checked_id(exact, "key"), exact)
        self.assertEqual(exact.to_wire(), specialised.to_wire())
        self.assertNotEqual(exact, specialised)
        self.assert_code("invalid_id", lambda: checked_id(specialised, "key"))

    def test_nested_identity_fields_reject_python_subclasses(self):
        key = ClientId("canonical", "a")
        calls = (
            ("invalid_origin", lambda: Origin("input", key, CAUSE)),
            ("invalid_origin", lambda: Origin("input", SOURCE, key)),
            ("invalid_unit", lambda: Unit(key, ident("dimension"))),
            ("invalid_unit", lambda: Unit(ident("unit"), key)),
            ("invalid_id", lambda: Capability(key, 1, change)),
            ("invalid_id", lambda: OwnerModel(key, 1, (CAPABILITY,), validate)),
            ("invalid_id", lambda: CommandOwner(key, MODEL, 0, INITIAL)),
            ("invalid_id", lambda: command(key)),
            ("invalid_id", lambda: Command(ident("a"), key, CAPABILITY.id, 1, 0, 1, INPUT)),
            ("invalid_id", lambda: Command(ident("a"), ident("owner"), key, 1, 0, 1, INPUT)),
        )
        for index, (code, action) in enumerate(calls):
            with self.subTest(field=index):
                self.assert_code(code, action)

    def test_origin_subclass_is_rejected_before_owner_validation(self):
        calls = []

        def validator(value):
            calls.append(value)

        model = OwnerModel(ident("observed"), 1, (CAPABILITY,), validator)
        origin = ClientOrigin("initial", SOURCE, CAUSE)
        self.assert_code("invalid_origin", lambda: CommandOwner(ident("owner"), model, 0, origin))
        self.assertEqual(calls, [])
        self.assert_code("invalid_origin", lambda: Command(
            ident("a"), ident("owner"), CAPABILITY.id, 1, 0, 1,
            ClientOrigin("input", SOURCE, CAUSE),
        ))

    def test_unit_subclass_is_not_admitted_as_quantity_or_conversion_unit(self):
        exact = Unit(ident("unit"), ident("dimension"))
        specialised = ClientUnit(exact.id, exact.dimension)
        self.assertEqual(exact.to_wire(), specialised.to_wire())
        self.assert_code("invalid_unit", lambda: Quantity(1, specialised))
        quantity = Quantity(2, exact)
        before = quantity.to_wire()
        self.assert_code("invalid_unit", lambda: quantity.convert_to(specialised))
        self.assertEqual(quantity.to_wire(), before)

    def test_quantity_subclass_is_rejected_on_both_sides_of_arithmetic(self):
        unit = Unit(ident("unit"), ident("dimension"))
        exact = Quantity(2, unit)
        specialised = ClientQuantity(1, unit)
        for action in (
            lambda: exact + specialised, lambda: specialised + exact,
            lambda: exact - specialised, lambda: specialised - exact,
            lambda: specialised.convert_to(unit),
        ):
            self.assert_code("invalid_quantity", action)
        self.assertEqual(exact.value, 2)
        self.assertEqual(specialised.value, 1)

    def test_capability_and_model_subclasses_do_not_enter_definitions(self):
        class ClientCapability(Capability):
            pass

        class ClientModel(OwnerModel):
            pass

        capability = ClientCapability(CAPABILITY.id, 1, change)
        self.assert_code("invalid_capability", lambda: OwnerModel(
            ident("model"), 1, (capability,), validate,
        ))
        model = ClientModel(MODEL.id, 1, (CAPABILITY,), validate)
        self.assert_code("invalid_model", lambda: CommandOwner(ident("owner"), model, 0, INITIAL))
        snapshot = owner().export_state()
        self.assert_code("invalid_model", lambda: CommandOwner.from_state(snapshot, model))

    def test_identity_lookup_rejects_subclasses_without_mutation(self):
        subject = owner()
        subject.apply(command())
        before = codec.dumps(subject.export_state())
        self.assert_code("invalid_id", lambda: subject.receipt(ClientId("canonical", "a")))
        self.assert_code("invalid_id", lambda: MODEL.capability(ClientId("canonical", "add"), 1))
        self.assertEqual(before, codec.dumps(subject.export_state()))

    def test_queue_rejects_subclass_before_retaining_an_unreadable_duplicate(self):
        subject = EventQueue(ident("queue"), CLOCK)
        before = codec.dumps(subject.export_state())

        def schedule(key):
            return subject.schedule(ScheduledItem(key, CLOCK.instant(5), 0,
                                                  ident("owner"), ident("kind"), None, INPUT))

        self.assert_code("invalid_id", lambda: schedule(ClientId("canonical", "a")))
        self.assertEqual(before, codec.dumps(subject.export_state()))
        self.assertEqual(schedule(ident("a")), 0)
        copied = ScheduledItem.from_wire(roundtrip(subject.export_state()["records"][0]["item"]))
        self.assertEqual(subject.schedule(copied), 0)
        self.assertEqual(len(subject.preview_until(CLOCK.instant(5), 2).records), 1)
        restored = EventQueue.from_state(roundtrip(subject.export_state()))
        self.assertEqual(codec.dumps(restored.export_state()), codec.dumps(subject.export_state()))

    def test_owner_rejects_subclass_then_replays_exact_wire_identity_once(self):
        subject = owner()
        before = codec.dumps(subject.export_state())
        self.assert_code("invalid_id", lambda: subject.apply(command(ClientId("canonical", "a"))))
        self.assertEqual(before, codec.dumps(subject.export_state()))
        first = subject.apply(command())
        repeated = subject.apply(Command.from_wire(roundtrip(first.command.to_wire())))
        self.assertIs(repeated, first)
        self.assertEqual((subject.query(), subject.revision), (1, 1))

    def test_owner_same_portable_key_cannot_gain_a_second_acceptance(self):
        subject = owner()
        self.assert_code("invalid_id", lambda: subject.apply(command(ClientId("canonical", "a"))))
        subject.apply(command())
        before = codec.dumps(subject.export_state())
        self.assert_code("id_conflict", lambda: subject.apply(command(revision=1)))
        self.assertEqual(before, codec.dumps(subject.export_state()))
        self.assertEqual((subject.query(), subject.revision), (1, 1))

    def test_composed_admission_and_resume_keep_the_same_future(self):
        subject = session()
        at = CLOCK.instant(5)
        before = codec.dumps(subject.export_state())
        self.assert_code("invalid_id", lambda: subject.schedule(command(ClientId("canonical", "a")), at))
        self.assertEqual(before, codec.dumps(subject.export_state()))
        subject.schedule(command(), at)
        restored = ScheduledCommands.from_state(roundtrip(subject.export_state()), MODEL)
        direct, resumed = subject.process_next(at), restored.process_next(at)
        self.assertEqual(direct, resumed)
        self.assertEqual(codec.dumps(subject.export_state()), codec.dumps(restored.export_state()))
        subject.acknowledge(direct.command_id)
        restored.acknowledge(resumed.command_id)
        self.assertEqual(codec.dumps(subject.export_state()), codec.dumps(restored.export_state()))

    def test_exact_nested_values_keep_roundtrip_equality(self):
        unit = Unit(ident("unit"), ident("dimension"), Fraction(2, 3))
        original_command = command()
        values = (
            ident("a"), INPUT, unit, Quantity(Fraction(3, 5), unit), original_command,
            AcceptedReceipt(original_command, 0, 1, {"result": True}), Reject("declined", [1, 2]),
        )
        for original in values:
            with self.subTest(contract=type(original).__name__):
                restored = type(original).from_wire(roundtrip(original.to_wire()))
                self.assertEqual(original, restored)
                self.assertIs(type(original), type(restored))

    def test_static_newtype_keeps_canonical_runtime_identity(self):
        ClientKey = NewType("ClientKey", StableId)
        key = ClientKey(ident("a"))
        self.assertIs(type(key), StableId)
        subject = owner()
        first = subject.apply(command(key))
        resumed = CommandOwner.from_state(roundtrip(subject.export_state()), MODEL)
        replay = resumed.apply(Command.from_wire(roundtrip(first.command.to_wire())))
        self.assertEqual(replay, first)
        self.assertEqual((resumed.query(), resumed.revision), (1, 1))

    def test_remaining_receipts_tracks_acceptance_only_and_survives_resume(self):
        subject = owner(max_receipts=2)
        self.assertEqual(subject.remaining_receipts, 2)
        self.assertIs(type(subject.apply(command(delta=-1))), Reject)
        self.assertEqual(subject.remaining_receipts, 2)
        first = subject.apply(command())
        self.assertEqual(subject.remaining_receipts, 1)
        self.assertIs(subject.apply(command()), first)
        self.assertEqual(subject.remaining_receipts, 1)
        self.assertIs(type(subject.apply(command(ident("b"), revision=1, delta=-2))), Reject)
        self.assertEqual(subject.remaining_receipts, 1)
        subject.apply(command(ident("b"), revision=1, delta=0))
        self.assertEqual(subject.remaining_receipts, 0)
        restored = CommandOwner.from_state(roundtrip(subject.export_state()), MODEL)
        self.assertEqual(restored.remaining_receipts, 0)
        with self.assertRaises(AttributeError):
            subject.remaining_receipts = 1


if __name__ == "__main__":
    unittest.main()
