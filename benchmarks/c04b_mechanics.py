"""Reproducible whole-object mechanical work counts and host observations.

Run with the standard library from any directory. Sources and scenes are built
before timing. Each timed preparation starts from the same immutable snapshot;
this measures neither a long trajectory nor a complete animation loop. The
contact case has one whole moving body and spatially separated static objects.
It is deliberately a sparse scene, not a dense-contact benchmark.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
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

from noyau.interactions import InteractionWorld
from noyau.mechanics import BodyState, UniformAcceleration
from noyau.mechanics_motion import MechanicalWorld, SupportPlane
from noyau.occupancy import Bounds, Occupant, OccupancyIndex


SOURCE_PATHS = (
    "noyau/mechanics.py", "noyau/mechanics_motion.py", "noyau/interactions.py",
    "noyau/motion.py", "noyau/occupancy.py", "benchmarks/c04b_mechanics.py",
)
GRAVITY = UniformAcceleration("benchmark-gravity", (0, 0, -4))


def build_world(count):
    index = OccupancyIndex(Bounds((-16, -16, -16), (128, 24 + 2 * ((count + 39) // 40), 32)))
    index = index.with_occupant(Occupant("mobile", (
        Bounds.from_size((6, 3, 2), at=(0, 0, 2)),
    )))
    for ordinal in range(count - 1):
        index = index.with_occupant(Occupant(f"static-{ordinal:05d}", (
            Bounds.from_size((.5, .5, .5), at=(2 * (ordinal % 40), 16 + 2 * (ordinal // 40), 0)),
        )))
    return MechanicalWorld(InteractionWorld(index), (BodyState("mobile", 2, (4, 0, -4)),),
                           support=SupportPlane("benchmark-boundary", 0))


@contextmanager
def count_queries():
    """Observe public index queries separately from timed/measured executions."""
    counts = {"index_queries": 0}
    original = OccupancyIndex.query

    def observed(index, *args, **kwargs):
        counts["index_queries"] += 1
        return original(index, *args, **kwargs)

    with patch.object(OccupancyIndex, "query", new=observed):
        yield counts


def timing(operation, repeats, rounds):
    for _ in range(5):
        assert operation().accepted
    wall, cpu = [], []
    for _ in range(rounds):
        gc.collect()  # Collection before the batch is outside both measurements.
        start_wall, start_cpu = time.perf_counter(), time.process_time()
        for _ in range(repeats):
            plan = operation()
        elapsed_cpu = time.process_time() - start_cpu
        elapsed_wall = time.perf_counter() - start_wall
        assert plan.accepted
        wall.append(elapsed_wall / repeats)
        cpu.append(elapsed_cpu / repeats)
    return {
        "rounds": rounds,
        "operations_per_round": repeats,
        "aggregation": "median of per-round mean durations, not median of individual latencies",
        "elapsed_time": {"clock": "time.perf_counter", "seconds_per_operation": wall,
                         "median_seconds": statistics.median(wall),
                         "min_seconds": min(wall), "max_seconds": max(wall)},
        "process_cpu_time": {"clock": "time.process_time", "seconds_per_operation": cpu,
                             "median_seconds": statistics.median(cpu),
                             "min_seconds": min(cpu), "max_seconds": max(cpu)},
        "gc_enabled_during_measurement": gc.isenabled(),
        "source_construction_included": False,
        "rendering_included": False,
        "query_instrumentation_included": False,
        "tracemalloc_enabled_during_timing": False,
    }


def python_allocation(operation):
    gc.collect()
    tracemalloc.start()
    baseline, _ = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()
    plan = operation()
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert plan.accepted
    return {
        "scope": "one preparation with the complete returned plan retained; immutable sources already exist",
        "retained_increment_bytes": retained - baseline,
        "peak_increment_bytes": peak - baseline,
        "separate_from_timing": True,
        "process_rss_or_native_memory": False,
    }


def run(count, repeats, rounds):
    world = build_world(count)
    before_stats = world.interactions.index.stats()
    before_items = {item.id: item for item in world.interactions.index.items()}
    original_body = world.body("mobile")

    def contact_operation():
        return world.prepare_step("mobile", 1, max_step=1)

    with count_queries() as contact_counts:
        contact = contact_operation()
    assert contact.accepted
    assert [(segment.kind, segment.delta, segment.fraction) for segment in contact.segments] == [
        ("arrival", (2.0, 0.0, -2.0), .5), ("slide", (2.0, 0.0, 0.0), .5),
    ]
    landed = world.commit(contact)
    after_stats = landed.interactions.index.stats()
    coverage_updates = after_stats["coverage_computations"] - before_stats["coverage_computations"]
    reused = sum(landed.interactions.index.get(identity) is item
                 for identity, item in before_items.items() if identity != "mobile")
    assert coverage_updates == 2 and reused == count - 1
    assert len(landed.interactions.index) == count
    assert len(landed.interactions.index.get("mobile").parts) == 1
    assert landed.interactions.index.get("mobile").parts[0].lower == (4, 0, 0)
    assert landed.body("mobile").velocity == (4, 0, 0)
    assert world.interactions.index.stats() == before_stats
    assert world.body("mobile") is original_body
    assert all(world.interactions.index.get(identity) is item for identity, item in before_items.items())
    assert before_items["mobile"].parts[0].lower == (0, 0, 2)

    # This is a separate declared stationary fixture, not a simulated friction
    # or braking effect. Fresh construction deliberately discards clearance so
    # its first supported step must validate the occupation once.
    rest_source = MechanicalWorld(landed.interactions, (BodyState("mobile", 2),),
                                  support=world.support)
    with count_queries() as first_rest_counts:
        initial_rest = rest_source.prepare_step("mobile", .25, accelerations=(GRAVITY,), max_step=.25)
    assert initial_rest.accepted and initial_rest.resting
    assert first_rest_counts["index_queries"] > 0
    rest = rest_source.commit(initial_rest)
    rest_stats = rest.interactions.index.stats()

    def rest_operation():
        return rest.prepare_step("mobile", .25, accelerations=(GRAVITY,), max_step=.25, max_pair_tests=0)

    with count_queries() as repeated_rest_counts:
        for _ in range(repeats):
            held = rest_operation()
            assert held.accepted and held.resting and held.result is rest
            assert held.segments == () and held.pair_tests == 0
            assert held.reaction.source == world.support.source
            assert held.reaction.vector == (0, 0, 2)
            assert held.step.accelerations == (GRAVITY,)
    assert repeated_rest_counts["index_queries"] == 0
    assert rest.interactions.index.stats() == rest_stats

    unsupported = rest.with_support(None)
    with count_queries() as wake_counts:
        fall = unsupported.prepare_step("mobile", .25, accelerations=(GRAVITY,), max_step=.25)
    assert fall.accepted and not fall.resting and fall.reaction is None
    assert wake_counts["index_queries"] > 0
    assert fall.result.body("mobile").velocity == (0, 0, -1)
    assert fall.result.interactions.index.get("mobile").parts[0].lower == (4, 0, -.25)
    wake_updates = (fall.result.interactions.index.stats()["coverage_computations"]
                    - rest_stats["coverage_computations"])
    assert wake_updates == 1

    measurements = {
        "contact_then_slide": timing(contact_operation, repeats, rounds),
        "validated_supported_rest": timing(rest_operation, repeats, rounds),
    }
    allocations = {"contact_then_slide": python_allocation(contact_operation),
                   "validated_supported_rest": python_allocation(rest_operation)}
    return {
        "increment": "C04b",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                          for name in SOURCE_PATHS},
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(), "shared_host": True,
                        "chromebook_measured": False, "gpu_used": False},
        "objects": count,
        "initial_storage": before_stats,
        "work_counts": {
            "contact_then_slide": {
                "segments": len(contact.segments),
                "coverage_computations": coverage_updates,
                "unchanged_occupants_reused": reused,
                "mobile_occupants": 1, "mobile_parts": 1,
                "mobile_size_metres": [6, 3, 2],
                "final_lower_metres": [4, 0, 0],
                "final_velocity_metres_per_second": list(landed.body("mobile").velocity),
                "support_reaction_newton_seconds": list(contact.reaction.vector),
                "support_source": contact.reaction.source,
                "index_queries": contact_counts["index_queries"],
                "pair_tests": contact.pair_tests,
                "source_snapshot_preserved": True,
            },
            "validated_supported_rest": {
                "initial_validation_index_queries": first_rest_counts["index_queries"],
                "repetitions": repeats,
                "requested_pair_budget": 0,
                "repeated_index_queries": repeated_rest_counts["index_queries"],
                "repeated_pair_tests": 0,
                "repeated_coverage_computations": 0,
                "same_world_and_index_reused": True,
                "gravity_still_explicit": True,
                "reaction_per_step_newton_seconds": [0, 0, 2],
            },
            "support_removed": {
                "index_queries": wake_counts["index_queries"],
                "coverage_computations": wake_updates,
                "final_lower_metres": [4, 0, -.25],
                "final_velocity_metres_per_second": [0, 0, -1],
                "reaction": None,
                "source_snapshot_preserved": True,
            },
        },
        "timing": measurements,
        "python_allocation": allocations,
        "limits": [
            "Sparse fixed input: one moving body and separated stationary occupants, not dense contacts or a population simulation.",
            "Whole-object reuse does not remove copies of dictionaries/references during each moving step.",
            "Every timed preparation reuses its unchanged source; no scene construction, rendering, disk IO, or long-run history is included.",
            "Reported medians aggregate round means; they are not latency percentiles or a frame-rate guarantee.",
            "Elapsed wall time and process CPU time are separate host observations; neither qualifies ARM64 or a Chromebook.",
            "Tracemalloc observes Python allocations with sources preexisting; it does not measure RSS or all native allocations.",
            "The resting case is explicitly initialized with zero velocity after the sliding case; no friction or braking law is inferred.",
            "The support is an explicit infinite plane, not a finite platform, and its reaction does not supply an energy ledger.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if not 2 <= args.count <= 5000 or not 1 <= args.repeats <= 1000 or not 1 <= args.rounds <= 20:
        parser.error("count must be 2..5000, repeats 1..1000, rounds 1..20")
    print(json.dumps(run(args.count, args.repeats, args.rounds), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
