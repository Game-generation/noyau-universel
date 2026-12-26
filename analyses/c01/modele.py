"""Petit compteur sans dépendance métier, réservé aux essais de la revue."""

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
