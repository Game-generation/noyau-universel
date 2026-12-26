"""Critères de correction de l'identité. Tests rouges isolés au commit audité.

Deux politiques recevables : interdire une identité dérivée avant tout effet
ou la ramener à l'identité publique. Aucun accès à un attribut privé du noyau.
"""

import unittest

from noyau import codec
from noyau.commands import Command
from noyau.contracts import ContractError, Origin, StableId
from noyau.delivery import ScheduledCommands
from noyau.temporal import EventQueue, ScheduledItem

from .modele import CLOCK, MODEL, command, ident, owner, session


def through_json(value):
    return codec.loads(codec.dumps(value))


def typed_command(key):
    base = command("a", 0)
    return Command(key, base.target, base.capability, base.capability_version,
                   base.expected_revision, base.payload, base.origin)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        try:
            class ClientId(StableId):
                pass

            self.key = ClientId("audit", "a")
        except (TypeError, ContractError) as error:
            self.skipTest(f"Type spécialisé interdit dès la construction ({error})")
        self.at = CLOCK.instant(5)

    def admit(self, subject, action):
        """Un rejet explicite à l'admission est valable si l'état est intact."""
        before = codec.dumps(subject.export_state())
        try:
            action()
        except ContractError as error:
            self.assertEqual(error.code, "invalid_id")
            self.assertEqual(before, codec.dumps(subject.export_state()))
            return False
        return True

    def test_queue(self):
        queue = EventQueue(ident("queue"), CLOCK)
        origin = Origin("input", ident("source"), ident("a"))

        def submit():
            item = ScheduledItem(self.key, self.at, 0, ident("target"),
                                 ident("kind"), None, origin)
            queue.schedule(item)

        if not self.admit(queue, submit):
            return
        copied = ScheduledItem.from_wire(through_json(queue.export_state()["records"][0]["item"]))
        rank = queue.schedule(copied)
        batch = queue.preview_until(self.at, 2)
        try:
            EventQueue.from_state(through_json(queue.export_state()))
            restored = "ok"
        except ContractError as error:
            restored = error.code
        self.assertEqual((rank, len(batch.records), restored), (0, 1, "ok"))

    def test_owner_repeat(self):
        subject = owner()
        if not self.admit(subject, lambda: subject.apply(typed_command(self.key))):
            return
        first = subject.export_state()["receipts"][0]
        retry = Command.from_wire(through_json(first["command"]))
        try:
            result = subject.apply(retry)
        except ContractError as error:
            self.fail(f"Répétition exacte classée {error.code}")
        self.assertEqual(result.to_wire(), first)
        self.assertEqual((subject.query(), subject.revision), (1, 1))

    def test_owner_conflict(self):
        subject = owner()
        if not self.admit(subject, lambda: subject.apply(typed_command(self.key))):
            return
        before = codec.dumps(subject.export_state())
        try:
            subject.apply(command("a", 1))
        except ContractError as error:
            self.assertEqual(error.code, "id_conflict")
        else:
            self.fail(f"Seconde acceptation pour la même clé, compteur = {subject.query()}")
        self.assertEqual(before, codec.dumps(subject.export_state()))

    def test_session_restart(self):
        subject = session()
        if not self.admit(subject, lambda: subject.schedule(typed_command(self.key), self.at)):
            return
        restored = ScheduledCommands.from_state(through_json(subject.export_state()), MODEL)

        def process(instance):
            try:
                result = instance.process_next(self.at)
                return (result.command_id.to_wire(), result.owner_revision)
            except ContractError as error:
                return error.code

        direct, resumed = process(subject), process(restored)
        self.assertEqual(direct, resumed)
        self.assertEqual(direct, (ident("a").to_wire(), 1))
        self.assertEqual(codec.dumps(subject.export_state()), codec.dumps(restored.export_state()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
