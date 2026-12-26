"""Bounded C03b costs on repeated, identical starting checkpoints.

Each timed admission or reception receives a fresh restored stream, created
outside both clocks. Restoring is measured separately from predecoded JSON.
Read views are measured in larger batches. Instrumentation and tracemalloc
are separate executions, not included in the timing samples.

This reference still copies JSON owner state and validates retained notices.
Constant-time publication or ARM/Chromebook performance is not claimed.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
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

from noyau import codec
from noyau.commands import AcceptedReceipt, CommandOwner
from noyau.contracts import Origin, StableId
from noyau.information import Assertion, Notice, ReceptionRule, inbox_state, make_inbox_model
from noyau.information_delivery import NoticeDelivery
from noyau.information_relations import relation_delta_rule
from noyau.relations import RelationIndex, RelationLink, RelationValue, ScalarScale
from noyau.temporal import Clock, EventQueue


HISTORIES = (0, 8, 32)
SOURCE_PATHS = (
    "noyau/information.py", "noyau/information_delivery.py", "noyau/information_relations.py",
    "noyau/relations.py", "noyau/temporal.py", "noyau/commands.py", "noyau/contracts.py",
    "noyau/values.py", "noyau/codec.py", "noyau/_wire.py", "benchmarks/c03b_information.py",
)


def ident(value):
    return StableId("benchmark", value)


CLOCK = Clock(ident("clock"), ident("epoch"), Fraction(1, 10))
ORIGIN = Origin("initial", ident("host"), ident("configuration"))
SCALE = ScalarScale(ident("dimension"), 1, 0, 100)
DELTA = Fraction(1, 10)


def source_hashes():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in SOURCE_PATHS}


def relation_data():
    links = tuple(RelationLink(
        ident(name), ident("source"), ident("target"), ident("association"), ident("context"),
        (RelationValue(SCALE, 0),),
    ) for name in ("primary", "secondary", "third"))
    return RelationIndex(ident("relations"), links, max_links=3).to_wire()


def definition(profile, counters=None):
    if profile == "no_effect":
        return None, make_inbox_model()
    original = relation_delta_rule(
        ident("relation-rule"), 1, assertion_kind=ident("report"), context=ident("context"),
        link_id=ident("primary"), scale=SCALE, delta=DELTA,
    )
    if counters is None:
        return original, make_inbox_model(original)

    def receive(data, notice):
        counters["effect_callbacks"] += 1
        return original.receive(data, notice)

    def validate(data):
        counters["data_validations"] += 1
        return original.validate_data(data)

    observed = ReceptionRule(original.id, original.version, receive, validate, original.parameters)
    return observed, make_inbox_model(observed)


def notice_at(ordinal):
    fact_tick = 10 * ordinal
    origin = Origin("event", ident("source"), ident(f"fact-{ordinal:03d}"))
    assertion = Assertion(
        ident(f"assertion-{ordinal:03d}"), ident("subject"), ident("report"), ident("context"),
        {"reported_value": "example", "sequence": str(ordinal)}, CLOCK.instant(fact_tick), origin,
    )
    return Notice(ident(f"notice-{ordinal:03d}"), assertion, ident("sender"), ident("recipient"),
                  CLOCK.instant(fact_tick + 1), CLOCK.instant(fact_tick + 2), origin)


def build_stream(history, profile):
    rule, model = definition(profile)
    state = inbox_state(ident("recipient"), CLOCK.id, data=relation_data(), max_notices=128, rule=rule)
    owner = CommandOwner(ident("owner"), model, state, ORIGIN, max_receipts=128)
    stream = NoticeDelivery(ident("delivery"), EventQueue(ident("queue"), CLOCK, max_entries=128), owner)
    for ordinal in range(history):
        notice = notice_at(ordinal)
        stream.schedule(notice)
        receipt = stream.deliver_next(notice.receive_at)
        assert type(receipt) is AcceptedReceipt
    return stream, model


def summaries(values, clock):
    return {"clock": clock, "seconds_per_operation": values,
            "median_seconds": statistics.median(values), "min_seconds": min(values),
            "max_seconds": max(values)}


def timing(setup, operation, check, repeats, rounds, *, restoring=False):
    # One unmeasured warmup, with its own restored input, before the rounds.
    warm = setup()
    check(warm, operation(warm))
    del warm
    wall, cpu = [], []
    for _ in range(rounds):
        inputs = [setup() for _ in range(repeats)]
        gc.collect()
        started_wall, started_cpu = time.perf_counter(), time.process_time()
        results = [operation(value) for value in inputs]
        elapsed_cpu = time.process_time() - started_cpu
        elapsed_wall = time.perf_counter() - started_wall
        wall.append(elapsed_wall / repeats)
        cpu.append(elapsed_cpu / repeats)
        for value, result in zip(inputs, results):
            check(value, result)
        del inputs, results
    return {
        "rounds": rounds, "operations_per_round": repeats,
        "aggregation": "median of per-round mean durations, not latency percentiles",
        "elapsed_time": summaries(wall, "time.perf_counter"),
        "process_cpu_time": summaries(cpu, "time.process_time"),
        "each_mutating_call_starts_from_same_checkpoint": True,
        "fixture_restore_included": False if not restoring else "operation is restore itself",
        "gc_enabled_during_measurement": gc.isenabled(),
        "assertions_and_instrumentation_included": False,
        "notice_construction_included": False,
        "checkpoint_json_decode_or_io_included": False,
        "tracemalloc_enabled_during_timing": False,
    }


def read_timing(stream, repeats, rounds):
    reference = stream.received()
    wall, cpu = [], []
    for _ in range(rounds):
        gc.collect()
        started_wall, started_cpu = time.perf_counter(), time.process_time()
        for _ in range(repeats):
            result = stream.received()
        elapsed_cpu = time.process_time() - started_cpu
        elapsed_wall = time.perf_counter() - started_wall
        assert result is reference
        wall.append(elapsed_wall / repeats)
        cpu.append(elapsed_cpu / repeats)
    return {
        "rounds": rounds, "operations_per_round": repeats,
        "operation": "received() returns the same immutable tuple; no traversal or content decoding",
        "aggregation": "median of per-round mean durations, not latency percentiles",
        "elapsed_time": summaries(wall, "time.perf_counter"),
        "process_cpu_time": summaries(cpu, "time.process_time"),
        "same_stream_during_read_batch": True,
        "gc_enabled_during_measurement": gc.isenabled(),
        "assertions_and_instrumentation_included": False,
        "tracemalloc_enabled_during_timing": False,
    }


@contextmanager
def count_codec():
    counts = {"codec_dumps_calls": 0, "codec_loads_calls": 0}
    original_dumps, original_loads = codec.dumps, codec.loads

    def observed_dumps(*args, **kwargs):
        counts["codec_dumps_calls"] += 1
        return original_dumps(*args, **kwargs)

    def observed_loads(*args, **kwargs):
        counts["codec_loads_calls"] += 1
        return original_loads(*args, **kwargs)

    with patch.object(codec, "dumps", new=observed_dumps), patch.object(codec, "loads", new=observed_loads):
        yield counts


def reset_counts(counters):
    for key in counters:
        counters[key] = 0


def work_counts(checkpoint, pending, profile, notice, history):
    counters = {"effect_callbacks": 0, "data_validations": 0}
    _, model = definition(profile, counters)
    stream = NoticeDelivery.from_state(checkpoint, model)
    reset_counts(counters)
    before_tuple = stream.received()
    with count_codec() as admission_json:
        rank = stream.schedule(notice)
    admission = {**admission_json, **counters, "new_notices_scheduled": 1,
                 "new_notices_received": 0, "rank": rank,
                 "same_received_tuple": stream.received() is before_tuple}
    assert counters["effect_callbacks"] == 0 and admission["same_received_tuple"]

    before_data = RelationIndex.from_wire(stream.query_state()["data"])
    reset_counts(counters)
    with count_codec() as reception_json:
        receipt = stream.deliver_next(notice.receive_at)
    reception_callbacks = dict(counters)
    after_data = RelationIndex.from_wire(stream.query_state()["data"])
    changed_links = [link.id.value for link in before_data.links if after_data.get(link.id) != link]
    reused_notices = sum(old is new for old, new in zip(before_tuple, stream.received()))
    after = stream.export_state()
    reception = {
        **reception_json, **reception_callbacks,
        "new_notices_received": len(stream.received()) - len(before_tuple),
        "previous_received_notice_objects_reused": reused_notices,
        "previous_received_notice_definitions_unchanged": list(stream.received()[:-1]) == list(before_tuple),
        "changed_relation_links": changed_links,
        "effect_status": receipt.result["effect"]["status"],
        "owner_revision_increment": stream.revision - history,
        "simulated_received_at": receipt.result["received_at"],
    }
    assert reception["new_notices_received"] == 1 and reused_notices == history
    assert reception["owner_revision_increment"] == 1
    assert reception_callbacks["effect_callbacks"] == (1 if profile == "relation_delta" else 0)
    assert changed_links == (["primary"] if profile == "relation_delta" else [])
    expected = Fraction(history + 1, 10) if profile == "relation_delta" else 0
    assert after_data.read_dimension(ident("primary"), SCALE.id).value == expected

    reset_counts(counters)
    reference = stream.received()
    with count_codec() as reading_json:
        for _ in range(1000):
            received = stream.received()
    reading = {**reading_json, **counters, "reads": 1000, "same_tuple_each_read": received is reference}
    assert reading["codec_dumps_calls"] == reading["codec_loads_calls"] == 0
    assert counters["effect_callbacks"] == 0 and counters["data_validations"] == 0

    reset_counts(counters)
    with count_codec() as restoration_json:
        restored = NoticeDelivery.from_state(pending, model)
    restoration = {**restoration_json, **counters, "received_count": len(restored.received()),
                   "pending_notice_received": restored.received_notice(notice.id) is not None,
                   "pending_notice_has_receipt": restored.receipt(notice.id) is not None}
    assert counters["effect_callbacks"] == 0
    assert len(restored.received()) == history
    assert not restoration["pending_notice_received"] and not restoration["pending_notice_has_receipt"]
    return {"admission": admission, "reception": reception, "unchanged_read_view": reading,
            "restore_pending_checkpoint": restoration}, after


def allocation(setup, operation, check, scope):
    value = setup()
    gc.collect()
    tracemalloc.start()
    baseline, _ = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()
    result = operation(value)
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    check(value, result)
    return {"scope": scope, "retained_increment_bytes": retained - baseline,
            "peak_increment_bytes": peak - baseline, "separate_from_timing": True,
            "process_rss_or_native_memory": False,
            "preexisting_checkpoint_and_input_stream_allocations_included": False}


def run_case(history, profile, repeats, rounds, reads):
    initial, model = build_stream(history, profile)
    checkpoint = initial.export_state()
    notice = notice_at(history)
    prepared = NoticeDelivery.from_state(checkpoint, model)
    prepared.schedule(notice)
    pending = prepared.export_state()

    def restored_initial():
        return NoticeDelivery.from_state(checkpoint, model)

    def restored_pending():
        return NoticeDelivery.from_state(pending, model)

    def admit(stream):
        return stream.schedule(notice)

    def receive(stream):
        return stream.deliver_next(notice.receive_at)

    def restore(snapshot):
        return NoticeDelivery.from_state(snapshot, model)

    def check_admitted(stream, result):
        assert result == history and len(stream.received()) == history
        assert stream.received_notice(notice.id) is None
        assert stream.query_progress()["next_notice"]["id"] == notice.id

    def check_received(stream, result):
        assert type(result) is AcceptedReceipt and stream.revision == history + 1
        assert len(stream.received()) == history + 1 and stream.received_notice(notice.id) == notice
        assert result.result["effect"]["status"] == ("accepted" if profile == "relation_delta" else "none")
        assert result.result["received_at"] == notice.receive_at.to_wire()

    def check_restored(snapshot, stream):
        assert len(stream.received()) == history and stream.revision == history
        assert stream.received_notice(notice.id) is None and stream.receipt(notice.id) is None
        assert stream.query_progress()["next_notice"]["id"] == notice.id

    measured = {
        "admit_new_notice": timing(restored_initial, admit, check_admitted, repeats, rounds),
        "receive_one_due_notice": timing(restored_pending, receive, check_received, repeats, rounds),
        "received_view": read_timing(initial, reads, rounds),
        "restore_pending_checkpoint": timing(lambda: pending, restore, check_restored,
                                              repeats, rounds, restoring=True),
    }
    counts, after = work_counts(checkpoint, pending, profile, notice, history)
    allocations = {
        "admit_new_notice": allocation(restored_initial, admit, check_admitted,
            "one admission, updated stream and returned rank retained; source stream already exists"),
        "receive_one_due_notice": allocation(restored_pending, receive, check_received,
            "one reception, updated stream and returned receipt retained; source stream already exists"),
        "restore_pending_checkpoint": allocation(lambda: pending, restore, check_restored,
            "one restored stream retained; decoded checkpoint already exists"),
    }
    return {
        "history_received_count": history, "effect_profile": profile,
        "relation_links_in_data": 3,
        "relation_delta_if_enabled": {"numerator": "1", "denominator": "10"},
        "checkpoint_bytes_utf8": {
            "before_admission": len(codec.dumps(checkpoint).encode("utf-8")),
            "pending_one_notice": len(codec.dumps(pending).encode("utf-8")),
            "after_reception": len(codec.dumps(after).encode("utf-8")),
        },
        "timing": measured, "instrumented_work_counts": counts,
        "python_allocation": allocations,
    }


def run(repeats, rounds, reads):
    hashes = source_hashes()
    cases = [run_case(history, profile, repeats, rounds, reads)
             for history in HISTORIES for profile in ("no_effect", "relation_delta")]
    if source_hashes() != hashes:
        raise RuntimeError("A measured source changed during this run; rerun against a stable source tree")
    return {
        "increment": "C03b", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": hashes,
        "reproduce": f"python3 benchmarks/c03b_information.py --repeats {repeats} --rounds {rounds} --reads {reads}",
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(), "shared_host": True,
                        "chromebook_measured": False, "gpu_used": False},
        "fixture": {
            "histories": list(HISTORIES), "scope": "one receiver, one queue, one optional effect",
            "inbox_and_receipt_and_queue_capacities": 128,
            "relation_index_cardinality_in_both_profiles": 3,
            "timed_notice_and_assertion_built_before_timing": True,
            "pending_reception_checkpoint_restored_separately_for_every_timed_call": True,
            "setup_excluded_from_all_timings_except_explicit_restore_operation": True,
            "full_state_and_receipt_publication_included_in_mutation_timings": True,
            "read_batch_history": "the indicated history, without the additional pending notice",
            "instrumented_read_history": "the indicated history plus the one newly received notice",
        },
        "cases": cases,
        "limits": [
            "Elapsed time and process CPU time are separate local observations on a shared x86_64 host; ARM64 and Chromebook were not measured.",
            "Three rounds of three mutations/restorations by default are bounded observations, not latency percentiles or a throughput guarantee.",
            "Mutating operations start from fresh copies of the exact same checkpoint; restoration and setup are excluded from mutation timings.",
            "The explicit restore measurement includes validation and cache rebuilding from an existing plain JSON object, not file I/O or JSON text decoding.",
            "Both profiles retain a three-link relation index; the effect profile also carries rule metadata and traces, so their difference is not a pure callback microbenchmark.",
            "Only received() returns the reused tuple without JSON conversions; query_state(), notice.content and export_state() have different costs.",
            "Mutation still copies owner JSON state, validates the retained inbox, rebuilds relation indices when enabled, and copies reference mappings. No O(changed objects) total-update claim is made.",
            "JSON counters observe calls to codec.dumps/loads, not every lower-level encoder or immutable-wire budget operation.",
            "Callback and JSON instrumentation uses separate executions, excluded from timing; a restored pending message never invokes its effect or enters the received view.",
            "Tracemalloc observes new Python allocations while the operation's output remains alive; preexisting input allocations, native memory and RSS are excluded.",
            "The benchmark has no rendering, network, disk persistence, multi-owner transaction, spatial agent or game loop.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--reads", type=int, default=10000)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 10 or not 1 <= args.rounds <= 5 or not 100 <= args.reads <= 100000:
        parser.error("repeats must be 1..10, rounds 1..5, reads 100..100000")
    print(json.dumps(run(args.repeats, args.rounds, args.reads), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
