"""Bounded cost and numerical-error measurements for C04a, without any UI."""
from __future__ import annotations
import argparse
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
from noyau.mechanics import BodyState, Force, UniformAcceleration, integrate


def measure(rounds=5, repetitions=1000):
    body = BodyState('body', 10)
    results = []
    for count in (0, 1, 16, 128):
        forces = tuple(Force(f'force-{i:03}', (1, 0, 0)) for i in range(count))
        wall, cpu = [], []
        for _ in range(rounds):
            c0, t0 = time.process_time(), time.perf_counter()
            for _ in range(repetitions):
                result = integrate(body, 1/120, forces=forces)
            wall.append((time.perf_counter()-t0)/repetitions)
            cpu.append((time.process_time()-c0)/repetitions)
        tracemalloc.start()
        result = integrate(body, 1/120, forces=forces)
        retained, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert result.net_force == (float(count), 0.0, 0.0)
        results.append({'force_sources': count, 'body_instances_requested': 1,
                        'state_reused': result.after is body,
                        'wall_seconds_per_step_median_of_round_means': statistics.median(wall),
                        'cpu_seconds_per_step_median_of_round_means': statistics.median(cpu),
                        'wall_round_means': wall, 'cpu_round_means': cpu,
                        'python_traced_retained_bytes': retained,
                        'python_traced_peak_bytes': peak})
    convergence = []
    gravity = UniformAcceleration('uniform-test-field', (0, 0, -8))
    for steps in (16, 32, 64, 128):
        body, position = BodyState('body', 10, (0, 0, 2)), 0.0
        for _ in range(steps):
            step = integrate(body, 1/steps, accelerations=(gravity,), max_step=1/steps)
            body, position = step.after, position + step.delta[2]
        expected = 2 - 8/2
        assert position - expected == -4/steps
        convergence.append({'steps': steps, 'seconds_per_step': 1/steps,
                            'position_z': position, 'analytic_z': expected,
                            'position_error': position - expected,
                            'velocity_z': body.velocity[2]})
    return {'environment': {'python': platform.python_version(), 'system': platform.system(),
                            'machine': platform.machine(), 'processor': platform.processor(),
                            'target_chromebook_measured': False},
            'protocol': {'rounds': rounds, 'repetitions_per_round': repetitions,
                         'time_step_seconds': 1/120, 'source_construction_timed': False,
                         'same_initial_state_each_call': True,
                         'memory_separate_pass': True,
                         'cpu_clock': 'time.process_time', 'wall_clock': 'time.perf_counter',
                         'excludes': ['geometry', 'rendering', 'persistence', 'source construction'],
                         'limits': ['shared host', 'Python allocations only, not RSS',
                                    'no target frame-rate or ARM64 claim']},
            'cases': results, 'constant_acceleration_convergence': convergence,
            'source_sha256': {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                              for name in ('noyau/mechanics.py', 'benchmarks/c04a_mechanics.py')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    encoded = json.dumps(measure(), ensure_ascii=False, indent=2)+'\n'
    if args.output:
        args.output.write_text(encoded)
    print(encoded, end='')


if __name__ == '__main__':
    main()
