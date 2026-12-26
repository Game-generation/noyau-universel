"""Independent occupancy checks, bounded storage and unchanged snapshots."""

from dataclasses import FrozenInstanceError
from fractions import Fraction
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import occupancy
from noyau.occupancy import Bounds, Occupant, OccupancyIndex, OverlapPolicy


def exhaustive(parts, items, tolerance=0.0, exclude=None):
    """Independent exact interval oracle on the supplied binary float values.

    It never uses the bucket candidates or any production overlap helper.
    The randomized cases use dyadic coordinates, so comparisons are exact.
    """
    result = []
    for item in items:
        if item.id == exclude:
            continue
        for first in parts:
            found = False
            for second in item.parts:
                intersection = [min(Fraction(first.upper[axis]), Fraction(second.upper[axis]))
                                - max(Fraction(first.lower[axis]), Fraction(second.lower[axis]))
                                for axis in range(3)]
                if all(width > Fraction(tolerance) for width in intersection):
                    result.append(item.id)
                    found = True
                    break
            if found:
                break
    return tuple(sorted(result))


class OccupancyTests(unittest.TestCase):
    def index(self, **kwargs):
        return OccupancyIndex(Bounds((-20, -20, -20), (20, 20, 20)), **kwargs)

    def box(self, identity="one", size=(1, 1, 1), at=(0, 0, 0), **kwargs):
        return Occupant(identity, (Bounds.from_size(size, at),), **kwargs)

    def test_whole_large_object_is_one_record_not_a_cell_population(self):
        whole = self.box("whole", (6, 3, 2))
        index = self.index().with_occupant(whole)
        self.assertEqual(len(index), 1)
        self.assertIs(index.get("whole"), whole)
        self.assertEqual(len(index.get("whole").parts), 1)
        self.assertEqual(index.stats()["indexed_references"], 2)
        self.assertEqual(index.stats()["large_items"], 0)
        self.assertTrue(index.check(self.box("beside", at=(6, 0, 0))).allowed)
        self.assertFalse(index.check(self.box("inside", at=(1, 1, 0))).allowed)

    def test_opening_keeps_its_hole_and_detects_a_thin_element_in_a_post(self):
        doorway = Occupant("opening", (
            Bounds.from_size((.125, .125, 2)),
            Bounds.from_size((.125, .125, 2), (.875, 0, 0)),
            Bounds.from_size((.75, .125, .125), (.125, 0, 1.875)),
        ))
        index = self.index().with_occupant(doorway)
        free = self.box("pipe", (.5, .04, .04), (.25, .02, 1))
        blocked = self.box("pipe", (.5, .04, .04), (.1, .02, 1))
        self.assertTrue(index.check(free).allowed)
        result = index.check(blocked)
        self.assertFalse(result.allowed)
        self.assertEqual(result.conflicts, ("opening",))
        self.assertEqual(len(index.get("opening").parts), 3)

    def test_faces_edges_and_vertices_touch_without_interior_overlap(self):
        index = self.index().with_occupant(self.box())
        for at in ((1, 0, 0), (1, 1, 0), (1, 1, 1), (-1, 0, 0), (0, 0, 1)):
            with self.subTest(at=at):
                self.assertEqual(index.query((Bounds.from_size((1, 1, 1), at),)).ids, ())
        self.assertEqual(index.query((Bounds.from_size((1, 1, 1), (.999, 0, 0)),)).ids, ("one",))

    def test_overlap_tolerance_is_explicit_and_domain_containment_stays_strict(self):
        candidate = self.box("thin-intrusion", at=(.995, 0, 0))
        exact = self.index().with_occupant(self.box())
        tolerant = self.index(tolerance=.01).with_occupant(self.box())
        self.assertFalse(exact.check(candidate).allowed)
        self.assertTrue(tolerant.check(candidate).allowed)
        outer = Occupant("outside", (Bounds((19.5, 0, 0), (20.000001, 1, 1)),))
        self.assertEqual(tolerant.check(outer).reason, "unknown_region")
        self.assertEqual(tolerant.query(outer.parts).known, False)

    def test_fine_details_are_not_rounded_to_the_construction_grid(self):
        thin = self.box("wire", (2.5, .001, .001), (-1.25, .011, .031))
        index = self.index(bucket_size=4).with_occupant(thin)
        probe = Bounds.from_size((.1, .0005, .0005), (-.03, .01125, .03125))
        self.assertEqual(index.query((probe,)).ids, ("wire",))
        self.assertEqual(index.get("wire").parts, thin.parts)

    def test_indexed_queries_match_an_exhaustive_fraction_oracle(self):
        rng = random.Random(40203)
        items = []
        for ordinal in range(48):
            parts = []
            for _ in range(rng.randrange(1, 4)):
                at = tuple(rng.randrange(-40, 40) / 4 for _ in range(3))
                size = tuple(rng.randrange(1, 9) / 4 for _ in range(3))
                parts.append(Bounds.from_size(size, at))
            items.append(Occupant(f"item-{ordinal:02}", tuple(parts)))
        queries = [(Bounds.from_size(tuple(rng.randrange(1, 18) / 4 for _ in range(3)),
                                    tuple(rng.randrange(-40, 40) / 4 for _ in range(3))),)
                   for _ in range(100)]
        queries.extend((item.parts for item in items[:8]))
        expected = [exhaustive(parts, items) for parts in queries]
        for bucket_size in (.5, 2.0, 7.0):
            index = self.index(bucket_size=bucket_size)
            for item in items:
                index = index.with_occupant(item)
            for parts, answer in zip(queries, expected):
                with self.subTest(bucket_size=bucket_size, parts=parts):
                    result = index.query(parts)
                    self.assertTrue(result.known and result.complete)
                    self.assertEqual(result.ids, answer)

    def test_bucket_boundaries_are_conservative_with_negative_and_adjacent_floats(self):
        domain = Bounds((-10, -10, -10), (10, 10, 10))
        for boundary in (-4.0, 0.0, 4.0):
            lower = math.nextafter(boundary, -math.inf)
            upper = math.nextafter(boundary, math.inf)
            shape = Bounds((lower, .1, .1), (upper, .2, .2))
            item = Occupant("boundary", (shape,))
            for bucket_size in (.1, .5, 4.0):
                with self.subTest(boundary=boundary, bucket_size=bucket_size):
                    index = OccupancyIndex(domain, bucket_size=bucket_size).with_occupant(item)
                    self.assertEqual(index.query((shape,)).ids, ("boundary",))

    def test_unknown_region_is_incomplete_even_when_no_overlap_was_found(self):
        index = self.index()
        outside = self.box("outside", (1, 1, 1), (20, 0, 0))
        report = index.query(outside.parts)
        self.assertEqual(report.ids, ())
        self.assertFalse(report.known)
        self.assertFalse(report.complete)
        self.assertEqual(report.reason, "unknown_region")
        self.assertFalse(index.check(outside, OverlapPolicy(allow_all=True)).allowed)
        with self.assertRaisesRegex(ValueError, "unknown_region"):
            index.with_occupant(outside)
        self.assertEqual(len(index), 0)

    def test_unknown_query_preserves_overlaps_found_in_the_known_part(self):
        index = self.index().with_occupant(self.box("edge", at=(19, 0, 0)))
        report = index.query((Bounds.from_size((2, 1, 1), (19.5, 0, 0)),))
        self.assertEqual(report.ids, ("edge",))
        self.assertEqual((report.known, report.complete, report.reason), (False, False, "unknown_region"))

    def test_pair_budget_never_turns_a_partial_answer_into_free_space(self):
        index = self.index(max_pair_tests=1)
        for name in ("a", "b", "c"):
            index = index.with_occupant(self.box(name))
        report = index.query(self.box("probe").parts)
        self.assertEqual(report.ids, ("a",))
        self.assertEqual(report.pair_tests, 1)
        self.assertEqual(report.candidates, 3)
        self.assertFalse(report.complete)
        self.assertEqual(report.reason, "budget_exhausted")
        decision = index.check(self.box("probe"), OverlapPolicy(allow_all=True))
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "budget_exhausted")
        no_work = index.query(self.box("probe").parts, max_pair_tests=0)
        self.assertEqual((no_work.pair_tests, no_work.ids, no_work.complete), (0, (), False))
        self.assertTrue(self.index().query(self.box().parts, max_pair_tests=0).complete)

    def test_budget_counts_part_pairs_and_exactly_finished_queries_are_complete(self):
        first = self.box("first", at=(0, 0, 0))
        second = self.box("second", at=(2, 0, 0))
        index = self.index(max_pair_tests=2).with_occupant(first).with_occupant(second)
        parts = (Bounds.from_size((3, 1, 1)),)
        report = index.query(parts)
        self.assertEqual((report.ids, report.pair_tests, report.complete), (("first", "second"), 2, True))
        with self.assertRaises(ValueError):
            index.query(parts, max_pair_tests=3)

    def test_policy_is_symmetric_explicit_and_separate_from_geometry(self):
        index = self.index().with_occupant(self.box("wall", category="solid"))
        pipe = self.box("pipe", category="conduit")
        policy = OverlapPolicy(allowed_pairs=(("solid", "conduit"), ("conduit", "solid")))
        self.assertEqual(policy.allowed_pairs, (("conduit", "solid"),))
        self.assertTrue(policy.permits("solid", "conduit"))
        self.assertTrue(policy.permits("conduit", "solid"))
        self.assertEqual(index.query(pipe.parts).ids, ("wall",))
        self.assertEqual(index.check(pipe).reason, "overlap")
        decision = index.check(pipe, policy)
        self.assertEqual((decision.allowed, decision.reason, decision.conflicts), (True, "allowed", ()))
        self.assertEqual(decision.overlap.ids, ("wall",))
        self.assertFalse(index.check(self.box("different", category="decoration"), policy).allowed)
        self.assertTrue(index.check(pipe, OverlapPolicy(allow_all=True)).allowed)

    def test_snapshot_can_record_overlapping_facts_without_implying_permission(self):
        index = self.index().with_occupant(self.box("a")).with_occupant(self.box("b"))
        self.assertEqual(len(index), 2)
        self.assertEqual(index.query(self.box("probe").parts).ids, ("a", "b"))
        self.assertEqual(index.check(self.box("a")).conflicts, ("b",))

    def test_noop_reuses_snapshot_and_a_local_change_reuses_other_coverage(self):
        a = self.box("a", at=(-5, 0, 0))
        b = self.box("b", at=(5, 0, 0))
        index = self.index().with_occupant(a).with_occupant(b)
        self.assertIs(index.with_occupant(self.box("a", at=(-5, 0, 0))), index)
        with patch.object(occupancy, "_coverage", wraps=occupancy._coverage) as coverage:
            changed = index.with_occupant(self.box("a", at=(-4.5, 0, 0)))
            self.assertEqual(coverage.call_count, 1)
        self.assertIs(changed.get("b"), b)
        self.assertIs(changed._entries["b"], index._entries["b"])
        self.assertIs(changed._entries["b"].cells, index._entries["b"].cells)
        self.assertEqual(changed.stats()["coverage_computations"], index.stats()["coverage_computations"] + 1)
        self.assertEqual(index.get("a"), a)
        self.assertEqual(changed.revision, index.revision + 1)

    def test_category_only_change_reuses_geometry_coverage(self):
        item = self.box()
        index = self.index().with_occupant(item)
        with patch.object(occupancy, "_coverage", side_effect=AssertionError("unnecessary coverage")):
            changed = index.with_occupant(Occupant(item.id, item.parts, "other"))
        self.assertIs(changed._entries[item.id].cells, index._entries[item.id].cells)
        self.assertEqual(changed.stats()["coverage_computations"], index.stats()["coverage_computations"])
        self.assertEqual(changed.get(item.id).category, "other")

    def test_removal_frees_only_its_memberships_and_old_snapshot_remains_usable(self):
        first = self.box("a", at=(0, 0, 0))
        second = self.box("b", at=(5, 0, 0))
        old = self.index().with_occupant(first).with_occupant(second)
        new = old.without("a")
        self.assertEqual(new.query(first.parts).ids, ())
        self.assertEqual(old.query(first.parts).ids, ("a",))
        self.assertIs(new._entries["b"], old._entries["b"])
        self.assertEqual(new.stats()["coverage_computations"], old.stats()["coverage_computations"])
        empty = new.without("b")
        self.assertEqual((len(empty), empty.stats()["buckets"], empty.stats()["references"]), (0, 0, 0))
        with self.assertRaises(KeyError):
            empty.without("a")

    def test_giant_objects_and_giant_queries_do_not_enumerate_their_cells(self):
        region = Bounds((-1e100, -1e100, -1e100), (1e100, 1e100, 1e100))
        giant = Occupant("giant", (Bounds((-1e90, -1e90, -1e90), (1e90, 1e90, 1e90)),))
        with patch.object(occupancy, "product", side_effect=AssertionError("giant grid enumeration")):
            index = OccupancyIndex(region).with_occupant(giant)
            report = index.query((region,))
        self.assertEqual((index.stats()["large_items"], index.stats()["references"]), (1, 1))
        self.assertEqual(index.stats()["indexed_references"], 0)
        self.assertEqual(index.stats()["buckets"], 0)
        self.assertEqual(report.ids, ("giant",))
        self.assertTrue(report.complete and report.fallback)
        self.assertEqual(report.bucket_visits, 0)
        self.assertEqual(index.query(self.box("probe").parts).ids, ("giant",))

    def test_overflowing_bucket_ratios_use_bounded_fallback(self):
        domain = Bounds((-1.7e308, -1.7e308, -1.7e308), (1.7e308, 1.7e308, 1.7e308))
        part = Bounds((1e308, 1e308, 1e308), (1.1e308, 1.1e308, 1.1e308))
        index = OccupancyIndex(domain, bucket_size=1e-300).with_occupant(Occupant("far", (part,)))
        result = index.query((part,))
        self.assertTrue(result.complete and result.fallback)
        self.assertEqual(result.ids, ("far",))
        self.assertEqual(index.stats()["large_items"], 1)

    def test_moving_between_large_and_bucket_storage_keeps_queries_consistent(self):
        index = self.index(bucket_size=1, max_cells_per_item=8)
        small = self.box("same", (.5, .5, .5), (.1, .1, .1))
        old = index.with_occupant(small)
        large = old.with_occupant(self.box("same", (12, 12, 12), (-6, -6, -6)))
        self.assertEqual(large.stats()["large_items"], 1)
        self.assertEqual(large.stats()["buckets"], 0)
        restored = large.with_occupant(small)
        self.assertEqual(restored.stats()["large_items"], 0)
        self.assertEqual(restored.query(small.parts).ids, ("same",))
        self.assertEqual(large.without("same").stats()["references"], 0)
        self.assertEqual(old.stats()["large_items"], 0)

    def test_reference_limit_is_checked_before_a_new_snapshot_is_published(self):
        index = self.index(max_total_references=2)
        first = self.box("a", (.5, .5, .5), (.2, .2, .2))
        second = self.box("b", (.5, .5, .5), (4.2, .2, .2))
        index = index.with_occupant(first).with_occupant(second)
        before = index.items(), index.stats()
        with self.assertRaisesRegex(ValueError, "reference capacity"):
            index.with_occupant(self.box("c", (.5, .5, .5), (8.2, .2, .2)))
        with self.assertRaisesRegex(ValueError, "reference capacity"):
            index.with_occupant(self.box("a", (8, .5, .5), (.2, .2, .2)))
        self.assertEqual((index.items(), index.stats()), before)
        moved = index.with_occupant(self.box("a", (.5, .5, .5), (16.2, .2, .2)))
        self.assertEqual(moved.stats()["references"], 2)
        self.assertEqual(index.get("a"), first)

    def test_item_limit_and_invalid_frame_leave_existing_snapshot_unchanged(self):
        index = self.index(max_items=1).with_occupant(self.box())
        before = index.items(), index.stats()
        with self.assertRaisesRegex(ValueError, "capacity"):
            index.with_occupant(self.box("second", at=(3, 0, 0)))
        wrong = self.box("one", frame="another-room")
        for operation in (lambda: index.with_occupant(wrong), lambda: index.check(wrong),
                          lambda: index.query(wrong.parts, frame=wrong.frame)):
            with self.assertRaisesRegex(ValueError, "frame mismatch"):
                operation()
        self.assertEqual((index.items(), index.stats()), before)
        self.assertEqual(index.get("one").frame, "world")

    def test_named_frame_is_explicit_and_query_exclusion_is_not_removal(self):
        index = self.index(frame="room-a").with_occupant(self.box(frame="room-a"))
        self.assertEqual(index.query(self.box().parts, frame="room-a").ids, ("one",))
        self.assertEqual(index.query(self.box().parts, exclude_id="one").ids, ())
        self.assertEqual(len(index), 1)
        self.assertTrue(index.check(self.box(frame="room-a")).allowed)

    def test_all_public_values_and_index_attributes_are_immutable(self):
        lower = [0, 0, 0]
        box = Bounds(lower, [1, 1, 1])
        parts = [box]
        item = Occupant("one", parts)
        index = self.index().with_occupant(item)
        lower[0] = 100
        parts.clear()
        self.assertEqual(item.parts, (Bounds((0, 0, 0), (1, 1, 1)),))
        for obj, attr, value in ((box, "lower", (1, 1, 1)), (item, "id", "two"),
                                 (index, "frame", "changed"), (index, "revision", 100),
                                 (index, "max_items", 100), (OverlapPolicy(), "allow_all", True)):
            with self.subTest(attribute=attr), self.assertRaises(FrozenInstanceError):
                setattr(obj, attr, value)
        with self.assertRaises(TypeError):
            index._entries["two"] = index._entries["one"]
        with self.assertRaises(TypeError):
            index._buckets[(0, 0, 0)] = frozenset()
        counters = index.stats()
        counters["items"] = 100
        self.assertEqual(index.stats()["items"], 1)

    def test_bounds_and_occupants_reject_invalid_or_unrepresentable_values(self):
        bad_bounds = (((0, 0), (1, 1, 1)), ((0, 0, 0), (0, 1, 1)),
                      ((0, 0, 0), (-1, 1, 1)), ((True, 0, 0), (1, 1, 1)),
                      ((0, 0, 0), (math.inf, 1, 1)), ((math.nan, 0, 0), (1, 1, 1)),
                      ((0, 0, 0), (10 ** 400, 1, 1)))
        for lower, upper in bad_bounds:
            with self.subTest(lower=lower, upper=upper), self.assertRaises((ValueError, TypeError)):
                Bounds(lower, upper)
        for size, at in (((0, 1, 1), (0, 0, 0)), ((1, 1, 1), (1e308, 0, 0)),
                         ((1e308, 1, 1), (1e308, 0, 0))):
            with self.assertRaises((ValueError, TypeError)):
                Bounds.from_size(size, at)
        part = Bounds.from_size((1, 1, 1))
        for kwargs in ({"id": "", "parts": (part,)}, {"id": " x", "parts": (part,)},
                       {"id": True, "parts": (part,)}, {"id": "x", "parts": ()},
                       {"id": "x", "parts": (part,) * 129}, {"id": "x", "parts": (object(),)},
                       {"id": "x", "parts": (part,), "frame": ""},
                       {"id": "x", "parts": (part,), "category": 3}):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, TypeError)):
                Occupant(**kwargs)

    def test_limit_policy_and_query_inputs_are_explicit(self):
        for kwargs in ({"bucket_size": 0}, {"bucket_size": True}, {"bucket_size": math.inf},
                       {"bucket_size": 10 ** 400}, {"tolerance": math.nan}, {"tolerance": -1},
                       {"tolerance": True}, {"max_items": True}, {"max_items": 0},
                       {"max_items": 10001}, {"max_cells_per_item": 257},
                       {"max_pair_tests": 1000001}, {"max_total_references": 250001},
                       {"max_total_references": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, TypeError)):
                self.index(**kwargs)
        for kwargs in ({"allow_all": 1}, {"allowed_pairs": (("a",),)},
                       {"allowed_pairs": (("a", True),)}, {"allowed_pairs": "a:b"}):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, TypeError)):
                OverlapPolicy(**kwargs)
        index = self.index()
        for kwargs in ({"max_pair_tests": True}, {"max_pair_tests": -1}, {"frame": True},
                       {"exclude_id": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, TypeError)):
                index.query(self.box().parts, **kwargs)
        with self.assertRaises(TypeError):
            index.check(self.box(), policy=True)

    def test_hand_written_vectors_are_language_neutral_input_output_examples(self):
        vectors = json.loads((Path(__file__).parent / "fixtures" / "c02c-vectors.json").read_text())
        self.assertEqual(vectors["profile"], "metric-aabb-union-v1")
        for vector in vectors["cases"]:
            with self.subTest(case=vector["name"]):
                index = OccupancyIndex(Bounds(*vector["known_bounds"]), tolerance=vector.get("tolerance", 0))
                for row in vector["occupants"]:
                    index = index.with_occupant(Occupant(row["id"], tuple(Bounds(*part) for part in row["parts"])))
                result = index.query(tuple(Bounds(*part) for part in vector["query_parts"]))
                expected = vector["expected"]
                self.assertEqual(list(result.ids), expected["ids"])
                self.assertEqual((result.known, result.complete, result.reason),
                                 (expected["known"], expected["complete"], expected["reason"]))

    def test_import_needs_no_graphics_clock_physics_or_other_family(self):
        code = "import sys; import noyau.occupancy; assert {x for x in sys.modules if x.startswith('noyau.')} == {'noyau.occupancy'}; assert 'tkinter' not in sys.modules"
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
