"""Reproduce C02c work/storage counts without a display or timing claims.

Run from the checkout: python3 -B -S benchmarks/c02c_occupancy.py --count 1000
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import platform
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from noyau.occupancy import Bounds, OccupancyIndex, Occupant, OverlapPolicy


def run(count):
    if not 2 <= count <= 10000:
        raise ValueError("count must be between 2 and 10000")
    index = OccupancyIndex(Bounds((-16, -16, -4), (4096, 4096, 64)))
    for number in range(count):
        at = (8 * (number % 32), 8 * (number // 32), 0)
        index = index.with_occupant(Occupant(f"item-{number:05d}", (Bounds.from_size((1, 1, 1), at),)))
    initial = index.stats()
    probe = (Bounds((.25, .25, .25), (.75, .75, .75)),)
    local = index.query(probe)
    assert local.complete and local.ids == ("item-00000",)
    assert local.candidates == local.pair_tests == 1

    changed = index.with_occupant(Occupant("item-00000", (Bounds.from_size((1, 1, 1), (2, 2, 0)),)))
    reused = sum(changed.get(f"item-{number:05d}") is index.get(f"item-{number:05d}")
                 for number in range(1, count))
    assert reused == count - 1
    assert changed.stats()["coverage_computations"] - initial["coverage_computations"] == 1
    assert changed.query(probe).ids == () and index.query(probe).ids == ("item-00000",)
    assert changed.with_occupant(changed.get("item-00000")) is changed
    category_change = changed.with_occupant(Occupant("item-00000", changed.get("item-00000").parts,
                                                    category="service"))
    assert category_change.stats()["coverage_computations"] == changed.stats()["coverage_computations"]

    whole_region = index.query((index.known_bounds,))
    assert whole_region.complete and whole_region.fallback and len(whole_region.ids) == count
    big_bounds = Bounds.from_size((10000, 10000, 100))
    big = OccupancyIndex(Bounds((-1, -1, -1), (10001, 10001, 101)))
    big = big.with_occupant(Occupant("large", (big_bounds,)))
    big_stats = big.stats()
    assert (big_stats["items"], big_stats["buckets"], big_stats["references"], big_stats["large_items"]) == (1, 0, 1, 1)
    assert big.query(probe).ids == ("large",)

    unknown = Occupant("outside", (Bounds.from_size((1, 1, 1), (4095.5, 0, 0)),))
    unknown_decision = index.check(unknown, OverlapPolicy(allow_all=True))
    assert not unknown_decision.allowed and unknown_decision.reason == "unknown_region"
    limited = OccupancyIndex(Bounds((-2, -2, -2), (2, 2, 2)), max_pair_tests=1)
    for identity in ("a", "b"):
        limited = limited.with_occupant(Occupant(identity, (Bounds.from_size((1, 1, 1)),)))
    interrupted = limited.check(Occupant("proposal", probe), OverlapPolicy(allow_all=True))
    assert not interrupted.allowed and interrupted.reason == "budget_exhausted"

    return {
        "increment": "C02c", "python": platform.python_version(), "machine": platform.machine(),
        "instance_count": count, "timing_benchmark": False, "chromebook_measured": False,
        "initial_storage": initial, "local_query": asdict(local),
        "local_update": {"coverage_computations": 1, "other_records_reused": reused,
                         "old_snapshot_preserved": True, "identical_update_reuses_snapshot": True,
                         "category_only_extra_coverage_computations": 0},
        "whole_region_query": {"complete": whole_region.complete, "fallback": whole_region.fallback,
                               "result_count": len(whole_region.ids), "candidates": whole_region.candidates,
                               "pair_tests": whole_region.pair_tests, "bucket_visits": whole_region.bucket_visits},
        "large_object": {"dimensions_metres": [10000, 10000, 100], "parts": 1, **big_stats},
        "unknown_even_when_overlap_allowed": asdict(unknown_decision),
        "budget_even_when_overlap_allowed": asdict(interrupted),
        "limits": ["snapshot updates copy dictionaries of references",
                   "retained old snapshots consume additional memory",
                   "queries examine candidate shapes; results are not memoized",
                   "no native display or frames-per-second measurement"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000)
    args = parser.parse_args()
    print(json.dumps(run(args.count), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
