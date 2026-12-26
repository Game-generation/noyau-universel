"""Exécuter depuis la racine avec python3 -B -S -m analyses.c01.mesures."""

import gc
import json
import math
import platform
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

from noyau import codec
from noyau.commands import AcceptedReceipt, Command
from noyau.delivery import ScheduledCommands
from noyau.temporal import ScheduledRecord

from .modele import CLOCK, MODEL, command, session

PREFIXES = (0, 8, 16, 32, 64, 128)
SAMPLES = 11
HORIZON = 10**12


def cpu_model():
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.partition(":")[2].strip()
    except OSError:
        pass
    return platform.processor() or None


def inputs(n):
    return command(f"cmd-{n:04d}", n), CLOCK.instant(n + 1)


def cycle(subject, cmd, at):
    subject.schedule(cmd, at)
    subject.process_next(at)
    subject.acknowledge(cmd.id)


def count_calls(state, cmd, at):
    """Comptage séparé des chronos. Ne modifie aucune fonction du noyau."""
    subject = ScheduledCommands.from_state(state, MODEL)
    functions = (ScheduledRecord.to_wire, AcceptedReceipt.to_wire,
                 Command.from_wire, codec.dumps, codec.loads)
    codes = {fun.__code__: fun.__qualname__ for fun in functions}
    counts = dict.fromkeys(codes.values(), 0)

    def visit(frame, event, arg):
        if event == "call" and frame.f_code in codes:
            counts[codes[frame.f_code]] += 1

    old = sys.getprofile()
    try:
        sys.setprofile(visit)
        cycle(subject, cmd, at)
    finally:
        sys.setprofile(old)
    return counts


def peak_bytes(state, cmd, at):
    """Pic supplémentaire d'allocations Python d'un cycle, hors restauration."""
    subject = ScheduledCommands.from_state(state, MODEL)
    gc.collect()
    tracemalloc.start()
    try:
        cycle(subject, cmd, at)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def measure(state, n):
    cmd, at = inputs(n)
    short, far = CLOCK.instant(n + 2), CLOCK.instant(n + 2 + HORIZON)
    wall_ns = {}
    cpu_ns = []

    def step(name, action, *args):
        t = time.perf_counter_ns()
        result = action(*args)
        duration = time.perf_counter_ns() - t
        wall_ns.setdefault(name, []).append(duration)
        return result

    for _ in range(SAMPLES):
        gc.collect()
        s = step("reprise_dict", ScheduledCommands.from_state, state, MODEL)
        cpu = time.process_time_ns()
        wall = time.perf_counter_ns()
        step("planification", s.schedule, cmd, at)
        outcome = step("traitement", s.process_next, at)
        ack = step("acquittement", s.acknowledge, cmd.id)
        wall_ns.setdefault("cycle", []).append(time.perf_counter_ns() - wall)
        cpu_ns.append(time.process_time_ns() - cpu)
        view = step("lecture", s.query_state)
        if (outcome.command_id != cmd.id or not ack.acknowledged
                or view["state"] != n + 1 or view["owner_revision"] != n + 1
                or view["pending_outcome"] is not None or view["acknowledged_until"] != at):
            raise RuntimeError("Trajectoire inattendue")
        step("avance_1", s.advance_to, short)
        step("avance_10e12", s.advance_to, far)
        if s.query_state()["acknowledged_until"] != far:
            raise RuntimeError("Saut incomplet")
        step("export_json", lambda: codec.dumps(s.export_state()))

    def summary(data):
        return {"mediane": int(statistics.median(data)),
                "p90": sorted(data)[math.ceil(len(data) * .9) - 1]}

    return {
        "historique": n,
        "octets_avant": len(codec.dumps(state).encode("utf-8")),
        "mur_ns": {key: summary(seq) for key, seq in wall_ns.items()},
        "cycle_cpu_ns": summary(cpu_ns),
        "cycle_allocations_pic_octets": peak_bytes(state, cmd, at),
        "cycle_appels": count_calls(state, cmd, at),
        "cycle_mur_brut_ns": wall_ns["cycle"],
    }


def main():
    warmup = session()
    cycle(warmup, *inputs(0))
    subject = session()
    rows = []
    cumulative = 0
    for n in range(PREFIXES[-1] + 1):
        if n in PREFIXES:
            print(f"Mesure après {n} acceptations", file=sys.stderr, flush=True)
            row = measure(subject.export_state(), n)
            row["construction_cumulee_mur_ns_une_passe"] = cumulative
            rows.append(row)
        if n < PREFIXES[-1]:
            cmd, at = inputs(n)
            start = time.perf_counter_ns()
            cycle(subject, cmd, at)
            cumulative += time.perf_counter_ns() - start
    print(json.dumps({
        "python": platform.python_implementation() + " " + platform.python_version(),
        "machine": platform.machine(), "systeme": platform.system(), "cpu": cpu_model(),
        "echantillons_par_point": SAMPLES, "long_saut_tics": HORIZON,
        "resultats": rows,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
