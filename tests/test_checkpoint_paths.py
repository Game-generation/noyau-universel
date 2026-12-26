"""Positive oracle carried forward from the independent C01 critique.

Source: analyses-et-critique, 52cee380d58269473045c601b6d29dbdc03fc411,
analyses/c01/parcours.py. Expected paths use only integer/tuple operations.
The 72 scenarios compare direct execution against checkpointed execution;
this exercises observable semantics without using the queue as the oracle.
"""

import itertools
import unittest

from noyau import codec
from noyau.commands import AcceptedReceipt, Reject
from noyau.delivery import ScheduledCommands

from noyau.commands import Accept, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, Origin, StableId
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue


def ident(value):
    return StableId("audit", value)


CLOCK = Clock(ident("clock"), ident("epoch"))
ORIGIN = Origin("initial", ident("source"), ident("config"))


def validate(value):
    if type(value) is not int or value < 0:
        raise ContractError("counter", "Compteur invalide")


def change(state, command):
    delta = command.payload
    if type(delta) is not int or state + delta < 0:
        return Reject("insufficient")
    return Accept(state + delta, state + delta)


MODEL = OwnerModel(ident("counter"), 1, (Capability(ident("add"), 1, change),), validate)


def owner():
    return CommandOwner(ident("owner"), MODEL, 0, ORIGIN)


def session(**limits):
    queue = EventQueue(ident("queue"), CLOCK, **limits)
    return ScheduledCommands(ident("session"), queue, owner())


def command(name, revision, delta=1):
    return Command(ident(name), ident("owner"), ident("add"), 1, revision,
                   delta, Origin("input", ident("source"), ident(name)))


# Le rang est l'indice de soumission. Les deux premiers noms partagent une phase.
EVENTS = {"a": (5, 0, 2), "b": (5, 0, -1), "c": (5, 1, -2), "d": (7, 0, 1)}
TARGET = CLOCK.instant(10**12)


def oracle(order, drop):
    """Calcul sur tuples et entiers uniquement. Ne consulte jamais la file."""
    entries = [(t, p, order.index(key), key, delta)
               for key, (t, p, delta) in EVENTS.items() if key != drop]
    state = revision = 0
    trace = []
    for tick, phase, rank, key, delta in sorted(entries):
        expected = revision
        accepted = state + delta >= 0
        if accepted:
            revision += 1
            state += delta
        trace.append((key, tick, expected, accepted, revision, state))
    return trace


def snapshot(subject):
    return codec.dumps(subject.export_state())


def resume(subject):
    return ScheduledCommands.from_state(codec.loads(snapshot(subject)), MODEL)


class Paths(unittest.TestCase):
    def execute(self, order, drop, cuts):
        expected = oracle(order, drop)
        # Chaque scénario fige à l'avance les révisions d'après l'oracle.
        revisions = {row[0]: row[2] for row in expected}
        s = session()
        for key in order:
            tick, phase, delta = EVENTS[key]
            cmd = command(key, revisions.get(key, 0), delta)
            s.schedule(cmd, CLOCK.instant(tick), phase)
        if drop:
            self.assertEqual(s.cancel(ident(drop)), "cancelled")
        if cuts:
            s = resume(s)
        frontier = 0
        for key, tick, _, accepted, revision, state in expected:
            outcome = s.process_next(TARGET)
            self.assertIsNotNone(outcome)
            self.assertEqual(outcome.command_id, ident(key))
            self.assertEqual(outcome.at.ticks, tick)
            self.assertFalse(outcome.acknowledged)
            self.assertEqual(outcome.owner_revision, revision)
            if accepted:
                self.assertIsInstance(outcome.result, AcceptedReceipt)
                self.assertEqual(outcome.result.result, state)
            else:
                self.assertIsInstance(outcome.result, Reject)
                self.assertEqual(outcome.result.code, "insufficient")
            self.assertEqual(s.query_state()["acknowledged_until"].ticks, frontier)
            self.assertEqual(s.query_state()["state"], state)
            if cuts:
                frozen = snapshot(s)
                s = resume(s)
                for _ in range(3):
                    self.assertEqual(s.query_delivery(ident(key)), outcome)
                    self.assertEqual(s.pending_outcome(), outcome)
                    s.query_state().clear()
                    s.export_state().clear()
                self.assertEqual(s.process_next(TARGET), outcome)
                self.assertEqual(snapshot(s), frozen)
            ack = s.acknowledge(ident(key))
            self.assertTrue(ack.acknowledged)
            self.assertEqual(ack.result, outcome.result)
            frontier = tick
            if cuts:
                settled = snapshot(s)
                s = resume(s)
                self.assertEqual(s.acknowledge(ident(key)), ack)
                self.assertEqual(snapshot(s), settled)
            self.assertEqual(s.query_state()["acknowledged_until"].ticks, frontier)
        self.assertIsNone(s.process_next(TARGET))
        self.assertEqual(s.query_state()["acknowledged_until"].ticks, frontier)
        s.advance_to(TARGET)
        self.assertEqual(s.query_state()["acknowledged_until"], TARGET)
        return snapshot(s)

    def test_orders_restarts_and_reads(self):
        for order, drop in itertools.product(itertools.permutations(EVENTS), (None, "b", "c")):
            with self.subTest(order=order, drop=drop):
                uninterrupted = self.execute(order, drop, False)
                restarted = self.execute(order, drop, True)
                self.assertEqual(uninterrupted, restarted)


if __name__ == "__main__":
    unittest.main(verbosity=2)
