"""Local costs of fixed routes, direct samples and optional definition export.

Each source is already built before timing. A supplied route is constructed
as a whole, then separate operations query its first/last segment, format a
definition, encode a prepared record or rebuild the derived segment index.
No simulation activity, obstacle, position publication, journal or file I/O
is part of these operations. Timing, Python allocations and work counters are
separate observations; none qualifies a game loop or a target Chromebook.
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

from noyau import codec, locomotion, routes
from noyau.contracts import ContractError, StableId
from noyau.locomotion import MovePlan, SpeedRule
from noyau.routes import MoveTo, RoutePlan, WaitFor, plan_route
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


SOURCE_PATHS = (
    "noyau/routes.py", "noyau/locomotion.py", "noyau/spatial.py",
    "noyau/temporal.py", "noyau/contracts.py", "noyau/values.py",
    "noyau/codec.py", "noyau/_wire.py", "benchmarks/c04c2_routes.py",
)
STEP_COUNTS = (1, 16, 256, 1024)


def ident(value):
    return StableId("route-benchmark", value)


def hashes():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in SOURCE_PATHS}


def timing(operation, repeats, rounds):
    operation()  # One untimed warmup; large builds are not warmed up repeatedly.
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
        "rounds": rounds, "operations_per_round": repeats,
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
        "separate_from_timing": True, "process_rss_or_native_memory": False,
    }


def source(count):
    """Fixed stair-shaped path: 3 moving steps and 1 wait per four steps."""
    clock = Clock(ident("clock"), ident("epoch"), Fraction(1, 4))
    unit = Unit(ident("metre"), ident("length"))

    def point(x, y):
        return Point(ident("frame"), (Fraction(x), Fraction(y)), unit)

    origin = point(0, 0)
    common = SpeedRule(clock, 4)
    x = y = 0
    steps = []
    move_count = 0
    for index in range(count):
        if index % 4 == 1:
            steps.append(WaitFor(clock.duration(2)))
        else:
            if move_count % 2:
                y += 4
            else:
                x += 4
            move_count += 1
            steps.append(MoveTo(point(x, y)))
    return origin, tuple(steps), clock.instant(100), common, clock


def sample_record(sample):
    def fraction_record(value):
        return None if value is None else {"numerator": str(value.numerator),
                                          "denominator": str(value.denominator)}

    return {"at": sample.at.to_wire(), "status": sample.status,
            "position": sample.position.to_wire(), "progress": fraction_record(sample.progress),
            "step_index": sample.step_index, "step_progress": fraction_record(sample.step_progress)}


def counters(origin, steps, start, common, clock):
    keys = ("segment_constructions", "segment_samples", "duration_square_root_calls",
            "codec_dumps_calls", "codec_loads_calls", "route_exports", "index_searches", "index_probes")
    counts = dict.fromkeys(keys, 0)
    initial = MovePlan.__init__
    actual_sample = MovePlan.sample
    actual_sqrt, actual_dump, actual_load = locomotion._ceil_sqrt, codec.dumps, codec.loads
    actual_export, actual_bisect = RoutePlan.to_wire, routes.bisect_right

    def counted_init(self, *args, **kwargs):
        counts["segment_constructions"] += 1
        initial(self, *args, **kwargs)

    def counted_sample(self, at):
        counts["segment_samples"] += 1
        return actual_sample(self, at)

    def counted_sqrt(value):
        counts["duration_square_root_calls"] += 1
        return actual_sqrt(value)

    def counted_dump(value):
        counts["codec_dumps_calls"] += 1
        return actual_dump(value)

    def counted_load(value):
        counts["codec_loads_calls"] += 1
        return actual_load(value)

    def counted_export(self):
        counts["route_exports"] += 1
        return actual_export(self)

    def counted_bisect(values, at):
        counts["index_searches"] += 1

        class IndexView:
            def __len__(self):
                return len(values)

            def __getitem__(self, index):
                counts["index_probes"] += 1
                return values[index]

        # The instrumented view is used only here, never in the timing runs.
        answer = actual_bisect(IndexView(), at)
        assert answer == actual_bisect(values, at)
        return answer

    sampled = {}
    with patch.object(MovePlan, "__init__", counted_init), patch.object(MovePlan, "sample", counted_sample), \
            patch.object(locomotion, "_ceil_sqrt", counted_sqrt), patch.object(codec, "dumps", counted_dump), \
            patch.object(codec, "loads", counted_load), patch.object(RoutePlan, "to_wire", counted_export), \
            patch.object(routes, "bisect_right", counted_bisect):
        plan = plan_route(origin, steps, start, common, max_steps=len(steps))
        construction = dict(counts)
        assert construction["segment_constructions"] == len(steps)
        assert construction["duration_square_root_calls"] == sum(type(s) is MoveTo for s in steps)
        assert construction["codec_dumps_calls"] == len(steps) + sum(type(s) is WaitFor for s in steps)
        assert construction["route_exports"] == 0
        queries = {"first": clock.instant(plan.segments[0].start.ticks + 1),
                   "last": clock.instant(plan.segments[-1].start.ticks + 1)}
        for name, at in queries.items():
            counts.update(dict.fromkeys(keys, 0))
            for _ in range(100):
                plan.sample(at)
            result = dict(counts)
            assert result["segment_samples"] == 100
            assert result["index_searches"] == 100
            assert 0 < result["index_probes"] <= 100 * len(steps).bit_length()
            assert all(result[key] == 0 for key in (
                "segment_constructions", "duration_square_root_calls", "codec_dumps_calls",
                "codec_loads_calls", "route_exports"))
            sampled[name] = result
    return {
        "instrumentation_outside_timing": True,
        "one_route_construction": construction,
        "one_hundred_samples": sampled,
        "index_probes_instrumentation": "bisect on a sequence view of the same cached tuple; result cross-checked against the tuple",
        "scope": "implementation counters for this revision, not a public performance contract",
    }


def run_case(count, builds, samples, rounds):
    origin, steps, start, common, clock = source(count)

    def construct():
        return plan_route(origin, steps, start, common, max_steps=count)

    plan = construct()
    first_at = clock.instant(plan.segments[0].start.ticks + 1)
    last_at = clock.instant(plan.segments[-1].start.ticks + 1)
    pending_at, arrived_at = clock.instant(start.ticks - 1), plan.finish
    before = plan.sample(last_at)
    assert before.status == "moving"
    assert plan.sample(pending_at).position is origin
    assert plan.sample(arrived_at).position is plan.destination
    indices = sorted({0, count // 2, count - 1}, reverse=True)
    for index in indices:
        plan.sample(clock.instant(plan.segments[index].start.ticks))
    assert plan.sample(last_at) == before
    assert plan.steps is steps
    assert all(segment.rule is common for segment, step in zip(plan.segments, steps) if type(step) is MoveTo)
    assert all(segment.origin is segment.destination for segment, step in zip(plan.segments, steps) if type(step) is WaitFor)

    export = {"requested_explicitly": True}
    try:
        wire = plan.to_wire()
    except ContractError as error:
        wire = None
        export.update(status="refused", error_code=error.code,
                      runtime_still_usable=plan.sample(last_at) == before,
                      no_export_or_restore_timing="No successful portable record exists for this input")
        assert plan.sample(last_at) == before
    else:
        encoded = codec.dumps(wire)
        restored = RoutePlan.from_wire(wire, max_steps=count)
        assert restored == plan and restored.sample(last_at) == before
        export.update(status="accepted", bytes=len(encoded.encode("utf-8")),
                      definition_sha256=hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
                      restored_definition_and_samples_match=True,
                      no_derived_fields=set(wire) == {"schema", "version", "origin", "start", "rule", "steps"})

    definitions = [
        ("construct_route", construct, builds,
         "Prepare all segments and the temporal index from fixed inputs; includes existing per-segment validation encodings, no global route export."),
        ("sample_first", lambda: plan.sample(first_at), samples,
         "Sample the first moving segment of an already prepared route; includes exact Point and view validation."),
        ("sample_last", lambda: plan.sample(last_at), samples,
         "Sample the last moving segment directly; previous segments are not evaluated."),
        ("sample_pending", lambda: plan.sample(pending_at), samples,
         "Read before start; reuse the supplied origin Point without searching the route."),
        ("sample_arrived", lambda: plan.sample(arrived_at), samples,
         "Read at arrival; reuse the destination Point without searching the route."),
    ]
    if count > 1:
        wait_at = clock.instant(plan.segments[1].start.ticks + 1)
        assert plan.sample(wait_at).status == "waiting"
        definitions.append(("sample_waiting", lambda: plan.sample(wait_at), samples,
                            "Read a declared wait; interpolate no spatial displacement and retain the waiting point."))
    if wire is not None:
        definitions.extend((
            ("export_definition", plan.to_wire, builds,
             "Materialise the input-only definition and validate its complete codec budget, including the validation encoding inside to_wire; no file I/O."),
            ("encode_prepared_definition", lambda: codec.dumps(wire), builds,
             "Validate and encode an already prepared plain record; excludes route construction and definition materialisation."),
            ("restore_predecoded_definition", lambda: RoutePlan.from_wire(wire, max_steps=count), builds,
             "Validate an already decoded record and rebuild every derived segment and index; JSON parsing excluded."),
        ))
    timed, allocated = {}, {}
    for name, operation, repeats, description in definitions:
        timed[name] = {"description": description, **timing(operation, repeats, rounds)}
        allocated[name] = python_allocation(operation)
    assert plan.sample(last_at) == before
    return {
        "step_count": count, "move_count": sum(type(s) is MoveTo for s in steps),
        "wait_count": sum(type(s) is WaitFor for s in steps),
        "derived": {"duration": plan.duration.to_wire(), "finish": plan.finish.to_wire(),
                    "first_sample": sample_record(plan.sample(first_at)), "last_sample": sample_record(before)},
        "checks": {"source_steps_reused_as_immutable_tuple": plan.steps is steps,
                   "common_rule_reused_for_moves": True, "waits_reuse_preceding_point": True,
                   "last_sample_unchanged_after_other_queries_and_operations": True,
                   "pending_and_arrived_reuse_endpoints": True},
        "optional_export": export, "work_counts": counters(origin, steps, start, common, clock),
        "timing": timed, "python_allocation": allocated,
    }


def run(builds, samples, rounds):
    before = hashes()
    measurements = [run_case(count, builds, samples, rounds) for count in STEP_COUNTS]
    after = hashes()
    if before != after:
        raise RuntimeError("Sources changed during measurement; rerun after they are stable")
    return {
        "increment": "C04c.2", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": after, "sources_unchanged_during_measurement": True,
        "reproduce": f"python3 benchmarks/c04c2_routes.py --builds {builds} --samples {samples} --rounds {rounds}",
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(), "shared_host": True, "gpu_used": False,
                        "arm64_measured": False, "chromebook_measured": False},
        "fixture": {
            "step_counts": list(STEP_COUNTS), "start_tick": 100, "quantum_seconds": "1/4",
            "coordinate_unit": "metre", "maximum_speed": "4/1",
            "recipe": "For each step index i: if i % 4 == 1, wait 2 ticks. Otherwise move 4 metres, alternating +x and +y by moving-step count, using one shared SpeedRule. Origin is (0,0).",
            "source_construction_excluded_from_all_timings": True,
            "host_max_steps": "set explicitly to the supplied step count; absent from exported definition",
        },
        "measurements": measurements,
        "limits": [
            "Only four fixed routes are measured; no path search, activity execution, obstacle admission, force integration, simulation population or rendering is included.",
            "Construction prepares the full route and retains its per-segment derived data. It is not incremental and still encodes local segment values for their existing validation.",
            "Each sampled instant is fixed. These are operation costs, not a changing-world workload, end-to-end throughput, or a frame-rate guarantee.",
            "Binary-search work counters are separate from timings; the probe view measures lookups against the same tuple values and cross-checks the resulting index.",
            "The four route sizes do not prove universal constant-time sampling. Search depth and exact arithmetic bit lengths still matter.",
            "Export is optional. Only accepted exports have encoding/restoration timings; a refused export leaves the live route consultable and is reported explicitly.",
            "Formatting contains supplied definitions, not an executing movement owner, a journal or a complete game checkpoint. Omitting derived samples is not permission to discard unrelated authoritative game state.",
            "Elapsed wall time and process CPU time are separate local observations; medians aggregate round means, not individual latency percentiles.",
            "Tracemalloc observes Python allocations separately with one returned result retained, excluding prebuilt source objects; it does not measure process RSS or native memory.",
            "There is no comparative baseline, ARM64/Chromebook qualification, GPU work, real-time scheduling or universal performance claim.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--builds", type=int, default=1)
    parser.add_argument("--samples", type=int, default=1000)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.builds <= 5 or not 1 <= args.samples <= 10000 or not 1 <= args.rounds <= 10:
        parser.error("Require 1..5 builds, 1..10000 samples and 1..10 rounds")
    print(json.dumps(run(args.builds, args.samples, args.rounds), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
