"""Optional checkpoint exchange for one RouteExecution, without file storage.

Only current state and an active route's definition are exchanged.  Derived
samples, indexes and local preparation tokens are reconstructed or discarded.
Validation establishes current consistency, not a proof of absent history.
"""

from __future__ import annotations

from . import codec
from .contracts import ContractError, parse_integer, require_fields
from .locomotion import _canonical
from .route_execution import RouteExecution, _restore_execution
from .routes import DEFAULT_MAX_STEPS, RoutePlan
from .spatial import Point
from .temporal import Clock, Duration, Instant


WIRE_VERSION = 1


def export_execution(controller: RouteExecution) -> dict:
    """Return a fresh bounded record, without advancing or altering execution."""
    _canonical(type(controller), RouteExecution, "invalid_execution")
    state = controller.state
    result = {"schema": "noyau.route_execution", "version": WIRE_VERSION,
              "clock": controller.clock.to_wire(), "now": state.now.to_wire(),
              "revision": str(state.revision), "mode": state.mode,
              "position": state.position.to_wire(),
              "route": None if state.route is None else state.route.to_wire(),
              "elapsed": None if state.elapsed is None else state.elapsed.to_wire(),
              "arrived_at": None if state.arrived_at is None else state.arrived_at.to_wire()}
    codec.dumps(result)
    return result


def restore_execution(value: object, *, max_steps: int = DEFAULT_MAX_STEPS) -> RouteExecution:
    """Restore current facts in a fresh instance, under this host's budget."""
    codec.dumps(value)
    row = require_fields(value, {"schema", "version", "clock", "now", "revision", "mode",
                                 "position", "route", "elapsed", "arrived_at"}, "route execution")
    if type(row["schema"]) is not str or row["schema"] != "noyau.route_execution":
        raise ContractError("unsupported_schema", "Expected schema noyau.route_execution")
    if type(row["version"]) is not int or row["version"] != WIRE_VERSION:
        raise ContractError("unsupported_version", "Unsupported route execution version")
    route = None if row["route"] is None else RoutePlan.from_wire(row["route"], max_steps=max_steps)
    elapsed = None if row["elapsed"] is None else Duration.from_wire(row["elapsed"])
    arrived = None if row["arrived_at"] is None else Instant.from_wire(row["arrived_at"])
    return _restore_execution(Clock.from_wire(row["clock"]), Instant.from_wire(row["now"]),
                              Point.from_wire(row["position"]), row["mode"],
                              parse_integer(row["revision"], "execution.revision", 0),
                              route, elapsed, arrived, max_steps=max_steps)
