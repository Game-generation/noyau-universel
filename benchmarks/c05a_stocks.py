"""Reproducible exact-stock work counts and local preparation observations.

Each timed call prepares the same one-unit transfer from an unchanged source.
Construction, aggregate-oracle checks, publication, rendering and persistence
are excluded. Sharing unchanged values does not remove the O(number of bins)
copy of the reference mapping. No total constant-cost update is claimed.
"""

from __future__ import annotations

import argparse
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


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from noyau.stocks import ResourceKind, StockBin, StockBook, Transfer


RESOURCE = "counted-resource/v1"
SOURCE_PATHS = ("noyau/stocks.py", "benchmarks/c05a_stocks.py")


def build_book(count):
    quantities = (1000, 0) + (10,) * (count - 2)
    bins = tuple(StockBin(f"bin-{ordinal:05d}", RESOURCE, quantity, 1000)
                 for ordinal, quantity in enumerate(quantities))
    return StockBook((ResourceKind(RESOURCE, "unit"),), bins)


def timing(operation, repeats, rounds):
    for _ in range(5):
        assert operation().accepted
    wall, cpu = [], []
    for _ in range(rounds):
        gc.collect()
        start_wall, start_cpu = time.perf_counter(), time.process_time()
        for _ in range(repeats):
            plan = operation()
        elapsed_cpu = time.process_time() - start_cpu
        elapsed_wall = time.perf_counter() - start_wall
        assert plan.accepted
        wall.append(elapsed_wall / repeats)
        cpu.append(elapsed_cpu / repeats)
    return {
        "operation": "prepare one unit from bin-00000 to bin-00001, including Transfer validation",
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
        "aggregate_oracle_included": False,
        "commit_included": False,
        "rendering_or_persistence_included": False,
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
        "scope": "one preparation with complete returned plan retained; immutable source already exists",
        "retained_increment_bytes": retained - baseline,
        "peak_increment_bytes": peak - baseline,
        "separate_from_timing": True,
        "process_rss_or_native_memory": False,
    }


def run(count, repeats, rounds):
    source = build_book(count)
    before = dict(source.bins)
    before_quantities = {identity: value.quantity for identity, value in before.items()}
    oracle_before = sum(before_quantities.values())
    assert source.total(RESOURCE) == oracle_before

    def operation():
        return source.prepare_transfer("bin-00000", "bin-00001", 1)

    plan = operation()
    assert plan.accepted and len(plan.changes) == 2
    result = source.commit(plan)
    changed = tuple(identity for identity, value in before.items() if result.bin(identity) is not value)
    reused = sum(result.bin(identity) is value for identity, value in before.items())
    assert changed == ("bin-00000", "bin-00001") and reused == count - 2
    assert result.bin("bin-00000").quantity == 999
    assert result.bin("bin-00001").quantity == 1
    assert result.revision == source.revision + 1
    assert result.kinds is source.kinds
    assert result._totals is source._totals  # Measured implementation sharing, not a public mutation port.
    assert result.bins is not source.bins
    oracle_after = sum(value.quantity for value in result.bins.values())
    assert result.total(RESOURCE) == oracle_after == oracle_before
    assert all(source.bin(identity) is value for identity, value in before.items())
    assert {identity: value.quantity for identity, value in source.bins.items()} == before_quantities

    requests = (Transfer("bin-00000", "bin-00001", 1),
                Transfer("bin-00001", "bin-00002", 1),
                Transfer("bin-00001", "bin-00000", 1))
    refused = source.prepare_transfers(requests)
    assert not refused.accepted and refused.reason == "insufficient_stock" and refused.failed_at == 2
    assert refused.result is None and refused.changes == () and refused.transfers == requests
    assert all(source.bin(identity) is value for identity, value in before.items())

    cycle_requests = (Transfer("bin-00000", "bin-00001", 1),
                      Transfer("bin-00001", "bin-00000", 1))
    cycle = source.prepare_transfers(cycle_requests)
    assert cycle.accepted and cycle.result is source and cycle.changes == ()
    assert cycle.transfers == cycle_requests
    assert source.commit(cycle) is source and source.revision == 0

    measurements = timing(operation, repeats, rounds)
    allocations = python_allocation(operation)
    return {
        "increment": "C05a",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                          for name in SOURCE_PATHS},
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(), "shared_host": True,
                        "chromebook_measured": False, "gpu_used": False},
        "bins": count,
        "resource": RESOURCE,
        "unit": "unit",
        "work_counts": {
            "one_unit_transfer": {
                "changed_bin_values": len(changed),
                "changed_ids": list(changed),
                "unchanged_bin_values_reused": reused,
                "resource_definition_mapping_shared": result.kinds is source.kinds,
                "total_cache_mapping_shared": result._totals is source._totals,
                "bin_reference_mapping_copied": result.bins is not source.bins,
                "source_snapshot_preserved": True,
                "revision_increment": result.revision - source.revision,
            },
            "aggregate_oracle_outside_timing": {
                "before_sum": oracle_before,
                "after_sum": oracle_after,
                "cached_before": source.total(RESOURCE),
                "cached_after": result.total(RESOURCE),
                "conserved_exactly": True,
            },
            "late_refusal": {
                "requested_transfers": len(refused.transfers),
                "failed_at_zero_based": refused.failed_at,
                "reason": refused.reason,
                "result": None,
                "published_changes": len(refused.changes),
                "source_snapshot_preserved": True,
            },
            "valid_cycle": {
                "transfers_preserved": len(cycle.transfers),
                "net_changes": len(cycle.changes),
                "same_snapshot_reused": cycle.result is source,
                "same_revision": cycle.result.revision == source.revision,
            },
        },
        "timing": measurements,
        "python_allocation": allocations,
        "limits": [
            "One same-resource one-unit transfer between two bins; not a network, manufacturing or contention simulation.",
            "Unchanged StockBin values and conserved totals are shared, but the bin-reference dictionary is copied with cost depending on all bins.",
            "Every timed preparation reuses the same immutable source; construction, sum-oracle checks, commit, rendering and persistence are excluded.",
            "Medians aggregate round means, not individual latency percentiles; no frame rate or throughput guarantee follows.",
            "Elapsed wall time and process CPU time are separate observations on this shared x86_64 host; ARM64 and Chromebook were not measured.",
            "Tracemalloc observes Python allocations with sources preexisting; no RSS or complete native-memory measurement is claimed.",
            "Local prepared plans do not provide durable replay prevention, reservations or transactions across distinct owners.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=1000)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if not 3 <= args.count <= 10000 or not 1 <= args.repeats <= 10000 or not 1 <= args.rounds <= 20:
        parser.error("count must be 3..10000, repeats 1..10000, rounds 1..20")
    print(json.dumps(run(args.count, args.repeats, args.rounds), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
