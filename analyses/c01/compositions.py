"""Trois expériences de conception. Les règles ci-dessous sont celles de l'hôte."""

import unittest

from noyau import codec
from noyau.commands import Accept, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, Origin
from noyau.delivery import ScheduledCommands
from noyau.temporal import EventQueue

from .modele import CLOCK, ORIGIN, ident


def validate_pair(pair):
    if (type(pair) is not list or len(pair) != 2
            or any(type(x) is not int or x not in (0, 1) for x in pair)):
        raise ContractError("invalid_pair", "Deux valeurs binaires attendues")


def transfer(pair, cmd):
    if pair != [1, 0]:
        return Reject("unavailable")
    return Accept([0, 1], "moved")


def inform(pair, cmd):
    if not pair[0]:
        return Reject("unknown")
    return Accept([1, 1], "informed")


def make_owner(name, initial, action, transition, validator=validate_pair):
    cap = Capability(ident(action), 1, transition)
    model = OwnerModel(ident(action + "-model"), 1, (cap,), validator)
    return CommandOwner(ident(name), model, initial, ORIGIN)


def request(key, target, action, payload=None):
    return Command(ident(key), ident(target), ident(action), 1, 0, payload,
                   Origin("input", ident("source"), ident(key)))


class CompositionTests(unittest.TestCase):
    def test_same_transport_different_laws(self):
        for action, law, result in (("transfer", transfer, [0, 1]), ("inform", inform, [1, 1])):
            with self.subTest(action=action):
                owner = make_owner("pair", [1, 0], action, law)
                s = ScheduledCommands(ident("session"), EventQueue(ident("q"), CLOCK), owner)
                cmd = request("first", "pair", action)
                s.schedule(cmd, CLOCK.instant(5))
                self.assertIsNone(s.process_next(CLOCK.instant(4)))
                self.assertEqual(s.query_state()["state"], [1, 0])
                outcome = s.process_next(CLOCK.instant(9))
                s = ScheduledCommands.from_state(codec.loads(codec.dumps(s.export_state())), owner.model)
                self.assertEqual(s.process_next(CLOCK.instant(9)), outcome)
                s.acknowledge(cmd.id)
                self.assertEqual(s.query_state()["state"], result)
                self.assertEqual(s.query_state()["owner_revision"], 1)

    def test_distinct_writes_share_one_revision(self):
        def set_cell(pair, cmd):
            pair[cmd.payload] = 1
            return Accept(pair, None)

        owner = make_owner("pair", [0, 0], "set", set_cell)
        owner.apply(request("first", "pair", "set", 0))
        with self.assertRaises(ContractError) as error:
            owner.apply(request("second", "pair", "set", 1))
        self.assertEqual(error.exception.code, "stale_revision")
        self.assertEqual(owner.query(), [1, 0])

    def test_two_independent_acceptance_points(self):
        # Contre-exemple volontaire à un raccord naïf. Destination déjà pleine.
        def validate_bin(value):
            if type(value) is not int or value not in (0, 1):
                raise ContractError("invalid_bin", "Zéro ou une unité attendue")

        def take(value, cmd):
            return Accept(0, None) if value else Reject("empty")

        def give(value, cmd):
            return Reject("full") if value else Accept(1, None)

        a = make_owner("a", 1, "take", take, validate_bin)
        b = make_owner("b", 1, "give", give, validate_bin)
        self.assertEqual(a.query() + b.query(), 2)
        a.apply(request("debit", "a", "take"))
        self.assertEqual(b.apply(request("credit", "b", "give")).code, "full")
        self.assertEqual(a.query() + b.query(), 1)
        self.assertEqual((a.revision, b.revision), (1, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
