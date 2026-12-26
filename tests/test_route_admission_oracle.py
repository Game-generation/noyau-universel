"""C04c.4 independent small-world oracle and boundary regressions.

Critical times partition a linear translation into intervals where the
ordering of all moving and fixed faces is unchanged. Direct strict overlap
at the endpoints and interior midpoints is independent of the slab solver.
Dyadic coordinates and four-tick moves avoid projection-rounding ambiguity
in the generated comparisons.
"""

from fractions import Fraction as F
import math
from pathlib import Path
import random
import unittest

from noyau.contracts import ContractError, StableId
from noyau.interactions import InteractionWorld
from noyau.locomotion import DurationRule
from noyau.occupancy import Bounds, OccupancyIndex, Occupant
from noyau.route_admission import SpatialRouteExecution
from noyau.route_execution import RouteExecution
from noyau.routes import MoveTo, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("admission-oracle", value)


def exact(values):
    return tuple(F(v) for v in values)


def xyz(coordinates):
    return coordinates if len(coordinates) == 3 else coordinates + (F(0),)


def overlap_during(part, obstacle, offset, delta, tolerance):
    a0 = tuple(x + y for x, y in zip(exact(part.lower), offset))
    a1 = tuple(x + y for x, y in zip(exact(part.upper), offset))
    b0, b1 = exact(obstacle.lower), exact(obstacle.upper)
    critical = {F(0), F(1)}
    for axis, velocity in enumerate(delta):
        if not velocity:
            continue
        # Include every change in ordering and every crossing of a
        # tolerance-shifted fixed face; test the actual min/max inequalities.
        for moving in (a0[axis], a1[axis]):
            for fixed in (b0[axis], b1[axis]):
                for shift in (-tolerance, F(0), tolerance):
                    t = (fixed + shift - moving) / velocity
                    if 0 < t < 1:
                        critical.add(t)
    times = sorted(critical)
    samples = times + [(a + b) / 2 for a, b in zip(times, times[1:])]
    return any(all(
        min(a1[i] + delta[i] * t, b1[i]) -
        max(a0[i] + delta[i] * t, b0[i]) > tolerance
        for i in range(3)) for t in samples)


class RouteAdmissionOracleTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"), F(1, 120))
        self.unit = Unit(ident("metre"), ident("length"))
        self.frame = ident("coordinates")

    def p(self, coordinates):
        return Point(self.frame, coordinates, self.unit)

    def build(self, origin, actor, obstacles, *, tolerance=0, bucket_size=2):
        index = OccupancyIndex(Bounds((-30, -30, -30), (30, 30, 30)),
                               tolerance=tolerance, bucket_size=bucket_size)
        for obj in (actor, *obstacles):
            index = index.with_occupant(obj)
        return SpatialRouteExecution(RouteExecution(self.clock, self.p(origin)),
                                     InteractionWorld(index), actor.id, metre=self.unit)

    def test_generated_routes_against_critical_time_oracle(self):
        rng = random.Random(40404)
        accepted = refused = 0
        for dimensions in (2, 3):
            for case in range(48):
                with self.subTest(dimensions=dimensions, case=case):
                    origin = tuple(F(rng.randint(-6, 6), 2) for _ in range(dimensions))
                    actor = Occupant("mobile", (
                        Bounds.from_size((0.5, 0.75, 1), (-0.25, 0, 0)),
                        Bounds.from_size((0.25, 0.5, 0.5), (0.25, 0.125, 0.25)),
                    ))
                    obstacles = tuple(Occupant("fixed-" + str(i), (
                        Bounds.from_size(
                            tuple(rng.choice((0.25, 0.5, 1.0, 1.5)) for _ in range(3)),
                            (rng.randint(-8, 8) / 2, rng.randint(-8, 8) / 2,
                             rng.randint(-3, 3) / 2 if dimensions == 3 else 0),
                        ),
                    )) for i in range(6))
                    tolerance = F(case % 2, 8)
                    points = [origin] + [
                        tuple(F(rng.randint(-6, 6), 2) for _ in range(dimensions))
                        for _ in range(3)
                    ]
                    # Movement and waits have fixed durations, so both
                    # strategies visit exactly the same piecewise path.
                    steps = [MoveTo(self.p(points[1])), WaitFor(self.clock.duration(2)),
                             MoveTo(self.p(points[2])), MoveTo(self.p(points[3]))]
                    expected_blocked = any(
                        overlap_during(
                            part, obstacle_part,
                            tuple(a - b for a, b in zip(xyz(start), xyz(origin))),
                            tuple(b - a for a, b in zip(xyz(start), xyz(end))),
                            tolerance,
                        )
                        for start, end in zip(points, points[1:]) if start != end
                        for part in actor.parts for obstacle in obstacles
                        for obstacle_part in obstacle.parts
                    )
                    direct = self.build(origin, actor, obstacles,
                                        tolerance=float(tolerance), bucket_size=1 + case % 3)
                    dense = self.build(origin, actor, obstacles,
                                       tolerance=float(tolerance), bucket_size=1 + case % 3)
                    for e in (direct, dense):
                        self.assertTrue(e.start(steps, DurationRule(self.clock.duration(4))).accepted)
                    before = direct.state
                    result = direct.advance(self.clock.instant(14))
                    self.assertEqual(result.accepted, not expected_blocked)
                    dense_blocked = False
                    for tick in range(1, 15):
                        previous = dense.state
                        plan = dense.advance(self.clock.instant(tick))
                        if not plan.accepted:
                            self.assertIs(dense.state, previous)
                            dense_blocked = True
                            break
                    self.assertEqual(dense_blocked, expected_blocked)
                    if expected_blocked:
                        refused += 1
                        self.assertIs(direct.state, before)
                        self.assertEqual(result.reason, "blocked_contact")
                    else:
                        accepted += 1
                        self.assertEqual(direct.state.position, self.p(points[-1]))
                        self.assertEqual(dense.state.position, direct.state.position)
                        self.assertEqual(dense.state.world.index.get("mobile"),
                                         direct.state.world.index.get("mobile"))
        self.assertGreater(accepted, 0)
        self.assertGreater(refused, 0)

    def test_removed_actor_does_not_replace_current_world(self):
        actor = Occupant("mobile", (Bounds.from_size((1, 1, 1)),))
        e = self.build((F(0), F(0)), actor, ())
        before = e.state
        missing = before.world.without(actor.id)
        with self.assertRaises(ContractError) as caught:
            e.set_world(missing)
        self.assertEqual(caught.exception.code, "pose_mismatch")
        self.assertIs(e.state, before)
        with self.assertRaises(ContractError) as caught:
            SpatialRouteExecution(e.detached_execution(), missing, actor.id, metre=self.unit)
        self.assertEqual(caught.exception.code, "unknown_actor")
        self.assertIs(e.state, before)

    def test_fractional_last_encounter_is_not_lost_by_rounded_endpoint(self):
        actor = Occupant("mobile", (Bounds.from_size((1, 1, 1)),))
        # The exact upper face at arrival is 4/3. Put a wall a few ULPs
        # below that boundary, so only a tiny final part of the path overlaps.
        wall_start = math.nextafter(float(F(4, 3)), -math.inf)
        wall = Occupant("wall", (Bounds((wall_start, 0, 0), (2, 1, 1)),))
        e = self.build((F(0), F(0)), actor, (wall,))
        self.assertTrue(e.start([MoveTo(self.p((F(1, 3), F(0))))],
                                DurationRule(self.clock.duration(3))).accepted)
        before = e.state
        result = e.advance(self.clock.instant(3))
        self.assertEqual(result.reason, "blocked_contact")
        self.assertGreater(result.checks[0].motion.contacts[0].entry, 0.999999999)
        self.assertIs(e.state, before)

    def test_documented_example(self):
        document = (Path(__file__).resolve().parents[1] /
                    "docs" / "C04C4_ADMISSION_SPATIALE.md").read_text(encoding="utf-8")
        code = document.split("```python\n", 1)[1].split("\n```", 1)[0]
        exec(compile(code, "C04C4_ADMISSION_SPATIALE.md", "exec"), {})


if __name__ == "__main__":
    unittest.main()
