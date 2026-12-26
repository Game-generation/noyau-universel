"""Local costs of fixed-input move planning, sampling and public formatting.

Each timed proposal reuses identical endpoints, start and rule. Sampling and
formatting reuse one already calculated immutable plan. No positions are
published, no activity is advanced, and no UI, collision or agent runs here.
Operation timings, Python allocations and implementation counters are measured
separately. There is no comparative baseline or target-device qualification.
"""

from __future__ import annotations

import argparse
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

from noyau import codec, locomotion
from noyau.contracts import StableId
from noyau.locomotion import DurationRule, MovePlan, SpeedRule, plan_move
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


SOURCE_PATHS = (
    "noyau/locomotion.py", "noyau/spatial.py", "noyau/temporal.py",
    "noyau/contracts.py", "noyau/values.py", "noyau/codec.py", "noyau/_wire.py",
    "benchmarks/c04c1_locomotion.py",
)


def ident(value):
    return StableId("benchmark", value)


def hashes():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in SOURCE_PATHS}


def timing(operation, repeats, rounds):
    for _ in range(5):
        operation()
    wall, cpu = [], []
    for _ in range(rounds):
        gc.collect()
        start_wall, start_cpu = time.perf_counter(), time.process_time()
        for _ in range(repeats):
            result = operation()
        elapsed_cpu = time.process_time() - start_cpu
        elapsed_wall = time.perf_counter() - start_wall
        assert result is not None
        wall.append(elapsed_wall / repeats)
        cpu.append(elapsed_cpu / repeats)
    return {
        "rounds": rounds,
        "operations_per_round": repeats,
        "aggregation": "median of per-round mean durations, not individual latency percentiles",
        "elapsed_time": {"clock": "time.perf_counter", "seconds_per_operation": wall,
                         "median_seconds": statistics.median(wall)},
        "process_cpu_time": {"clock": "time.process_time", "seconds_per_operation": cpu,
                             "median_seconds": statistics.median(cpu)},
        "gc_enabled_during_measurement": gc.isenabled(),
        "tracemalloc_or_counter_patching_during_timing": False,
    }


def python_allocation(operation):
    gc.collect()
    tracemalloc.start()
    before, _ = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()
    result = operation()
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert result is not None
    return {
        "scope": "one operation with its result retained; immutable sources already exist",
        "retained_increment_bytes": retained - before,
        "peak_increment_bytes": peak - before,
        "separate_from_timing": True,
        "process_rss_or_native_memory": False,
    }


def cases():
    unit = Unit(ident("metre"), ident("length"))

    def point(values):
        return Point(ident("frame"), tuple(map(Fraction, values)), unit)

    exact_clock = Clock(ident("exact-clock"), ident("epoch"), Fraction(1, 10))
    rounded_clock = Clock(ident("rounded-clock"), ident("epoch"), Fraction(1, 4))
    logical_clock = Clock(ident("logical-clock"), ident("epoch"))
    moving_origin = point((Fraction(-1, 2), Fraction(1, 3), 2))
    moving_destination = point((Fraction(3, 2), Fraction(7, 3), -2))
    waiting_point = point((1, 2, 3))
    return (
        ("speed_2d_exact", point((0, 0)), point((3, 4)), exact_clock.instant(100),
         SpeedRule(exact_clock, 2), exact_clock, 112),
        ("speed_2d_rounded", point((0, 0)), point((1, 1)), rounded_clock.instant(100),
         SpeedRule(rounded_clock, 1), rounded_clock, 103),
        ("duration_3d", moving_origin, moving_destination, logical_clock.instant(100),
         DurationRule(logical_clock.duration(12)), logical_clock, 106),
        ("duration_wait_3d", waiting_point, waiting_point, logical_clock.instant(100),
         DurationRule(logical_clock.duration(12)), logical_clock, 106),
    )


def counters(origin, destination, start, rule, clock, active_tick):
    counts = {"duration_square_root_calls": 0, "codec_dumps_calls": 0}
    actual_sqrt, actual_dump = locomotion._ceil_sqrt, codec.dumps

    def counted_sqrt(value):
        counts["duration_square_root_calls"] += 1
        return actual_sqrt(value)

    def counted_dump(value):
        counts["codec_dumps_calls"] += 1
        return actual_dump(value)

    with patch.object(locomotion, "_ceil_sqrt", counted_sqrt), patch.object(codec, "dumps", counted_dump):
        plan = plan_move(origin, destination, start, rule)
        construction = dict(counts)
        counts.update(duration_square_root_calls=0, codec_dumps_calls=0)
        for _ in range(100):
            plan.sample(clock.instant(active_tick))
        sampling = dict(counts)
    assert construction["duration_square_root_calls"] == (1 if type(rule) is SpeedRule else 0)
    assert construction["codec_dumps_calls"] == 1
    assert sampling == {"duration_square_root_calls": 0, "codec_dumps_calls": 0}
    return {
        "instrumentation_outside_timing": True,
        "one_plan_construction": construction,
        "one_hundred_active_samples": sampling,
        "sample_count": 100,
        "scope": "implementation counters for this revision, not a public performance contract",
    }


def sample_record(sample):
    return {
        "at": sample.at.to_wire(), "status": sample.status,
        "progress": {"numerator": str(sample.progress.numerator),
                     "denominator": str(sample.progress.denominator)},
        "position": sample.position.to_wire(),
    }


def run_case(row, repeats, rounds):
    name, origin, destination, start, rule, clock, active_tick = row
    plan = plan_move(origin, destination, start, rule)
    active_at = clock.instant(active_tick)
    pending_at = clock.instant(start.ticks - 1)
    arrived_at = plan.finish
    wire = plan.to_wire()
    source = codec.dumps(wire)
    active = plan.sample(active_at)
    assert active.status == "active"
    assert plan.sample(pending_at).position is origin
    assert plan.sample(arrived_at).position is destination
    assert MovePlan.from_wire(wire) == plan
    expected = active
    for tick in range(plan.finish.ticks, plan.start.ticks - 1, -1):
        plan.sample(clock.instant(tick))
    assert plan.sample(active_at) == expected
    assert codec.dumps(plan.to_wire()) == source

    speed_checks = None
    if type(rule) is SpeedRule:
        squared_distance = sum((right - left) ** 2 for left, right in zip(origin.coordinates, destination.coordinates))
        per_tick = rule.maximum * rule.clock.quantum_seconds
        ticks = plan.duration.ticks
        admissible = squared_distance <= (per_tick * ticks) ** 2
        minimal = ticks == 0 or squared_distance > (per_tick * (ticks - 1)) ** 2
        assert admissible and minimal
        speed_checks = {"maximum_respected_by_squared_metric": admissible,
                        "previous_tick_count_insufficient": minimal}

    definitions = (
        ("construct_plan", lambda: plan_move(origin, destination, start, rule),
         "Construct and validate a fresh proposal from fixed, already constructed inputs; no pose publication."),
        ("sample_active", lambda: plan.sample(active_at),
         "Sample the same active instant of one already calculated plan; includes public Point/MoveSample validation."),
        ("sample_pending", lambda: plan.sample(pending_at),
         "Sample before start, reusing the original endpoint Point."),
        ("sample_arrived", lambda: plan.sample(arrived_at),
         "Sample at finish, reusing the destination Point."),
        ("to_public_record", plan.to_wire,
         "Materialise the input-only public Python record of the existing plan; no JSON encoding."),
        ("encode_public_record", lambda: codec.dumps(plan.to_wire()),
         "Materialise and encode the public plan record as canonical JSON; no file I/O."),
        ("restore_public_record", lambda: MovePlan.from_wire(wire),
         "Validate and recalculate a proposal from an already decoded public record; JSON parsing excluded."),
    )
    timed = {}
    allocations = {}
    for key, operation, description in definitions:
        timed[key] = {"description": description, **timing(operation, repeats, rounds)}
        allocations[key] = python_allocation(operation)
    assert codec.dumps(plan.to_wire()) == source
    return {
        "name": name,
        "inputs": wire,
        "derived": {"duration": plan.duration.to_wire(), "finish": plan.finish.to_wire(),
                    "active_sample": sample_record(active)},
        "checks": {
            "same_source_preserved_after_all_operations": True,
            "sample_independent_of_prior_reverse_order_queries": True,
            "pending_sample_reuses_origin_point": plan.sample(pending_at).position is origin,
            "arrived_sample_reuses_destination_point": plan.sample(arrived_at).position is destination,
            "active_sample_reuses_origin_point": active.position is origin,
            "public_input_round_trip_recomputes_same_plan": True,
            "speed": speed_checks,
        },
        "work_counts": counters(origin, destination, start, rule, clock, active_tick),
        "timing": timed,
        "python_allocation": allocations,
    }


def run(repeats, rounds):
    before = hashes()
    measurements = [run_case(row, repeats, rounds) for row in cases()]
    after = hashes()
    if after != before:
        raise RuntimeError("Sources changed during measurement; rerun after they are stable")
    return {
        "increment": "C04c.1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": after,
        "sources_unchanged_during_measurement": True,
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(), "shared_host": True,
                        "gpu_used": False, "arm64_measured": False, "chromebook_measured": False},
        "measurements": measurements,
        "limits": [
            "Only four fixed prescribed-segment inputs; no complete motor activity, state owner, route search, collision, physics or renderer is measured.",
            "Endpoint, rule and clock construction are outside all clocks; proposal construction, sampling, record materialisation, encoding and restoration have separate measurements.",
            "Each proposal has the same inputs. Each sampled instant and formatted plan is fixed; timings are not a changing-world workload or a throughput guarantee.",
            "Active sampling recomputes its exact interpolation. The unchanged cached duration is reused; no persistent cache of arbitrary sample times is claimed.",
            "Public formatting describes a plan's inputs, not a saved movement owner or a completed migration of a game.",
            "Exact arithmetic costs depend on numeric bit lengths and profile validation; no universal constant-time claim is made.",
            "Elapsed wall time and process CPU time are separate local observations; medians aggregate round means, not individual latency percentiles.",
            "Python allocation observations use tracemalloc separately, with the single returned result retained; process RSS and native memory are not measured.",
            "No comparative baseline, GPU work, ARM64 or Chromebook qualification, frame rate or real-time scheduling guarantee is claimed.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 10000 or not 1 <= args.rounds <= 25:
        parser.error("Require 1..10000 repeats and 1..25 rounds")
    print(json.dumps(run(args.repeats, args.rounds), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
