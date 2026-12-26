"""Independent continuous-translation checks without sampled production paths."""

from dataclasses import FrozenInstanceError
from fractions import Fraction
import math
from pathlib import Path
import random
import subprocess
import sys
import unittest

from noyau.motion import translate, sweep_pair, sweep_parts, sweep_translation
from noyau.occupancy import Bounds, Occupant, OccupancyIndex


def interval_oracle(first, delta, second, other_delta=(0, 0, 0), tolerance=0):
    """Partition time at every threshold, then inspect each open interval.

    Unlike the production slab intersection, this oracle constructs the full
    arrangement of critical times for all boxes, evaluates direct min/max
    overlaps at interval midpoints and combines the resulting intervals.
    All values are exact fractions of the supplied finite binary floats.
    """
    tolerance = Fraction(tolerance)
    da, db = tuple(map(Fraction, delta)), tuple(map(Fraction, other_delta))
    points = {Fraction(0), Fraction(1)}
    for a in first.parts:
        for b in second.parts:
            for axis in range(3):
                speed = da[axis] - db[axis]
                if speed:
                    for numerator in (Fraction(b.lower[axis]) - Fraction(a.upper[axis]) + tolerance,
                                      Fraction(b.upper[axis]) - Fraction(a.lower[axis]) - tolerance):
                        moment = numerator / speed
                        if 0 < moment < 1:
                            points.add(moment)

    def overlaps(moment):
        for a in first.parts:
            for b in second.parts:
                depths = []
                for axis in range(3):
                    a0 = Fraction(a.lower[axis]) + da[axis] * moment
                    a1 = Fraction(a.upper[axis]) + da[axis] * moment
                    b0 = Fraction(b.lower[axis]) + db[axis] * moment
                    b1 = Fraction(b.upper[axis]) + db[axis] * moment
                    depths.append(min(a1, b1) - max(a0, b0))
                if all(depth > tolerance for depth in depths):
                    return True
        return False

    ordered = sorted(points)
    hits = [(a, b) for a, b in zip(ordered, ordered[1:]) if overlaps((a + b) / 2)]
    if not hits:
        return None
    return float(hits[0][0]), float(hits[-1][1]), overlaps(Fraction(0))


class MotionTests(unittest.TestCase):
    def box(self, identity="one", size=(1, 1, 1), at=(0, 0, 0), **kwargs):
        return Occupant(identity, (Bounds.from_size(size, at),), **kwargs)

    def index(self, **kwargs):
        return OccupancyIndex(Bounds((-20, -20, -20), (20, 20, 20)), **kwargs)

    def test_translation_keeps_a_whole_object_and_its_identity_properties(self):
        original = self.box("whole", (6, 3, 2), category="equipment", frame="room")
        moved = translate(original, (.5, -2, 4))
        self.assertEqual((moved.id, moved.category, moved.frame), ("whole", "equipment", "room"))
        self.assertEqual(moved.parts, (Bounds((.5, -2, 4), (6.5, 1, 6)),))
        self.assertEqual(original.parts, (Bounds((0, 0, 0), (6, 3, 2)),))
        self.assertIs(translate(original, (0, 0, 0)), original)

    def test_thin_wall_is_encountered_even_with_free_start_and_finish(self):
        actor = self.box("actor", (.125, .125, .125))
        wall = self.box("wall", (.001, 2, 2), (4, -.5, -.5))
        index = self.index().with_occupant(actor).with_occupant(wall)
        self.assertEqual(index.query(actor.parts, exclude_id="actor").ids, ())
        self.assertEqual(index.query(translate(actor, (10, 0, 0)).parts).ids, ())
        report = sweep_translation(index, "actor", (10, 0, 0))
        self.assertTrue(report.complete and report.known)
        self.assertEqual(len(report.contacts), 1)
        contact = report.contacts[0]
        self.assertEqual(contact.id, "wall")
        self.assertAlmostEqual(contact.entry, .3875)
        self.assertAlmostEqual(contact.exit, .4001)
        self.assertFalse(contact.initial_overlap)

    def test_diagonal_broad_envelope_does_not_create_a_false_encounter(self):
        actor = self.box("actor", (.25, .25, .25))
        target = self.box("target", (.25, .25, .25), (1, 3, 0))
        index = self.index().with_occupant(target)
        envelope = Bounds((0, 0, 0), (4.25, 4.25, .25))
        self.assertEqual(index.query((envelope,)).ids, ("target",))
        report = sweep_parts(index, actor.parts, (4, 4, 0))
        self.assertEqual(report.contacts, ())
        self.assertTrue(report.complete)
        self.assertEqual(report.pair_tests, 2)

    def test_union_opening_keeps_its_passage_during_translation(self):
        doorway = Occupant("opening", (
            Bounds.from_size((.125, .125, 2)),
            Bounds.from_size((.125, .125, 2), (.875, 0, 0)),
            Bounds.from_size((.75, .125, .125), (.125, 0, 1.875)),
        ))
        index = self.index().with_occupant(doorway)
        free = self.box("pipe", (.125, .125, .125), (.375, -1, .75))
        blocked = self.box("pipe", (.125, .125, .125), (.0625, -1, .75))
        self.assertEqual(sweep_parts(index, free.parts, (0, 2, 0)).contacts, ())
        hit = sweep_parts(index, blocked.parts, (0, 2, 0))
        self.assertEqual(tuple(c.id for c in hit.contacts), ("opening",))
        self.assertTrue(hit.complete)
        self.assertEqual(len(index.get("opening").parts), 3)

    def test_initial_contact_moving_away_or_resting_is_not_penetration(self):
        actor, target = self.box("actor"), self.box("target", at=(1, 0, 0))
        for delta in ((-1, 0, 0), (0, 0, 0), (0, 2, 0)):
            with self.subTest(delta=delta):
                self.assertIsNone(sweep_pair(actor, delta, target).contact)
        entering = sweep_pair(actor, (.5, 0, 0), target).contact
        self.assertEqual((entering.entry, entering.exit, entering.initial_overlap), (0, 1, False))

    def test_arriving_at_first_contact_and_instantaneous_grazing_are_not_hits(self):
        actor = self.box("actor", at=(-1, 0, 0))
        target = self.box("target", at=(1, 0, 0))
        self.assertIsNone(sweep_pair(actor, (1, 0, 0), target).contact)
        actor = self.box("actor")
        target = self.box("corner", at=(2, 0, 0))
        self.assertIsNone(sweep_pair(actor, (2, 2, 0), target).contact)

    def test_initial_overlap_is_reported_even_when_ending_outside(self):
        actor, target = self.box("actor"), self.box("target", at=(.5, 0, 0))
        contact = sweep_pair(actor, (-2, 0, 0), target).contact
        self.assertEqual((contact.entry, contact.exit, contact.initial_overlap), (0, .25, True))

    def test_relative_translation_handles_opposite_and_shared_motion(self):
        actor, target = self.box("actor"), self.box("target", at=(4, 0, 0))
        contact = sweep_pair(actor, (4, 0, 0), target, (-4, 0, 0)).contact
        self.assertEqual((contact.entry, contact.exit), (.375, .625))
        self.assertIsNone(sweep_pair(actor, (4, 0, 0), target, (4, 0, 0)).contact)
        self.assertEqual(sweep_pair(actor, (4, 0, 0), target, (-4, 0, 0)).contact,
                         sweep_pair(actor, (8, 0, 0), target).contact)

    def test_disconnected_union_reports_first_and_last_encounter_not_duration(self):
        actor = self.box("actor", (.5, .5, .5))
        target = Occupant("two-parts", (
            Bounds.from_size((.5, .5, .5), (2, 0, 0)),
            Bounds.from_size((.5, .5, .5), (6, 0, 0)),
        ))
        contact = sweep_pair(actor, (8, 0, 0), target).contact
        self.assertEqual((contact.entry, contact.exit), (.1875, .8125))
        self.assertIsNone(sweep_pair(translate(actor, (4, 0, 0)), (0, 0, 0), target).contact)

    def test_pair_queries_match_an_independent_critical_interval_oracle(self):
        rng = random.Random(40204)
        for case in range(120):
            objects = []
            for identity in ("a", "b"):
                parts = tuple(Bounds.from_size(
                    tuple(rng.randrange(1, 9) / 4 for _ in range(3)),
                    tuple(rng.randrange(-12, 13) / 4 for _ in range(3)),
                ) for _ in range(rng.randrange(1, 4)))
                objects.append(Occupant(identity, parts))
            da = tuple(rng.randrange(-16, 17) / 4 for _ in range(3))
            db = tuple(rng.randrange(-16, 17) / 4 for _ in range(3))
            tolerance = (0, .125, .25)[case % 3]
            expected = interval_oracle(objects[0], da, objects[1], db, tolerance)
            actual = sweep_pair(objects[0], da, objects[1], db, tolerance=tolerance)
            with self.subTest(case=case):
                self.assertTrue(actual.complete)
                self.assertEqual(actual.pair_tests, len(objects[0].parts) * len(objects[1].parts))
                if expected is None:
                    self.assertIsNone(actual.contact)
                else:
                    self.assertEqual((actual.contact.entry, actual.contact.exit,
                                      actual.contact.initial_overlap), expected)

    def test_indexed_sweeps_match_exhaustive_pair_oracle_for_multiple_bucket_sizes(self):
        rng = random.Random(4501)
        targets = [self.box(f"t-{i:02}", tuple(rng.randrange(1, 7) / 4 for _ in range(3)),
                            tuple(rng.randrange(-8, 9) / 2 for _ in range(3))) for i in range(24)]
        queries = [(self.box("query", tuple(rng.randrange(1, 7) / 4 for _ in range(3)),
                             tuple(rng.randrange(-8, 9) / 2 for _ in range(3))),
                    tuple(rng.randrange(-12, 13) / 2 for _ in range(3))) for _ in range(20)]
        expected = [tuple(sorted((interval_oracle(actor, delta, target), target.id)
                                 for target in targets if interval_oracle(actor, delta, target) is not None))
                    for actor, delta in queries]
        for bucket_size in (.5, 3, 7):
            index = self.index(bucket_size=bucket_size)
            for target in targets:
                index = index.with_occupant(target)
            for (actor, delta), answer in zip(queries, expected):
                result = sweep_parts(index, actor.parts, delta)
                with self.subTest(bucket_size=bucket_size, actor=actor):
                    self.assertTrue(result.complete)
                    wanted = sorted(((value[0], identity, value[1], value[2]) for value, identity in answer))
                    actual = [(c.entry, c.id, c.exit, c.initial_overlap) for c in result.contacts]
                    self.assertEqual(actual, wanted)

    def test_tolerance_is_strict_and_thinner_parts_never_exceed_it(self):
        actor = self.box("actor")
        target = self.box("target", at=(.75, 0, 0))
        self.assertIsNone(sweep_pair(actor, (0, 0, 0), target, tolerance=.25).contact)
        self.assertIsNotNone(sweep_pair(actor, (.125, 0, 0), target, tolerance=.25).contact)
        thin = self.box("thin", (.125, 1, 1), (.5, 0, 0))
        self.assertIsNone(sweep_pair(actor, (1, 0, 0), thin, tolerance=.125).contact)

    def test_zero_tolerance_broad_phase_preserves_exact_threshold_candidate(self):
        epsilon = 2 ** -54
        target = Occupant("thin-margin", (Bounds((-epsilon,) * 3, (1,) * 3),))
        actor = Occupant("actor", (Bounds((-1,) * 3, (2,) * 3),))
        index = self.index(tolerance=1).with_occupant(target)
        # The existing default floating subtraction rounds 1 + epsilon to 1.
        self.assertEqual(index.query(actor.parts).ids, ())
        result = sweep_parts(index, actor.parts, (0, 0, 0))
        self.assertTrue(result.complete)
        self.assertEqual(tuple(c.id for c in result.contacts), (target.id,))
        self.assertTrue(result.contacts[0].initial_overlap)

    def test_outward_envelope_keeps_an_encounter_hidden_by_endpoint_rounding(self):
        actor = self.box("actor")
        target = self.box("target", at=(1.2, 0, 0))
        index = self.index().with_occupant(target)
        exact = sweep_pair(actor, (.2, 0, 0), target)
        indexed = sweep_parts(index, actor.parts, (.2, 0, 0))
        self.assertIsNotNone(exact.contact)
        self.assertEqual(indexed.contacts, (exact.contact,))
        self.assertTrue(indexed.complete)
        # A domain ending at rounded float1.2 does not contain the exact affine
        # end 1 + float0.2, which is slightly larger than that float boundary.
        bounded = OccupancyIndex(Bounds((-1, -1, -1), (1.2, 2, 2)))
        report = sweep_parts(bounded, actor.parts, (.2, 0, 0))
        self.assertEqual((report.known, report.complete, report.reason),
                         (False, False, "unknown_region"))

    def test_budget_is_shared_by_broad_query_and_continuous_pair_tests(self):
        actor = self.box("actor")
        index = self.index(max_pair_tests=2).with_occupant(self.box("target", at=(2, 0, 0)))
        for budget in (0, 1):
            result = sweep_parts(index, actor.parts, (4, 0, 0), max_pair_tests=budget)
            self.assertFalse(result.complete)
            self.assertEqual(result.reason, "budget_exhausted")
            self.assertEqual(result.pair_tests, budget)
        result = sweep_parts(index, actor.parts, (4, 0, 0), max_pair_tests=2)
        self.assertTrue(result.complete)
        self.assertEqual(result.pair_tests, 2)
        with self.assertRaises(ValueError):
            sweep_parts(index, actor.parts, (4, 0, 0), max_pair_tests=3)
        empty = sweep_parts(self.index(), actor.parts, (4, 0, 0), max_pair_tests=0)
        self.assertEqual((empty.complete, empty.pair_tests, empty.contacts), (True, 0, ()))

    def test_union_pair_budget_and_partial_encounters_are_explicit(self):
        actor = self.box("actor")
        target = Occupant("target", (Bounds.from_size((1, 1, 1)),
                                     Bounds.from_size((1, 1, 1), (10, 0, 0))))
        none = sweep_pair(actor, (0, 0, 0), target, max_pair_tests=0)
        self.assertEqual((none.contact, none.complete, none.pair_tests), (None, False, 0))
        partial = sweep_pair(actor, (0, 0, 0), target, max_pair_tests=1)
        self.assertIsNotNone(partial.contact)
        self.assertFalse(partial.complete)
        self.assertTrue(sweep_pair(actor, (0, 0, 0), target, max_pair_tests=2).complete)

    def test_unknown_region_is_not_free_and_takes_priority_over_budget(self):
        actor = self.box("actor", at=(19, 0, 0))
        index = self.index().with_occupant(self.box("edge", (.5, 1, 1), (19.5, 0, 0)))
        for budget in (0, 100):
            result = sweep_parts(index, actor.parts, (2, 0, 0), max_pair_tests=budget)
            self.assertEqual((result.known, result.complete, result.reason),
                             (False, False, "unknown_region"))
        result = sweep_parts(index, actor.parts, (2, 0, 0))
        self.assertEqual(tuple(c.id for c in result.contacts), ("edge",))

    def test_named_frames_exclusion_and_snapshot_are_preserved(self):
        actor = self.box("actor", frame="room")
        target = self.box("target", at=(2, 0, 0), frame="room")
        index = self.index(frame="room").with_occupant(actor).with_occupant(target)
        before = index.items(), index.stats()
        report = sweep_translation(index, "actor", (4, 0, 0))
        self.assertEqual(tuple(c.id for c in report.contacts), ("target",))
        self.assertEqual(report.revision, index.revision)
        self.assertEqual((index.items(), index.stats()), before)
        with self.assertRaisesRegex(ValueError, "frame mismatch"):
            sweep_parts(index, actor.parts, (4, 0, 0), frame="elsewhere")
        with self.assertRaisesRegex(ValueError, "frame mismatch"):
            sweep_pair(actor, (1, 0, 0), self.box("other"))
        with self.assertRaises(KeyError):
            sweep_translation(index, "missing", (1, 0, 0))

    def test_large_relative_motion_avoids_overflow_in_intermediate_differences(self):
        actor = Occupant("a", (Bounds((-1e308, 0, 0), (-8e307, 1, 1)),))
        target = Occupant("b", (Bounds((8e307, 0, 0), (1e308, 1, 1)),))
        result = sweep_pair(actor, (1e308, 0, 0), target, (-1e308, 0, 0))
        self.assertTrue(result.complete)
        self.assertAlmostEqual(result.contact.entry, .8)
        self.assertEqual(result.contact.exit, 1)
        self.assertFalse(result.contact.initial_overlap)

    def test_giant_path_uses_bounded_broad_fallback_without_time_steps(self):
        index = OccupancyIndex(Bounds((-1e10,) * 3, (1e10,) * 3))
        actor = self.box("actor")
        index = index.with_occupant(self.box("target", at=(1e8, 0, 0)))
        result = sweep_parts(index, actor.parts, (1e9, 0, 0))
        self.assertTrue(result.complete and result.fallback)
        self.assertEqual((result.bucket_visits, result.pair_tests, result.candidates), (0, 2, 1))
        self.assertEqual(tuple(c.id for c in result.contacts), ("target",))

    def test_nonrepresentable_endpoints_and_time_intervals_fail_explicitly(self):
        actor = self.box("actor")
        for delta in ((1e308, 0, 0), (math.inf, 0, 0)):
            with self.assertRaises(ValueError):
                translate(actor, delta)
            with self.assertRaises(ValueError):
                sweep_pair(actor, delta, self.box("target"))
        wide = Occupant("wide", (Bounds((0, 0, 0), (1e300, 1, 1)),))
        tiny = Occupant("tiny", (Bounds((0, 0, 0), (1e-300, 1, 1)),))
        with self.assertRaisesRegex(ValueError, "not distinguishable"):
            sweep_pair(wide, (1e300, 0, 0), tiny)
        far = Occupant("far", (Bounds((1e20, 0, 0), (1.1e20, 1, 1)),))
        with self.assertRaisesRegex(ValueError, "translation is not distinguishable"):
            translate(far, (1, 0, 0))

    def test_invalid_inputs_are_rejected_without_state_change(self):
        actor, target = self.box("actor"), self.box("target", at=(2, 0, 0))
        index = self.index().with_occupant(actor).with_occupant(target)
        before = index.items(), index.stats()
        for delta in ((1, 2), (True, 0, 0), ("1", 0, 0), (math.nan, 0, 0), (10 ** 400, 0, 0)):
            with self.subTest(delta=delta):
                for operation in (lambda: translate(actor, delta),
                                  lambda: sweep_translation(index, "actor", delta),
                                  lambda: sweep_pair(actor, delta, target)):
                    with self.assertRaises((ValueError, TypeError)):
                        operation()
        for budget in (-1, True, 1_000_001):
            with self.assertRaises((ValueError, TypeError)):
                sweep_pair(actor, (1, 0, 0), target, max_pair_tests=budget)
        for tolerance in (-1, True, math.inf, math.nan):
            with self.assertRaises((ValueError, TypeError)):
                sweep_pair(actor, (1, 0, 0), target, tolerance=tolerance)
        for parts in ((), (object(),), actor.parts * 129):
            with self.assertRaises((ValueError, TypeError)):
                sweep_parts(index, parts, (1, 0, 0))
        self.assertEqual((index.items(), index.stats()), before)

    def test_reports_and_contacts_are_immutable(self):
        actor, target = self.box("actor"), self.box("target", at=(2, 0, 0))
        pair = sweep_pair(actor, (4, 0, 0), target)
        report = sweep_parts(self.index().with_occupant(target), actor.parts, (4, 0, 0))
        for value, name, changed in ((pair, "complete", False), (pair.contact, "id", "other"),
                                     (report, "contacts", ()), (report.contacts[0], "entry", .9)):
            with self.subTest(field=name), self.assertRaises(FrozenInstanceError):
                setattr(value, name, changed)

    def test_import_needs_only_occupancy_and_standard_library(self):
        code = "import sys; import noyau.motion; assert {x for x in sys.modules if x.startswith('noyau.')} == {'noyau.occupancy', 'noyau.motion'}; assert 'tkinter' not in sys.modules"
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
