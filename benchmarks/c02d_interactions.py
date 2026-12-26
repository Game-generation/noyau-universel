"""Reproducible whole-object counts and local elapsed-time observations.

Run from the checkout with Python's standard library. The timed operation
prepares a coordinated move from the same immutable source each time; it does
not include scene construction, rendering, disk I/O, or time integration.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import platform
import statistics
import sys
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from noyau.interactions import Capability, InteractionProfile, InteractionWorld
from noyau.occupancy import Bounds, Occupant, OccupancyIndex


def build_world(count):
    index = OccupancyIndex(Bounds((-10, -10, -10), (100 + 4 * count, 10, 10)))
    index = index.with_occupant(Occupant("actor", (Bounds.from_size((.5, .5, .5)),)))
    index = index.with_occupant(Occupant("target", (
        Bounds.from_size((.125, .5, .5), at=(2, 0, 0)),
    )))
    for ordinal in range(count - 2):
        index = index.with_occupant(Occupant(f"static-{ordinal:05d}", (
            Bounds.from_size((1, 1, 1), at=(100 + 4 * ordinal, 0, 0)),
        )))
    return InteractionWorld(index, {
        "actor": InteractionProfile(can_displace=True, can_replace=True, can_penetrate=True),
        "target": InteractionProfile(can_move=False, displace=Capability(True, 2),
                                     replace=Capability(True, 2), penetrate=Capability(True, 2)),
    })


def plan_summary(plan):
    return {"accepted": plan.accepted, "reason": plan.reason, "pair_tests": plan.pair_tests,
            "contacts": [] if plan.motion is None else [asdict(c) for c in plan.motion.contacts],
            "initial_candidates": None if plan.motion is None else plan.motion.candidates,
            "evaluations": [asdict(value) for value in plan.evaluations],
            "changed_ids": sorted({item.id for change in plan.changes
                                   for item in (change.before, change.after) if item is not None})}


def run(count, repeats, rounds):
    world = build_world(count)
    before_stats = world.index.stats()
    before_items = {item.id: item for item in world.index.items()}
    blocked = world.prepare_translation("actor", (3, 0, 0))
    weak = world.prepare_translation("actor", (3, 0, 0), mode="displace", effort=1)
    move = world.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2)
    penetrate = world.prepare_translation("actor", (2, 0, 0), mode="penetrate", effort=2)
    substitute = Occupant("substitute", (Bounds.from_size((.25, .25, .25), at=(2, 2, 0)),))
    replace = world.prepare_translation("actor", (3, 0, 0), mode="replace", effort=2,
                                        replacements={"target": (substitute,)})
    assert not blocked.accepted and not weak.accepted
    assert move.accepted and penetrate.accepted and replace.accepted
    after = world.commit(move)
    unchanged = [identity for identity in before_items if identity not in {"actor", "target"}]
    reused = sum(after.index.get(identity) is before_items[identity] for identity in unchanged)
    assert reused == count - 2
    assert world.index.stats() == before_stats
    assert len(penetrate.result.index) == count
    assert {item.id for item in replace.result.index.items()} == (set(before_items) - {"target"}) | {"substitute"}

    barrier = Occupant("secondary", (Bounds.from_size((1, 1, 1), at=(5, 0, 0)),))
    guarded = world.with_occupant(barrier)
    refused = guarded.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2)
    assert not refused.accepted and not refused.changes and refused.result is None
    assert guarded.index.get("actor") is world.index.get("actor")
    assert guarded.index.get("target") is world.index.get("target")
    exact_budget = world.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2,
                                             max_pair_tests=move.pair_tests)
    below_budget = world.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2,
                                             max_pair_tests=move.pair_tests - 1)
    assert exact_budget.accepted and not below_budget.accepted
    assert below_budget.reason == "budget_exhausted"

    # Warm up before timing; the source snapshot is never replaced.
    for _ in range(5):
        assert world.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2).accepted
    samples = []
    for _ in range(rounds):
        start = time.perf_counter()
        for _ in range(repeats):
            world.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2)
        samples.append((time.perf_counter() - start) / repeats)
    tracemalloc.start()
    traced_plan = world.prepare_translation("actor", (3, 0, 0), mode="displace", effort=2)
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert traced_plan.accepted

    return {
        "increment": "C02d", "python": platform.python_version(), "platform": platform.platform(),
        "machine": platform.machine(), "objects": count, "chromebook_measured": False,
        "initial_storage": before_stats,
        "blocked_crossing": plan_summary(blocked), "insufficient_effort": plan_summary(weak),
        "coordinated_move": plan_summary(move), "penetration": plan_summary(penetrate),
        "explicit_replacement": plan_summary(replace), "secondary_refusal": plan_summary(refused),
        "local_update": {"coverage_computations": after.index.stats()["coverage_computations"] - before_stats["coverage_computations"],
                         "unchanged_occupants_reused": reused, "old_snapshot_preserved": True},
        "shared_budget": {"accepted_at": move.pair_tests, "refused_below": move.pair_tests - 1,
                          "reason_below": below_budget.reason},
        "timing": {"operation": "prepare coordinated move of actor and target",
                   "clock": "time.perf_counter (elapsed wall time, not process CPU time)",
                   "aggregation": "median of per-round mean durations, not median of individual latencies",
                   "rounds": rounds, "operations_per_round": repeats, "seconds_per_operation": samples,
                   "median_seconds": statistics.median(samples), "min_seconds": min(samples), "max_seconds": max(samples),
                   "scene_construction_included": False, "rendering_included": False,
                   "shared_host": True},
        "python_allocation": {"scope": "one prepared move, source constructed before tracing",
                              "retained_bytes": retained, "peak_bytes": peak,
                              "process_rss_or_native_memory": False},
        "limits": ["several immutable dictionary copies can be made per prepared operation",
                   "timing describes this fixed small contact workload on a shared x86_64 host",
                   "no frame-rate, ARM64 or Chromebook qualification",
                   "effort is a score, not consumed energy; no impacts or force integration"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if not 3 <= args.count <= 5000 or not 1 <= args.repeats <= 1000 or not 1 <= args.rounds <= 20:
        parser.error("count must be 3..5000, repeats 1..1000, rounds 1..20")
    print(json.dumps(run(args.count, args.repeats, args.rounds), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
