"""Local operation costs of one route executor, without a retained history.

Route construction, input dates and required reset transitions occur outside
measurement windows. Each window contains one operation; round means include
timer bookkeeping and are deliberately not individual latency percentiles.
Runtime, optional checkpoint export, Python allocations and work counters are
observed separately. This small host measurement is no Chromebook guarantee.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from fractions import Fraction
import gc
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys
import time
import tracemalloc
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from noyau import codec, routes, route_execution_state
from noyau.contracts import StableId
from noyau.locomotion import DurationRule, MovePlan
from noyau.route_execution import RouteExecution
from noyau.routes import MoveTo, RoutePlan, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


SOURCE_PATHS = (
    "noyau/route_execution.py", "noyau/route_execution_state.py",
    "noyau/routes.py", "noyau/locomotion.py", "noyau/spatial.py",
    "noyau/temporal.py", "noyau/contracts.py", "noyau/values.py",
    "noyau/codec.py", "noyau/_wire.py", "benchmarks/c04c3_execution.py",
)
STEP_COUNTS = (1, 16, 256)
TICKS_PER_STEP = 1_000_000


def ident(value):
    return StableId("execution-benchmark", value)


def hashes():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in SOURCE_PATHS}


def source(count):
    clock = Clock(ident("clock"), ident("epoch"), Fraction(1, 4))
    unit = Unit(ident("metre"), ident("length"))

    def point(x, y):
        return Point(ident("frame"), (Fraction(x), Fraction(y)), unit)

    rule = DurationRule(clock.duration(TICKS_PER_STEP))
    x = y = moving = 0
    steps = []
    for index in range(count):
        if index % 4 == 1:
            steps.append(WaitFor(clock.duration(TICKS_PER_STEP)))
        else:
            if moving % 2:
                y += 1
            else:
                x += 1
            moving += 1
            steps.append(MoveTo(point(x, y)))
    return clock, point(0, 0), tuple(steps), rule


def controller(data, *, last=False, paused=False):
    clock, origin, steps, rule = data
    result = RouteExecution(clock, origin, now=clock.instant(100), max_steps=len(steps))
    result.start(steps, rule)
    if last:
        result.advance(clock.instant(100 + (len(steps) - 1) * TICKS_PER_STEP + 1))
    if paused:
        result.pause()
    return result


def operation(data, name):
    """Return untimed preparation and one callable against a live controller."""
    clock, _, steps, rule = data
    execution = controller(data, last=name == "advance_last",
                           paused=name in {"advance_paused", "resume"})
    argument = [execution.state.now]

    def prepare():
        if name.startswith("advance_") and name != "advance_same_date":
            argument[0] = clock.instant(execution.state.now.ticks + 1)
        elif name == "pause":
            execution.resume()
        elif name == "resume":
            execution.pause()
        elif name == "stop" and execution.state.mode != "running":
            execution.start(steps, rule)

    if name == "state_read":
        action = lambda: execution.state
    elif name.startswith("advance_"):
        action = lambda: execution.advance(argument[0])
    elif name in {"pause", "resume", "stop"}:
        action = getattr(execution, name)
    elif name == "export_checkpoint":
        action = lambda: route_execution_state.export_execution(execution)
    else:
        raise ValueError(name)
    return execution, prepare, action


def timing(prepare, action, repeats, rounds):
    prepare()
    action()
    wall, cpu = [], []
    for _ in range(rounds):
        gc.collect()
        total_wall = total_cpu = 0.0
        for _ in range(repeats):
            prepare()
            start_wall, start_cpu = time.perf_counter(), time.process_time()
            result = action()
            end_cpu, end_wall = time.process_time(), time.perf_counter()
            total_wall += end_wall - start_wall
            total_cpu += end_cpu - start_cpu
            del result  # The host retains only the controller's current snapshot.
        wall.append(total_wall / repeats)
        cpu.append(total_cpu / repeats)
    return {
        "rounds": rounds, "operations_per_round": repeats,
        "aggregation": "median of per-round mean durations, not individual latency percentiles",
        "window": "one action call; setup, route building, date creation and previous-result disposal excluded",
        "timer_overhead": "not subtracted; wall windows also include two process_time readings",
        "elapsed_time": {"clock": "time.perf_counter", "seconds_per_operation": wall,
                         "median_seconds": statistics.median(wall)},
        "process_cpu_time": {"clock": "time.process_time", "seconds_per_operation": cpu,
                             "median_seconds": statistics.median(cpu)},
        "gc_enabled_during_measurement": gc.isenabled(),
        "tracemalloc_or_counter_patching_during_timing": False,
    }


def python_allocation(prepare, action):
    prepare()
    gc.collect()
    tracemalloc.start()
    before, _ = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()
    result = action()
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert result is not None
    return {
        "scope": "one operation; current controller and returned result retained; setup excluded",
        "retained_increment_bytes": retained - before,
        "peak_increment_bytes": peak - before,
        "separate_from_timing": True, "process_rss_or_native_memory": False,
    }


def counted(action, repeats):
    counts = dict.fromkeys(("segment_constructions", "segment_samples", "route_index_searches",
                           "route_exports", "checkpoint_exports", "codec_dumps_calls", "codec_loads_calls"), 0)
    targets = ((MovePlan, "__init__", "segment_constructions"),
               (MovePlan, "sample", "segment_samples"),
               (routes, "bisect_right", "route_index_searches"),
               (RoutePlan, "to_wire", "route_exports"),
               (route_execution_state, "export_execution", "checkpoint_exports"),
               (codec, "dumps", "codec_dumps_calls"),
               (codec, "loads", "codec_loads_calls"))

    def wrapped(original, key):
        def observe(*args, **kwargs):
            counts[key] += 1
            return original(*args, **kwargs)
        return observe

    with ExitStack() as stack:
        for owner, attribute, key in targets:
            stack.enter_context(patch.object(owner, attribute, wrapped(getattr(owner, attribute), key)))
        for _ in range(repeats):
            result = action()
            assert result is not None
    return {"operations": repeats, **counts}


def counters(data):
    clock = data[0]
    result = {}
    for name in ("state_read", "advance_same_date", "advance_first", "advance_last",
                 "advance_paused", "pause", "resume", "stop", "export_checkpoint"):
        execution, prepare, action = operation(data, name)
        prepare()
        before = execution.state
        old_route = before.route
        if name in {"advance_first", "advance_last", "advance_paused"}:
            def action():
                return execution.advance(clock.instant(execution.state.now.ticks + 1))
        repetitions = 100 if name.startswith("advance_") or name == "state_read" else 1
        counts = counted(action, repetitions)
        if name != "export_checkpoint":
            assert all(counts[key] == 0 for key in (
                "segment_constructions", "route_exports", "checkpoint_exports",
                "codec_dumps_calls", "codec_loads_calls"))
        if name in {"advance_first", "advance_last"}:
            assert counts["segment_samples"] == counts["route_index_searches"] == repetitions
        else:
            assert counts["segment_samples"] == counts["route_index_searches"] == 0
        if name in {"state_read", "advance_same_date", "export_checkpoint"}:
            assert execution.state is before
        if name == "stop":
            assert execution.state.route is None and execution.state.mode == "stopped"
        else:
            assert execution.state.route is old_route
        if name in {"pause", "resume", "advance_paused"}:
            assert execution.state.position is before.position
            assert execution.state.elapsed is before.elapsed
        result[name] = counts
    return {"instrumentation_outside_timing": True,
            "scope": "implementation counters for this revision, not a public performance contract",
            "observations": result,
            "same_date_noop_reuses_snapshot": True,
            "resume_reuses_identical_route_and_current_position": True,
            "runtime_exports_and_new_segment_constructions": 0}


def retained_current_state():
    observations = []
    for updates in (10, 1000, 10000):
        data = source(1)
        execution = controller(data)
        route = execution.state.route
        # All input dates exist before tracing. Old snapshots and prepared
        # plans are deliberately not stored by the host of this experiment.
        dates = tuple(data[0].instant(100 + i) for i in range(1, updates + 1))
        gc.collect()
        tracemalloc.start()
        before, _ = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()
        for at in dates:
            execution.advance(at)
        gc.collect()
        retained, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert execution.state.route is route
        assert execution.state.revision == updates + 1
        assert execution.state.position.coordinates == (Fraction(updates, TICKS_PER_STEP), 0)
        observations.append({"updates": updates, "retained_increment_bytes": retained - before,
                             "peak_increment_bytes": peak - before,
                             "final_revision": str(execution.state.revision)})
    return {
        "scope": "one prebuilt moving route; input dates prebuilt; no old snapshot, command or plan retained by host",
        "route_reused": True, "current_position_checked_independently": True,
        "separate_from_timing": True, "process_rss_or_native_memory": False,
        "observations": observations,
        "interpretation": "bounded-workload observations only; external callers may intentionally retain old snapshots",
    }


def run_case(count, samples, rounds):
    data = source(count)
    definitions = (
        ("state_read", samples, "Read the current immutable snapshot; no time change."),
        ("advance_same_date", samples, "Prepare and commit a same-date no-op; retain the exact snapshot."),
        ("advance_first", samples, "Advance one tick while still inside the first moving segment."),
        ("advance_last", samples, "Advance one tick inside the last moving segment, without evaluating preceding segments."),
        ("advance_paused", samples, "Advance one wall-clock tick while consumed route time and position stay frozen."),
        ("pause", samples, "Pause a running route at its current date; reset by untimed resume before each observation."),
        ("resume", samples, "Resume a paused route at its current date; reset by untimed pause before each observation."),
        ("stop", min(samples, 4), "Stop at the current date and release the active route; rebuild before the next timer starts."),
        ("export_checkpoint", min(samples, 2), "Materialise and validate an optional checkpoint, including the route definition and codec budget checks; no file I/O."),
    )
    timed, allocated = {}, {}
    for name, repeats, description in definitions:
        execution, prepare, action = operation(data, name)
        route = execution.state.route
        timed[name] = {"description": description, **timing(prepare, action, repeats, rounds)}
        allocated[name] = python_allocation(prepare, action)
        if name != "stop":
            assert execution.state.route is route
    execution = controller(data)
    before = execution.state
    wire = route_execution_state.export_execution(execution)
    encoded = codec.dumps(wire)
    restored = route_execution_state.restore_execution(wire, max_steps=count)
    assert restored.state == before
    assert execution.state is before
    return {
        "step_count": count, "move_count": sum(type(step) is MoveTo for step in data[2]),
        "wait_count": sum(type(step) is WaitFor for step in data[2]),
        "optional_export": {"bytes": len(encoded.encode("utf-8")),
                            "checkpoint_sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
                            "roundtrip_current_state_equal": True,
                            "keys": sorted(wire)},
        "timing": timed, "python_allocation": allocated, "work_counts": counters(data),
    }


def run(samples, rounds):
    before = hashes()
    measurements = [run_case(count, samples, rounds) for count in STEP_COUNTS]
    memory = retained_current_state()
    after = hashes()
    if before != after:
        raise RuntimeError("Sources changed during measurement; rerun after they are stable")
    return {
        "increment": "C04c.3", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": after, "sources_unchanged_during_measurement": True,
        "reproduce": f"python3 benchmarks/c04c3_execution.py --samples {samples} --rounds {rounds}",
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(), "shared_host": True, "gpu_used": False,
                        "arm64_measured": False, "chromebook_measured": False},
        "fixture": {"step_counts": list(STEP_COUNTS), "start_tick": 100,
                    "quantum_seconds": "1/4", "coordinate_unit": "metre",
                    "duration_per_step_ticks": TICKS_PER_STEP,
                    "recipe": "Each index i with i % 4 == 1 waits; other steps move one metre, alternating +x and +y by moving-step count. One DurationRule is shared by moves. Every step lasts the same declared duration.",
                    "long_duration_reason": "Allow all timed one-tick advances to stay inside the selected segment without route rebuilding.",
                    "preparation_excluded_from_all_timings": True},
        "measurements": measurements, "retained_current_state": memory,
        "limits": [
            "Three prescribed routes and one executor at a time; no obstacles, collision admission, path search, force integration, population or rendering.",
            "Inputs and routes are built before timed calls. Resume reuses the active route; the untimed reset for repeated stops builds a route again.",
            "Each window measures one call and includes timer bookkeeping; very small read/no-op costs are especially sensitive to that overhead.",
            "Wall time and process CPU time are separate local observations. Medians aggregate round means, not individual latency percentiles.",
            "Exact rational arithmetic and route-search costs depend on values and route size; this sample is not a universal complexity or frame-rate claim.",
            "Instrumentation and tracemalloc run separately. Python allocations exclude prebuilt sources and are not process RSS or native memory.",
            "The memory experiment deliberately retains no old snapshots or plans. A host that stores them will consume additional memory.",
            "Checkpoints are explicitly requested. There is no automatic export, storage, transport replay log or game-wide checkpoint in the measured runtime.",
            "No comparative baseline, ARM64/Chromebook qualification, GPU work or real-time scheduling is measured.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=128)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.samples <= 1000 or not 1 <= args.rounds <= 5:
        parser.error("Require 1..1000 samples and 1..5 rounds")
    print(json.dumps(run(args.samples, args.rounds), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
