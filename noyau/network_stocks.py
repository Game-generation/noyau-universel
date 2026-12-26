"""Optional bridge: move C05a stocks through an F05 capacity network.

The stock book stays the only owner of quantities. This module reads it, asks
the network what can pass, and prepares one ordinary all-or-nothing StockPlan.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .networks import Allocation, Demand, Network
from .stocks import StockBook, StockPlan, Transfer


@dataclass(frozen=True, slots=True)
class Delivery:
    """Quantity wanted by a bin attached to a port."""

    bin: str
    port: str
    quantity: int


@dataclass(frozen=True, slots=True)
class NetworkTransfer:
    """The network's answer and the matching stock proposal, still uncommitted."""

    allocation: Allocation
    plan: StockPlan


def prepare_delivery(network, book, sources, deliveries):
    """Prepare deliveries, in priority order, from ``{port: bin}`` sources.

    A delivery is limited by stock, links and free room in its bin. Partial
    delivery is a normal outcome, readable in ``allocation.missing`` against
    the quantity that fits. A bin plays one role and appears once.
    """
    if type(network) is not Network or type(book) is not StockBook:
        raise TypeError("a Network and a StockBook are required")
    if not isinstance(sources, Mapping) or type(deliveries) not in (tuple, list):
        raise TypeError("sources require a mapping and deliveries a tuple or list")
    if any(type(delivery) is not Delivery for delivery in deliveries):
        raise TypeError("deliveries must contain Delivery values")
    names = [*sources.values(), *(delivery.bin for delivery in deliveries)]
    if len(set(names)) != len(names):
        raise ValueError("a bin may appear only once, as a source or as a delivery")
    for name in names:
        if book.bin(name).resource != network.resource:
            raise ValueError(f"bin {name} does not hold {network.resource}")
    demands = []
    for delivery in deliveries:
        wanted = Demand(delivery.bin, delivery.port, delivery.quantity)
        room = book.bin(delivery.bin).capacity - book.bin(delivery.bin).quantity
        demands.append(Demand(wanted.id, wanted.port, min(wanted.quantity, room)))
    allocation = network.allocate(
        {port: book.bin(name).quantity for port, name in sources.items()}, demands)
    # The resource is interchangeable, so any pairing of draws and arrivals is exact.
    transfers = []
    draws = [[sources[port], amount] for port, amount in allocation.drawn.items() if amount]
    for target, amount in allocation.delivered.items():
        while amount:
            source = draws[-1]
            moved = min(amount, source[1])
            transfers.append(Transfer(source[0], target, moved))
            amount -= moved
            source[1] -= moved
            if not source[1]:
                draws.pop()
    return NetworkTransfer(allocation, book.prepare_transfers(transfers))
