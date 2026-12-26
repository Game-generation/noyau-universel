"""Bounded, headless history-cost experiment; no pass/fail timing threshold.

Run from the repository root with ``python -B -S -m benchmarks.c01_history``.
Only the standard library and the public core API are used. Timed runs,
allocation tracing and call counting are separate experiments. This is a
small-history diagnostic, not a game-throughput or Chromebook qualification.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import platform
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

import noyau
from noyau import codec
from noyau.commands import Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel
from noyau.contracts import ContractError, Origin, StableId
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue, ScheduledRecord


def ident(value):
    return StableId("bench", value)


def validate(value):
    if type(value) is not int or value < 0:
        raise ContractError("invalid_counter", "Expected a nonnegative counter")


def increment(value, command):
    return Accept(value + 1, value + 1)


CLOCK = Clock(ident("clock"), ident("epoch"))
MODEL = OwnerModel(ident("counter"), 1,
                   (Capability(ident("increment"), 1, increment),), validate)


def session():
    owner = CommandOwner(ident("owner"), MODEL, 0,
                         Origin("initial", ident("source"), ident("configuration")))
    return ScheduledCommands(ident("session"), EventQueue(ident("queue"), CLOCK), owner)


def inputs(n):
    key = ident(f"command-{n:04d}")
    return (Command(key, ident("owner"), ident("increment"), 1, n, None,
                    Origin("input", ident("source"), key)), CLOCK.instant(n + 1))


def cycle(subject, command, at):
    subject.schedule(command, at)
    subject.process_next(at)
    subject.acknowledge(command.id)


def calls(action):
    functions = (ScheduledRecord.to_wire, AcceptedReceipt.to_wire,
                 Command.from_wire, codec.loads, codec.dumps)
    codes = {function.__code__: function.__qualname__ for function in functions}
    counts = dict.fromkeys(codes.values(), 0)

    def observe(frame, event, _):
        if event == "call" and frame.f_code in codes:
            counts[codes[frame.f_code]] += 1

    previous = sys.getprofile()
    try:
        sys.setprofile(observe)
        action()
    finally:
        sys.setprofile(previous)
    return counts


def measure(state, n, samples, allocations):
    command, at = inputs(n)
    wall, cpu, restores = [], [], []
    for _ in range(samples):
        gc.collect()
        started = time.perf_counter_ns()
        subject = ScheduledCommands.from_state(state, MODEL)
        restores.append(time.perf_counter_ns() - started)
        wall_started, cpu_started = time.perf_counter_ns(), time.process_time_ns()
        cycle(subject, command, at)
        cpu.append(time.process_time_ns() - cpu_started)
        wall.append(time.perf_counter_ns() - wall_started)
        view = subject.query_state()
        if (view["state"] != n + 1 or view["owner_revision"] != n + 1
                or view["pending_outcome"] is not None or view["acknowledged_until"] != at):
            raise RuntimeError("Unexpected trajectory")

    subject = ScheduledCommands.from_state(state, MODEL)
    profile = calls(lambda: cycle(subject, command, at))
    peak = None
    if allocations:
        subject = ScheduledCommands.from_state(state, MODEL)
        gc.collect()
        tracemalloc.start()
        try:
            cycle(subject, command, at)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    progress = None
    if hasattr(ScheduledCommands, "query_progress"):
        subject = ScheduledCommands.from_state(state, MODEL)
        subject.schedule(command, at)
        frozen = codec.dumps(subject.export_state())
        subject.query_progress(at)
        inspection_ns = []
        reads_per_sample = 20
        for _ in range(samples):
            started = time.perf_counter_ns()
            for _ in range(reads_per_sample):
                subject.query_progress(at)
            inspection_ns.append((time.perf_counter_ns() - started) // reads_per_sample)
        progress = {
            "one_pending_command": True,
            "reads_per_sample": reads_per_sample,
            "wall_per_read_raw_ns": inspection_ns,
            "wall_per_read_median_ns": int(statistics.median(inspection_ns)),
            "calls_per_read": calls(lambda: subject.query_progress(at)),
        }
        if codec.dumps(subject.export_state()) != frozen:
            raise RuntimeError("Inspection changed the checkpoint")

    return {
        "history": n,
        "checkpoint_utf8_bytes": len(codec.dumps(state).encode("utf-8")),
        "cycle_wall_raw_ns": wall,
        "cycle_wall_median_ns": int(statistics.median(wall)),
        "cycle_cpu_raw_ns": cpu,
        "cycle_cpu_median_ns": int(statistics.median(cpu)),
        "restore_dict_raw_ns": restores,
        "restore_dict_median_ns": int(statistics.median(restores)),
        "cycle_calls": profile,
        "cycle_tracemalloc_peak_bytes": peak,
        "progress_inspection": progress,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefixes", default="0,8,32")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--allocations", action="store_true")
    args = parser.parse_args()
    try:
        prefixes = sorted(set(int(value) for value in args.prefixes.split(",")))
    except ValueError:
        parser.error("prefixes must be comma-separated integers")
    if not prefixes or min(prefixes) < 0 or args.samples < 1:
        parser.error("nonnegative prefixes and a positive sample count are required")

    cycle(session(), *inputs(0))
    subject, rows = session(), []
    for n in range(prefixes[-1] + 1):
        if n in prefixes:
            print(f"History {n}: {args.samples} cycles", file=sys.stderr, flush=True)
            rows.append(measure(subject.export_state(), n, args.samples, args.allocations))
        if n < prefixes[-1]:
            cycle(subject, *inputs(n))

    cpu_name = None
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu_name = line.partition(":")[2].strip()
                break
    except OSError:
        pass
    source = Path(noyau.__file__).parent
    print(json.dumps({
        "schema": "noyau.history_cost_experiment", "version": 1,
        "package_version": noyau.__version__,
        "python": platform.python_version(), "system": platform.system(),
        "machine": platform.machine(), "cpu": cpu_name,
        "source_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in sorted(source.glob("*.py"))},
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "samples_per_point": args.samples, "warmup_cycles": 1,
        "history_built_through_public_api": True,
        "maximum_pending_commands": 1,
        "restore_outside_cycle": True,
        "profile_and_allocations_outside_timed_runs": True,
        "host_is_shared": True, "chromebook_measured": False,
        "results": rows,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
