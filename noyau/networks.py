"""Deterministic allocation of one resource through a capacity-bounded network.

A network joins ports by links. Each link carries at most ``capacity`` whole
units of the network's single resource during one allocation. The host decides
what an allocation covers (a tick, a minute, a day) and scales capacities to it;
this module has no clock and never remembers what a previous call carried.

Demands are served in their explicit order: an earlier demand is never reduced
to satisfy a later one, although its path may change. Nothing is lost, created,
stored in transit or converted. There is no pressure, voltage, resistance or
delay here: a link is a limit, not a physical law.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType


MAX_QUANTITY = 2 ** 63 - 1
MAX_PORTS = 10_000
MAX_LINKS = 20_000
MAX_DEMANDS = 1_000
MODEL = "ordered-capacity-network/v1"


def _name(value, label):
    if type(value) is not str:
        raise TypeError(f"{label} must be a string")
    if not value or len(value) > 128 or value.strip() != value or not value.isprintable():
        raise ValueError(f"{label} requires 1..128 printable characters without outer spaces")
    return value


def _quantity(value, label):
    if type(value) is not int:
        raise TypeError(f"{label} must be an integer, not a boolean or numeric string")
    if not 0 <= value <= MAX_QUANTITY:
        raise ValueError(f"{label} must be between 0 and {MAX_QUANTITY}")
    return value


@dataclass(frozen=True, slots=True)
class Link:
    """A limit between two ports: a pipe, cable, valve, road or corridor.

    ``one_way`` permits only ``a`` to ``b``. A closed link keeps its identity
    and carries nothing. Damage, material and shape belong to the host.
    """

    id: str
    a: str
    b: str
    capacity: int
    open: bool = True
    one_way: bool = False

    def __post_init__(self):
        for value, label in ((self.id, "link id"), (self.a, "link port"), (self.b, "link port")):
            _name(value, label)
        if self.a == self.b:
            raise ValueError("a link must join two different ports")
        _quantity(self.capacity, "link capacity")
        if type(self.open) is not bool or type(self.one_way) is not bool:
            raise TypeError("open and one_way must be booleans")


@dataclass(frozen=True, slots=True)
class Demand:
    """A quantity wanted at a port. The host maps ``id`` to whoever asked."""

    id: str
    port: str
    quantity: int

    def __post_init__(self):
        _name(self.id, "demand id")
        _name(self.port, "demand port")
        _quantity(self.quantity, "demand quantity")


@dataclass(frozen=True, slots=True)
class Allocation:
    """What one allocation carries; a proposal that changes no stock.

    ``delivered`` is keyed by demand, ``drawn`` by supply port and ``through``
    by link. A negative ``through`` runs from ``b`` to ``a``. Links carrying
    nothing are absent. Paths are valid but not promised to be the shortest.
    """

    delivered: Mapping[str, int]
    drawn: Mapping[str, int]
    through: Mapping[str, int]
    missing: Mapping[str, int]
    model: str = MODEL


@dataclass(frozen=True, slots=True, init=False, eq=False)
class Network:
    """Immutable ports and links for one resource. Build a new one on change."""

    resource: str
    ports: frozenset[str]
    links: Mapping[str, Link]
    _around: Mapping[str, tuple[Link, ...]] = field(repr=False)

    def __init__(self, resource, ports, links=()):
        _name(resource, "network resource")
        if type(ports) not in (tuple, list, set, frozenset) or type(links) not in (tuple, list):
            raise TypeError("ports require a collection and links a tuple or list")
        if len(ports) > MAX_PORTS or len(links) > MAX_LINKS:
            raise ValueError(f"a network accepts at most {MAX_PORTS} ports and {MAX_LINKS} links")
        for port in ports:
            _name(port, "port id")
        known = frozenset(ports)
        if len(known) != len(ports):
            raise ValueError("duplicate port identity")
        by_id = {}
        for link in links:
            if type(link) is not Link:
                raise TypeError("links must contain Link values")
            if link.id in by_id:
                raise ValueError(f"duplicate link identity: {link.id}")
            if link.a not in known or link.b not in known:
                raise ValueError(f"link {link.id} names an undeclared port")
            by_id[link.id] = link
        by_id = dict(sorted(by_id.items()))
        around = {port: [] for port in known}
        for link in by_id.values():
            if link.open and link.capacity:
                around[link.a].append(link)
                around[link.b].append(link)
        for name, value in {
            "resource": resource, "ports": known, "links": MappingProxyType(by_id),
            "_around": MappingProxyType({port: tuple(near) for port, near in around.items()}),
        }.items():
            object.__setattr__(self, name, value)

    def _port(self, port):
        if _name(port, "port id") not in self.ports:
            raise KeyError(port)
        return port

    def reachable(self, port):
        """Ports that something leaving ``port`` can reach, itself included."""
        seen = {self._port(port)}
        waiting = [port]
        while waiting:
            here = waiting.pop()
            for link in self._around[here]:
                if link.a == here:
                    there = link.b
                elif link.one_way:
                    continue
                else:
                    there = link.a
                if there not in seen:
                    seen.add(there)
                    waiting.append(there)
        return frozenset(seen)

    def allocate(self, supplies, demands):
        """Serve ordered demands from ``{port: available}`` within every limit.

        Each demand receives the most it can without reducing an earlier one.
        The order of supplies and links never affects delivered quantities.
        """
        if not isinstance(supplies, Mapping):
            raise TypeError("supplies require a mapping of port to quantity")
        if type(demands) not in (tuple, list):
            raise TypeError("demands require a tuple or list, whose order is the priority")
        if len(demands) > MAX_DEMANDS:
            raise ValueError(f"demands exceed the limit of {MAX_DEMANDS}")
        left = {self._port(port): _quantity(supplies[port], "supply") for port in sorted(supplies)}
        delivered = {}
        for demand in demands:
            if type(demand) is not Demand:
                raise TypeError("demands must contain Demand values")
            self._port(demand.port)
            if demand.id in delivered:
                raise ValueError(f"duplicate demand identity: {demand.id}")
            delivered[demand.id] = 0
        drawn = dict.fromkeys(left, 0)
        flow = {}
        for demand in demands:
            wanted = demand.quantity
            while wanted:
                path, start = self._path(left, flow, demand.port)
                if path is None:
                    break
                moved = min(wanted, left[start], *(self._room(link, forward, flow)
                                                   for link, forward in path))
                for link, forward in path:
                    flow[link.id] = flow.get(link.id, 0) + (moved if forward else -moved)
                left[start] -= moved
                drawn[start] += moved
                delivered[demand.id] += moved
                wanted -= moved
        return Allocation(
            MappingProxyType(delivered), MappingProxyType(drawn),
            MappingProxyType({key: flow[key] for key in sorted(flow) if flow[key]}),
            MappingProxyType({d.id: d.quantity - delivered[d.id] for d in demands
                              if d.quantity > delivered[d.id]}))

    @staticmethod
    def _room(link, forward, flow):
        """What can still be added in this direction, cancelling included."""
        carried = flow.get(link.id, 0)
        if forward:
            return link.capacity - carried
        return carried if link.one_way else link.capacity + carried

    def _path(self, left, flow, target):
        """Shortest route with room, searched from the demand to any supply."""
        onward = {target: None}
        waiting = deque((target,))
        while waiting:
            here = waiting.popleft()
            if left.get(here):
                path, start = [], here
                while onward[here] is not None:
                    link, forward = onward[here]
                    path.append((link, forward))
                    here = link.b if forward else link.a
                return path, start
            for link in self._around[here]:
                forward = link.b == here
                there = link.a if forward else link.b
                if there not in onward and self._room(link, forward, flow):
                    onward[there] = (link, forward)
                    waiting.append(there)
        return None, None
