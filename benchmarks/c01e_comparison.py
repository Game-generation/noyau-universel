"""Compare C01d and C01e on identical bounded histories, using the stdlib only.

Run from the repository root, for example::

    PYTHONHASHSEED=0 python -B -S -m benchmarks.c01e_comparison --memory

The default histories are 0, 8 and 32; add 128 with --prefixes 0,8,32,128.
Times, function counts and allocation tracing are separate experiments. There
is no timing threshold. JSON goes to stdout and progress goes to stderr.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import importlib
import json
import os
import platform
import statistics
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LIMIT_NAMES = ("MAX_BYTES", "MAX_DEPTH", "MAX_ITEMS", "MAX_STRING_BYTES", "MAX_NODES")


def source_hashes(directory):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(directory.glob("*.py"))}


class Implementation:
    """Independent package imports and equivalent pure model definitions."""

    def __init__(self, label, package):
        self.label, self.package = label, package
        self.root = importlib.import_module(package)
        self.codec, self.commands, self.contracts, self.delivery, self.temporal = (
            importlib.import_module(f"{package}.{module}")
            for module in ("codec", "commands", "contracts", "delivery", "temporal")
        )

        def validate(value):
            if type(value) is not int or value < 0:
                raise self.contracts.ContractError("invalid_counter", "Expected a nonnegative counter")

        def increment(value, command):
            return self.commands.Accept(value + 1, value + 1)

        self.clock = self.temporal.Clock(self.ident("clock"), self.ident("epoch"))
        self.model = self.commands.OwnerModel(
            self.ident("counter"), 1,
            (self.commands.Capability(self.ident("increment"), 1, increment),), validate,
        )

    def ident(self, value):
        return self.contracts.StableId("bench", value)

    def new(self):
        owner = self.commands.CommandOwner(
            self.ident("owner"), self.model, 0,
            self.contracts.Origin("initial", self.ident("source"), self.ident("configuration")),
        )
        return self.delivery.ScheduledCommands(
            self.ident("session"), self.temporal.EventQueue(self.ident("queue"), self.clock), owner,
        )

    def restore(self, checkpoint):
        return self.delivery.ScheduledCommands.from_state(checkpoint, self.model)

    def inputs(self, history):
        key = self.ident(f"command-{history:04d}")
        command = self.commands.Command(
            key, self.ident("owner"), self.ident("increment"), 1, history, None,
            self.contracts.Origin("input", self.ident("source"), key),
        )
        return command, self.clock.instant(history + 1)

    def functions(self):
        return {
            "codec.loads": self.codec.loads,
            "codec.dumps": self.codec.dumps,
            "Command.from_wire": self.commands.Command.from_wire,
            "ScheduledRecord.to_wire": self.temporal.ScheduledRecord.to_wire,
            "AcceptedReceipt.to_wire": self.commands.AcceptedReceipt.to_wire,
        }


def cycle(subject, command, at):
    subject.schedule(command, at)
    subject.process_next(at)
    subject.acknowledge(command.id)


def operate(subject, command, at, operation, reads=1):
    if operation == "cycle":
        cycle(subject, command, at)
    else:
        for _ in range(reads):
            subject.query_progress(at)


def plain_view(value):
    if type(value) is dict:
        return {key: plain_view(item) for key, item in value.items()}
    if type(value) in (tuple, list):
        return [plain_view(item) for item in value]
    if type(value) in (str, int, bool) or value is None:
        return value
    return plain_view(value.to_wire())


def equal_snapshots(implementations, documents, context):
    reference, candidate = implementations
    left, right = documents[reference.label], documents[candidate.label]
    if left != right or reference.codec.dumps(left) != candidate.codec.dumps(right):
        raise RuntimeError(f"Different reference/candidate snapshots: {context}")
    return right


def check_snapshot(subject, expected, context):
    if subject.export_state() != expected:
        raise RuntimeError(f"Unexpected snapshot: {context}")


def prepare_prefixes(implementations, histories, mode):
    reference, candidate = implementations
    subjects = {impl.label: impl.new() for impl in implementations}
    checkpoints, verified_public = {}, []
    for history in range(max(histories) + 1):
        if history:
            cycle(subjects[candidate.label], *candidate.inputs(history - 1))
            if mode == "public" or history <= 8:
                cycle(subjects[reference.label], *reference.inputs(history - 1))
        # A long imported prefix is permitted only after both independently
        # constructed implementations agreed at H=0 and H=8.
        if history in (0, 8):
            equal_snapshots(implementations,
                            {impl.label: subjects[impl.label].export_state()
                             for impl in implementations}, f"public prefix H={history}")
            verified_public.append(history)
        if history not in histories:
            continue
        document = subjects[candidate.label].export_state()
        imported = mode == "import-reference" and history > 8
        if imported:
            if verified_public != [0, 8]:
                raise RuntimeError("Both public H=0 and H=8 prefixes must be verified before import")
            reference_document = reference.restore(document).export_state()
        else:
            reference_document = subjects[reference.label].export_state()
        equal_snapshots(implementations, {reference.label: reference_document,
                                         candidate.label: document}, f"prefix H={history}")
        checkpoints[history] = {
            "checkpoint": document,
            "reference_prefix": "imported_candidate_checkpoint" if imported else "public_api",
            "candidate_prefix": "public_api",
        }
    return checkpoints, verified_public


def call_counts(implementation, action):
    codes = {getattr(function, "__func__", function).__code__: name
             for name, function in implementation.functions().items()}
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


def allocation_sample(implementation, checkpoint, expected, history, operation):
    """Retained Python allocations and operation peak; these are not RSS."""
    command, at = implementation.inputs(history)
    gc.collect()
    if tracemalloc.is_tracing():
        raise RuntimeError("Run the allocation experiment without another tracemalloc owner")
    tracemalloc.start(1)
    try:
        subject = implementation.restore(checkpoint)
        gc.collect()
        retained_before = tracemalloc.get_traced_memory()[0]
        tracemalloc.reset_peak()
        operate(subject, command, at, operation)
        peak = tracemalloc.get_traced_memory()[1]
        gc.collect()
        retained_after = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
    check_snapshot(subject, expected, f"allocation pass {implementation.label}/{operation}")
    return {
        "retained_before_bytes": retained_before,
        "retained_after_bytes": retained_after,
        "operation_peak_bytes": peak,
        "extra_peak_above_before_bytes": peak - retained_before,
        "net_retained_change_bytes": retained_after - retained_before,
    }


def measure_operation(implementations, checkpoint, expected, history, operation,
                      samples, reads, memory_samples):
    observations = {impl.label: {"wall_raw_ns": [], "cpu_raw_ns": []}
                    for impl in implementations}
    orders = []
    operations = 1 if operation == "cycle" else reads
    for sample in range(samples):
        order = implementations if sample % 2 == 0 else tuple(reversed(implementations))
        orders.append([impl.label for impl in order])
        for impl in order:
            subject = impl.restore(checkpoint)
            command, at = impl.inputs(history)
            check_snapshot(subject, checkpoint, f"before timed {impl.label}/{operation}")
            gc.collect()
            wall_started, cpu_started = time.perf_counter_ns(), time.process_time_ns()
            operate(subject, command, at, operation, operations)
            cpu_elapsed = time.process_time_ns() - cpu_started
            wall_elapsed = time.perf_counter_ns() - wall_started
            observations[impl.label]["wall_raw_ns"].append(wall_elapsed)
            observations[impl.label]["cpu_raw_ns"].append(cpu_elapsed)
            check_snapshot(subject, expected, f"after timed {impl.label}/{operation}")

    for impl in implementations:
        row = observations[impl.label]
        row["wall_per_operation_median_ns"] = statistics.median(row["wall_raw_ns"]) / operations
        row["cpu_per_operation_median_ns"] = statistics.median(row["cpu_raw_ns"]) / operations
        subject, (command, at) = impl.restore(checkpoint), impl.inputs(history)
        row["calls_per_operation"] = call_counts(
            impl, lambda: operate(subject, command, at, operation),
        )
        check_snapshot(subject, expected, f"counting pass {impl.label}/{operation}")
        row["python_allocations"] = None
        if memory_samples:
            measurements = [allocation_sample(impl, checkpoint, expected, history, operation)
                            for _ in range(memory_samples)]
            row["python_allocations"] = {
                "samples": measurements,
                "median": {key: statistics.median(item[key] for item in measurements)
                           for key in measurements[0]},
            }
    reference, candidate = implementations
    ratio = (observations[reference.label]["wall_per_operation_median_ns"]
             / observations[candidate.label]["wall_per_operation_median_ns"])
    return {
        "operations_per_timed_sample": operations,
        "implementation_order_per_sample": orders,
        "reference_over_candidate_wall_median_ratio": ratio,
        "implementations": observations,
    }


def measure_history(implementations, prefix, history, args):
    checkpoint = prefix["checkpoint"]
    after_cycle, progress_checkpoints, progress_views = {}, {}, {}
    # One cycle and one progress read warm up each implementation and produce
    # independently checked postconditions, outside all measurement passes.
    for impl in implementations:
        subject, (command, at) = impl.restore(checkpoint), impl.inputs(history)
        cycle(subject, command, at)
        state = subject.query_state()
        if (state["state"] != history + 1 or state["owner_revision"] != history + 1
                or state["pending_outcome"] is not None or state["acknowledged_until"] != at):
            raise RuntimeError("Unexpected counter trajectory")
        after_cycle[impl.label] = subject.export_state()
        subject = impl.restore(checkpoint)
        subject.schedule(command, at)
        progress_checkpoints[impl.label] = subject.export_state()
        progress_views[impl.label] = plain_view(subject.query_progress(at))
        check_snapshot(subject, progress_checkpoints[impl.label], "progress warmup is read-only")
    expected = equal_snapshots(implementations, after_cycle, f"after warmup cycle H={history}")
    pending = equal_snapshots(implementations, progress_checkpoints, f"pending inspection H={history}")
    reference, candidate = implementations
    if (progress_views[reference.label] != progress_views[candidate.label]
            or progress_views[candidate.label]["status"] != "ready"):
        raise RuntimeError("Different or unexpected progress views")
    encoded = candidate.codec.dumps(checkpoint).encode("utf-8")
    memory_samples = args.memory_samples if args.memory else 0
    return {
        "history": history,
        "prefix_setup": {key: value for key, value in prefix.items() if key != "checkpoint"},
        "prefix_utf8_bytes": len(encoded),
        "prefix_sha256": hashlib.sha256(encoded).hexdigest(),
        "snapshots_equal_before_and_after": True,
        "cycle": measure_operation(implementations, checkpoint, expected, history, "cycle",
                                   args.samples, 1, memory_samples),
        "query_progress": measure_operation(implementations, pending, pending, history, "query_progress",
                                            args.samples, args.progress_reads, memory_samples),
    }


def environment():
    cpu_name = None
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu_name = line.partition(":")[2].strip()
                break
    except OSError:
        pass
    return {
        "python": sys.version, "implementation": sys.implementation.name,
        "executable": sys.executable, "system": platform.platform(),
        "machine": platform.machine(), "cpu": cpu_name, "logical_cpus": os.cpu_count(),
        "cpu_affinity_count": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "pythonhashseed": os.environ.get("PYTHONHASHSEED"),
        "no_site": bool(sys.flags.no_site), "dont_write_bytecode": sys.dont_write_bytecode,
        "gc_enabled_during_measurement": gc.isenabled(),
        "wall_clock": vars(time.get_clock_info("perf_counter")),
        "cpu_clock": vars(time.get_clock_info("process_time")),
        "shared_host": True, "chromebook_measured": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prefixes", default="0,8,32", help="Comma-separated retained-history lengths")
    parser.add_argument("--samples", type=int, default=5, help="Independent timed samples per implementation")
    parser.add_argument("--progress-reads", type=int, default=20, help="Progress reads in each timed sample")
    parser.add_argument("--prefix-mode", choices=("import-reference", "public"), default="import-reference",
                        help="For H>8, import the candidate checkpoint in the reference, or build both histories")
    parser.add_argument("--memory", "--allocations", action="store_true", help="Run separate tracemalloc passes")
    parser.add_argument("--memory-samples", type=int, default=1, help="Allocation passes per operation if enabled")
    args = parser.parse_args()
    try:
        histories = sorted(set(int(value) for value in args.prefixes.split(",")))
    except ValueError:
        parser.error("--prefixes must contain comma-separated integers")
    if (not histories or min(histories) < 0 or args.samples < 1
            or args.progress_reads < 1 or args.memory_samples < 1):
        parser.error("Histories must be nonnegative and all sample/read counts must be positive")
    reference_path, candidate_path = ROOT / "tests/reference_c01d", ROOT / "noyau"
    manifest = json.loads((reference_path / "SOURCE.json").read_text())
    if source_hashes(reference_path) != manifest["files_sha256"]:
        raise RuntimeError("The frozen reference differs from tests/reference_c01d/SOURCE.json")
    candidate_hashes = source_hashes(candidate_path)
    script_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    implementations = (Implementation("c01d", "tests.reference_c01d"), Implementation("c01e", "noyau"))
    limits = {impl.label: {name: getattr(impl.codec, name) for name in LIMIT_NAMES}
              for impl in implementations}
    if limits["c01d"] != limits["c01e"]:
        raise RuntimeError("The reference and candidate must use the same codec limits")
    print(f"Preparing histories {histories} ({args.prefix_mode})", file=sys.stderr, flush=True)
    prefixes, verified_public = prepare_prefixes(implementations, histories, args.prefix_mode)
    rows = []
    for history in histories:
        print(f"H={history}: {args.samples} timed samples per operation and implementation",
              file=sys.stderr, flush=True)
        rows.append(measure_history(implementations, prefixes[history], history, args))
    if (source_hashes(candidate_path) != candidate_hashes
            or source_hashes(reference_path) != manifest["files_sha256"]
            or hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != script_hash):
        raise RuntimeError("Source files changed during the experiment; rerun against stable sources")
    first = prefixes[histories[0]]["checkpoint"]
    print(json.dumps({
        "schema": "noyau.c01e_comparison", "version": 1,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "reference": manifest,
        "candidate": {"package_version": implementations[1].root.__version__, "files_sha256": candidate_hashes},
        "script_sha256": script_hash, "environment": environment(),
        "limits": {"codec": limits, "max_receipts": first["owner"]["max_receipts"],
                   "max_entries": first["queue"]["max_entries"],
                   "instant_limit": first["queue"]["instant_limit"]},
        "method": {
            "model": "Pure nonnegative integer counter; each accepted command increments by one",
            "history": "H accepted and acknowledged commands; one new command at tick H+1",
            "cycle": ["schedule", "process_next", "acknowledge"],
            "query_progress": "One pending due command; no outstanding acknowledgement; ready status",
            "prefix_mode": args.prefix_mode, "independent_public_prefixes_verified": verified_public,
            "samples_per_point": args.samples, "warmup_cycles_per_point_and_implementation": 1,
            "warmup_progress_reads_per_point_and_implementation": 1,
            "gc_collection_before_each_timed_sample": True,
            "input_creation_restore_export_checks_outside_measured_operations": True,
            "time_call_counts_and_allocations_are_separate_passes": True,
            "timing_samples_are_raw_batch_ns": True, "timing_overhead_subtracted": False,
            "function_counts": "Inclusive Python calls during one operation, observed with sys.setprofile",
            "memory": {
                "enabled": args.memory, "samples": args.memory_samples if args.memory else 0,
                "tool": "tracemalloc, one frame",
                "retained": "Traced allocations after restore or operation and full gc.collect",
                "peak": "Peak during one operation after reset_peak; restore peak excluded",
                "excluded": "Imports, model, input command and checkpoint exist before tracing",
                "retained_includes": "Restored runtime structures and any still-live restoration allocations",
                "probe_overhead_subtracted": False,
                "probe_overhead": "Small measurement integers may contribute to retained bytes",
                "not_process_rss": True,
            },
            "scope": "Small-history CPU diagnostic; no game workload or hardware qualification",
            "timing_threshold": None,
        },
        "results": rows,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
