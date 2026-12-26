"""Independent exact-coordinate and topology checks for the C02a profile."""

from copy import deepcopy
from dataclasses import FrozenInstanceError, fields
from fractions import Fraction
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.contracts import ContractError, INT64_MAX, INT64_MIN, StableId
from noyau.spatial import (CellAddress, Endpoint, Frame, FrameSet, GridProfile,
                           Interface, InterfaceSet, InterfaceView, PlaceAddress,
                           Point, Vector, MAX_FRAMES, MAX_FRAME_DEPTH, MAX_INTERFACES)
from noyau.values import Quantity, Unit


def ident(value):
    return StableId("spatial-test", value)


def matrix_apply(axes, values):
    """Independent dense matrix calculation, not the implementation helper."""
    matrix = [[0 for _ in values] for _ in values]
    for row, axis in enumerate(axes):
        matrix[row][abs(axis) - 1] = 1 if axis > 0 else -1
    return tuple(sum(coefficient * item for coefficient, item in zip(row, values)) for row in matrix)


class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.space = ident("metric-space")
        self.m = Unit(ident("m"), ident("length"))
        self.cm = Unit(ident("cm"), ident("length"), Fraction(1, 100))
        self.root = Frame(ident("root"), self.space, 2, self.m)
        self.child = Frame(ident("child"), self.space, 2, self.cm, self.root.id,
                           (-2, 1), (10, -3))
        self.frames = FrameSet((self.child, self.root))
        self.a = PlaceAddress(ident("places"), ident("a"))
        self.b = PlaceAddress(ident("places"), ident("b"))

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_address_domains_and_representations_remain_distinct(self):
        self.assertNotEqual(self.a, PlaceAddress(ident("other"), self.a.place))
        left = CellAddress(ident("grid"), (-2, 4))
        self.assertNotEqual(left, CellAddress(ident("grid"), (-2, 4, 0)))
        self.assertNotEqual(left, CellAddress(ident("other"), (-2, 4)))
        self.assertNotEqual(self.a, CellAddress(self.a.space, (0, 0)))
        self.assertEqual(PlaceAddress.from_wire(self.a.to_wire()), self.a)
        self.assertEqual(CellAddress.from_wire(left.to_wire()), left)

    def test_address_numeric_bounds_and_exact_types(self):
        CellAddress(ident("grid"), (INT64_MIN, INT64_MAX))
        for indices in ((True, 1), (0.0, 1), (INT64_MAX + 1, 0)):
            self.assert_code("invalid_integer" if type(indices[0]) is not int else "integer_range",
                             CellAddress, ident("grid"), indices)
        for indices in ([0, 1], (0,), (0, 1, 2, 3)):
            self.assert_code("invalid_coordinates", CellAddress, ident("grid"), indices)
        class OtherId(StableId):
            pass
        self.assert_code("invalid_id", PlaceAddress, OtherId("spatial-test", "space"), ident("a"))

    def test_points_and_vectors_apply_different_translation_rules(self):
        point = Point(self.child.id, (200, 500), self.cm)
        vector = Vector(self.child.id, (200, 500), self.cm)
        self.assertEqual(self.frames.transform(point, self.root.id), Point(self.root.id, (5, -1), self.m))
        self.assertEqual(self.frames.transform(vector, self.root.id), Vector(self.root.id, (-5, 2), self.m))
        for value in (point, vector):
            self.assertEqual(self.frames.transform(self.frames.transform(value, self.root.id), self.child.id), value)

    def test_all_2d_and_3d_signed_axis_permutations_against_dense_oracle(self):
        checked = 0
        for dimensions in (2, 3):
            root = Frame(ident("root"), self.space, dimensions, self.m)
            coordinates = tuple(Fraction(index + 2, index + 1) for index in range(dimensions))
            shifts = tuple(Fraction(index - 3, 5) for index in range(dimensions))
            for permutation in itertools.permutations(range(1, dimensions + 1)):
                for signs in itertools.product((-1, 1), repeat=dimensions):
                    axes = tuple(axis * sign for axis, sign in zip(permutation, signs))
                    child = Frame(ident("child"), self.space, dimensions, self.cm, root.id, axes, shifts)
                    forest = FrameSet((child, root))
                    oriented = matrix_apply(axes, coordinates)
                    for kind in (Point, Vector):
                        original = kind(child.id, coordinates, self.cm)
                        expected = tuple(item / 100 + (shift if kind is Point else 0)
                                         for item, shift in zip(oriented, shifts))
                        converted = forest.transform(original, root.id)
                        self.assertEqual(converted, kind(root.id, expected, self.m))
                        self.assertEqual(forest.transform(converted, child.id), original)
                    checked += 1
        self.assertEqual(checked, 56)

    def test_sibling_path_includes_both_orientations_and_units(self):
        sibling = Frame(ident("sibling"), self.space, 2, self.m, self.root.id, (-1, 2), (3, 4))
        forest = FrameSet((self.child, sibling, self.root))
        original = Point(self.child.id, (200, 500), self.cm)
        converted = forest.transform(original, sibling.id)
        self.assertEqual(converted, Point(sibling.id, (-2, -5), self.m))
        self.assertEqual(forest.transform(converted, self.child.id), original)
        self.assertEqual(forest.transform(original, sibling.id, self.cm),
                         Point(sibling.id, (-200, -500), self.cm))

    def test_unit_conversion_at_same_frame_and_conflicting_definitions(self):
        p = Point(self.root.id, (100, -250), self.cm)
        self.assertEqual(self.frames.transform(p, self.root.id), Point(self.root.id, (1, Fraction(-5, 2)), self.m))
        other = Unit(ident("seconds"), ident("time"))
        self.assert_code("incompatible_dimension", self.frames.transform, Point(self.root.id, (1, 2), other), self.root.id)
        conflict = Unit(self.cm.id, self.cm.dimension, Fraction(1, 10))
        self.assert_code("unit_conflict", self.frames.transform, Point(self.root.id, (1, 2), conflict), self.root.id)
        self.assert_code("unit_conflict", self.frames.transform, p, self.root.id, conflict)
        self.assert_code("invalid_unit", self.frames.transform, p, self.root.id, "m")

    def test_definition_conflicts_are_detected_even_in_disconnected_roots(self):
        conflict = Frame(ident("other"), ident("other-space"), 2,
                         Unit(self.m.id, self.m.dimension, 2))
        self.assert_code("unit_conflict", FrameSet, (self.root, conflict))

    def test_conflicting_input_and_output_units_absent_from_forest_are_rejected(self):
        first = Unit(ident("external"), self.m.dimension, Fraction(1, 2))
        second = Unit(first.id, self.m.dimension, Fraction(1, 3))
        for kind in (Point, Vector):
            with self.subTest(kind=kind.__name__):
                original = kind(self.root.id, (2, 4), first)
                self.assertEqual(self.frames.transform(original, self.root.id),
                                 kind(self.root.id, (1, 2), self.m))
                self.assert_code("unit_conflict", self.frames.transform,
                                 original, self.root.id, second)

    def test_intermediate_overflow_can_cancel_before_publication(self):
        middle = Frame(ident("middle"), self.space, 2, self.m, self.root.id, offset=(-INT64_MAX, 0))
        child = Frame(ident("deep"), self.space, 2, self.m, middle.id, offset=(INT64_MAX, 0))
        forest = FrameSet((child, self.root, middle))
        point = Point(child.id, (INT64_MAX, 1), self.m)
        self.assertEqual(forest.transform(point, self.root.id), Point(self.root.id, (INT64_MAX, 1), self.m))
        self.assert_code("integer_range", forest.transform, point, middle.id)
        self.assertEqual(forest.transform(forest.transform(point, self.root.id), child.id), point)

    def test_only_final_reduced_coordinates_must_fit_the_public_profile(self):
        huge = Unit(ident("huge"), ident("length"), INT64_MAX)
        root = Frame(ident("huge-root"), self.space, 2, huge)
        child = Frame(ident("small-child"), self.space, 2, self.m, root.id)
        forest = FrameSet((root, child))
        p = Point(child.id, (INT64_MAX, -INT64_MAX), self.m)
        self.assertEqual(forest.transform(p, root.id), Point(root.id, (1, -1), huge))
        self.assert_code("integer_range", forest.transform, Point(root.id, (2, 0), huge), child.id)

    def test_unknown_disconnected_and_foreign_spaces_have_distinct_errors(self):
        p = Point(self.root.id, (0, 0), self.m)
        self.assert_code("unknown_frame", self.frames.transform, p, ident("missing"))
        self.assert_code("unknown_frame", self.frames.transform, Point(ident("missing"), (0, 0), self.m), self.root.id)
        other = Frame(ident("other"), self.space, 2, self.m)
        self.assert_code("disconnected_frames", FrameSet((self.root, other)).transform, p, other.id)
        foreign = Frame(ident("foreign"), ident("elsewhere"), 2, self.m)
        self.assert_code("space_mismatch", FrameSet((self.root, foreign)).transform, p, foreign.id)

    def test_frame_dimensions_and_missing_parents_are_rejected(self):
        self.assert_code("dimension_mismatch", self.frames.transform,
                         Point(self.root.id, (0, 0, 0), self.m), self.root.id)
        child3 = Frame(ident("child3"), self.space, 3, self.m, self.root.id)
        self.assert_code("dimension_mismatch", FrameSet, (self.root, child3))
        foreign = Frame(ident("foreign"), ident("elsewhere"), 2, self.m, self.root.id)
        self.assert_code("space_mismatch", FrameSet, (self.root, foreign))
        self.assert_code("unknown_frame", FrameSet, (self.child,))
        temporal = Frame(ident("seconds-frame"), self.space, 2, Unit(ident("s"), ident("time")), self.root.id)
        self.assert_code("incompatible_dimension", FrameSet, (self.root, temporal))

    def test_duplicate_frames_and_cycles_are_rejected(self):
        self.assert_code("duplicate_frame", FrameSet, (self.root, self.root))
        self.assert_code("frame_cycle", Frame, ident("a"), self.space, 2, self.m, ident("a"))
        a = Frame(ident("a"), self.space, 2, self.m, ident("b"))
        b = Frame(ident("b"), self.space, 2, self.m, ident("a"))
        self.assert_code("frame_cycle", FrameSet, (a, b))

    def test_forest_limits_and_nonrecursive_depth_validation(self):
        frames = [Frame(ident("0"), self.space, 2, self.m)]
        for index in range(1, MAX_FRAME_DEPTH):
            frames.append(Frame(ident(str(index)), self.space, 2, self.m, frames[-1].id))
        forest = FrameSet(tuple(reversed(frames)))
        p = Point(frames[-1].id, (1, 2), self.m)
        self.assertEqual(forest.transform(p, frames[0].id), Point(frames[0].id, (1, 2), self.m))
        frames.append(Frame(ident("too-deep"), self.space, 2, self.m, frames[-1].id))
        self.assert_code("frame_depth", FrameSet, tuple(frames))
        self.assert_code("frame_limit", FrameSet, (self.root,) * (MAX_FRAMES + 1))
        self.assertEqual(FrameSet(()).frames, ())

    def test_axis_inputs_roots_and_exact_numeric_policy(self):
        for axes in ((1, 1), (0, 2), (3, 1), (True, 2), [1, 2], (1, 2, 3)):
            self.assert_code("invalid_axes", Frame, ident("child"), self.space, 2, self.m, self.root.id, axes)
        self.assert_code("invalid_root", Frame, self.root.id, self.space, 2, self.m, None, (-1, 2))
        self.assert_code("invalid_root", Frame, self.root.id, self.space, 2, self.m, offset=(1, 0))
        self.assert_code("dimension_mismatch", Frame, ident("child"), self.space, 2, self.m, self.root.id, offset=(0, 0, 0))
        for number in (True, 1.0, "1", Fraction(1, INT64_MAX + 1)):
            self.assert_code("integer_range" if type(number) is Fraction else "invalid_rational",
                             Point, self.root.id, (number, 0), self.m)
        for number in (True, 1, 4):
            self.assert_code("invalid_integer" if type(number) is bool else "integer_range",
                             Frame, ident("root"), self.space, number, self.m)

    def test_half_metre_grid_is_optional_exact_and_sparse(self):
        half = GridProfile(ident("half-grid"), self.root.id, 2, Quantity(Fraction(1, 2), self.m))
        whole = GridProfile(ident("whole-grid"), self.root.id, 2, Quantity(1, self.m))
        p = Point(self.root.id, (Fraction(3, 2), Fraction(-1, 4)), self.m)
        self.assertEqual(half.locate(p), CellAddress(half.space, (3, -1)))
        self.assertEqual(whole.locate(p), CellAddress(whole.space, (1, -1)))
        self.assertEqual(half.corner(CellAddress(half.space, (3, -1))),
                         Point(self.root.id, (Fraction(3, 2), Fraction(-1, 2)), self.m))
        self.assertEqual(half.locate(Point(self.root.id, (150, -25), self.cm)), half.locate(p))
        # A distant address costs no allocation proportional to its indices.
        distant = CellAddress(half.space, (INT64_MAX, INT64_MIN))
        self.assertEqual(half.locate(half.corner(distant)), distant)
        self.assertFalse(hasattr(half, "cells"))

    def test_grid_cells_are_half_open_including_negative_coordinates(self):
        grid = GridProfile(ident("grid"), self.root.id, 2, Quantity(Fraction(1, 2), self.m))
        for value, expected in ((0, 0), (Fraction(1, 2), 1), (Fraction(-1, 2), -1),
                                (Fraction(-1, 100), -1), (Fraction(-51, 100), -2)):
            with self.subTest(value=value):
                self.assertEqual(grid.locate(Point(self.root.id, (value, 0), self.m)).indices[0], expected)
        self.assert_code("integer_range", grid.locate, Point(self.root.id, (INT64_MAX, 0), self.m))

    def test_grid_profiles_validate_spaces_frames_units_and_dimensions(self):
        grid = GridProfile(ident("grid"), self.root.id, 2, Quantity(1, self.m))
        self.assert_code("space_mismatch", grid.corner, CellAddress(ident("other"), (0, 0)))
        self.assert_code("dimension_mismatch", grid.corner, CellAddress(grid.space, (0, 0, 0)))
        self.assert_code("frame_mismatch", grid.locate, Point(self.child.id, (0, 0), self.m))
        self.assert_code("dimension_mismatch", grid.locate, Point(self.root.id, (0, 0, 0), self.m))
        self.assert_code("incompatible_dimension", grid.locate,
                         Point(self.root.id, (0, 0), Unit(ident("s"), ident("time"))))
        for amount in (0, -1):
            self.assert_code("invalid_grid_step", GridProfile, grid.space, self.root.id, 2, Quantity(amount, self.m))
        self.assert_code("invalid_quantity", GridProfile, grid.space, self.root.id, 2, 1)

    def test_interface_views_share_one_identity_and_reverse_without_mutation(self):
        a, b = Endpoint("known", self.a), Endpoint("known", self.b)
        interface = Interface(ident("boundary"), b, a)
        self.assertEqual(interface, Interface(ident("boundary"), a, b))
        left, right = interface.view_from(self.a), interface.view_from(self.b)
        self.assertIs(left.interface, right.interface)
        self.assertEqual(left.id, right.id)
        self.assertEqual((left.source, left.target), (right.target, right.source))
        self.assertEqual(left.orientation, -right.orientation)
        self.assertEqual(left.reversed(), right)
        self.assertEqual(left.reversed().reversed(), left)
        self.assert_code("unknown_endpoint", interface.view_from, PlaceAddress(self.a.space, ident("absent")))
        self.assert_code("invalid_orientation", InterfaceView, interface, True)

    def test_unknown_endpoint_is_not_an_exterior_or_a_missing_interface(self):
        known = Endpoint("known", self.a)
        unknown = Endpoint("unknown", self.b)
        exterior = Endpoint("exterior", self.b)
        self.assertNotEqual(unknown, exterior)
        interface = Interface(ident("boundary"), known, unknown)
        self.assertEqual(interface.view_from(self.a).target.status, "unknown")
        self.assertEqual(Endpoint.from_wire(unknown.to_wire()), unknown)
        self.assert_code("unknown_interface", InterfaceSet((interface,)).get, ident("missing"))
        self.assert_code("invalid_availability", Endpoint, "empty", self.b)
        self.assert_code("invalid_address", Endpoint, "exterior", None)
        self.assert_code("invalid_interface", Interface, ident("bad"), known, Endpoint("unknown", self.a))

    def test_distinct_passages_between_same_places_are_supported(self):
        first = Interface(ident("one"), Endpoint("known", self.a), Endpoint("known", self.b))
        second = Interface(ident("two"), first.first, first.second)
        collection = InterfaceSet((second, first))
        self.assertEqual(collection.get(first.id), first)
        self.assertEqual(collection.get(second.id), second)
        self.assertEqual(len(collection.interfaces), 2)
        self.assert_code("duplicate_interface", InterfaceSet, (first, first))
        self.assert_code("duplicate_interface", InterfaceSet,
                         (first, Interface(first.id, first.first, Endpoint("unknown", self.b))))

    def test_contradictory_availability_is_rejected_within_one_snapshot(self):
        one = Interface(ident("one"), Endpoint("known", self.a), Endpoint("unknown", self.b))
        two = Interface(ident("two"), Endpoint("known", self.a), Endpoint("exterior", self.b))
        self.assert_code("availability_conflict", InterfaceSet, (one, two))
        self.assert_code("interface_limit", InterfaceSet, (one,) * (MAX_INTERFACES + 1))
        self.assertEqual(InterfaceSet(()).interfaces, ())

    def test_public_values_are_frozen_and_exports_have_no_mutable_alias(self):
        interface = Interface(ident("boundary"), Endpoint("known", self.a), Endpoint("unknown", self.b))
        collection = InterfaceSet((interface,))
        before = self.frames.to_wire()
        exported = self.frames.to_wire()
        exported["frames"].clear()
        self.assertEqual(self.frames.to_wire(), before)
        wire = collection.to_wire()
        restored = InterfaceSet.from_wire(wire)
        wire["interfaces"][0]["second"]["status"] = "exterior"
        self.assertEqual(restored, collection)
        with self.assertRaises(FrozenInstanceError):
            self.root.parent = ident("new")
        with self.assertRaises(TypeError):
            self.frames._index[ident("extra")] = self.root
        with self.assertRaises(FrozenInstanceError):
            self.frames.frames = ()
        with self.assertRaises(TypeError):
            collection._index[interface.id] = interface

    def test_canonical_types_are_required_at_all_composition_boundaries(self):
        class OtherFrame(Frame): pass
        class OtherPoint(Point): pass
        class OtherVector(Vector): pass
        class OtherUnit(Unit): pass
        class OtherAddress(PlaceAddress): pass
        class OtherEndpoint(Endpoint): pass
        class OtherInterface(Interface): pass
        class OtherQuantity(Quantity): pass
        self.assert_code("invalid_frame", FrameSet,
                         (OtherFrame(ident("a"), self.space, 2, self.m),))
        self.assert_code("invalid_spatial_value", self.frames.transform,
                         OtherPoint(self.root.id, (0, 0), self.m), self.root.id)
        self.assert_code("invalid_spatial_value", self.frames.transform,
                         OtherVector(self.root.id, (0, 0), self.m), self.root.id)
        self.assert_code("invalid_unit", Point, self.root.id, (0, 0), OtherUnit(ident("m"), ident("length")))
        self.assert_code("invalid_address", Endpoint, "known", OtherAddress(self.a.space, self.a.place))
        self.assert_code("invalid_endpoint", Interface, ident("i"), OtherEndpoint("known", self.a), Endpoint("known", self.b))
        self.assert_code("invalid_interface", InterfaceSet,
                         (OtherInterface(ident("i"), Endpoint("known", self.a), Endpoint("known", self.b)),))
        self.assert_code("invalid_quantity", GridProfile, ident("g"), self.root.id, 2, OtherQuantity(1, self.m))

    def test_wire_round_trips_cover_every_portable_type(self):
        interface = Interface(ident("boundary"), Endpoint("known", self.a), Endpoint("unknown", self.b))
        values = [self.a, CellAddress(ident("cells"), (INT64_MIN, INT64_MAX)),
                  Point(self.child.id, (Fraction(1, 7), -2), self.cm),
                  Vector(self.root.id, (1, 2), self.m), self.root, self.child, self.frames,
                  GridProfile(ident("grid"), self.root.id, 2, Quantity(Fraction(1, 2), self.m)),
                  interface.first, interface, InterfaceSet((interface,))]
        for value in values:
            with self.subTest(type=type(value).__name__):
                restored = type(value).from_wire(codec.loads(codec.dumps(value.to_wire())))
                self.assertEqual(restored, value)
                self.assertEqual(codec.dumps(restored.to_wire()), codec.dumps(value.to_wire()))

    def test_subclasses_cannot_export_or_import_as_canonical_spatial_values(self):
        interface = Interface(ident("boundary"), Endpoint("known", self.a), Endpoint("unknown", self.b))
        values = (self.a, CellAddress(ident("cells"), (0, 0)),
                  Point(self.root.id, (0, 0), self.m), Vector(self.root.id, (0, 0), self.m),
                  self.root, self.frames,
                  GridProfile(ident("grid"), self.root.id, 2, Quantity(1, self.m)),
                  interface.first, interface, InterfaceSet((interface,)))
        for value in values:
            with self.subTest(kind=type(value).__name__):
                derived = type("Other" + type(value).__name__, (type(value),), {})
                self.assert_code("invalid_spatial_value", derived.from_wire, value.to_wire())
                arguments = {item.name: getattr(value, item.name) for item in fields(value) if item.init}
                # Definition sets validate their complete export at construction;
                # scalar values reject the same noncanonical type at to_wire.
                self.assert_code("invalid_spatial_value", lambda: derived(**arguments).to_wire())

    def test_closed_wire_schema_and_versions_are_checked_without_mutation(self):
        for value in (self.a, self.root, self.frames, Point(self.root.id, (0, 0), self.m)):
            for field, altered, code in (("schema", "other", "unsupported_schema"),
                                         ("version", True, "unsupported_version"),
                                         ("version", 2, "unsupported_version"),
                                         ("extra", None, "invalid_record")):
                with self.subTest(type=type(value).__name__, field=field):
                    wire = value.to_wire(); wire[field] = altered; before = deepcopy(wire)
                    self.assert_code(code, type(value).from_wire, wire)
                    self.assertEqual(wire, before)

    def test_import_rejects_noncanonical_numbers_order_and_nonlists(self):
        point = Point(self.root.id, (1, 2), self.m).to_wire()
        point["coordinates"][0] = {"numerator": "2", "denominator": "4"}
        self.assert_code("noncanonical_rational", Point.from_wire, point)
        point["coordinates"][0] = {"numerator": "01", "denominator": "1"}
        self.assert_code("invalid_integer", Point.from_wire, point)
        interface = Interface(ident("i"), Endpoint("known", self.a), Endpoint("known", self.b)).to_wire()
        interface["first"], interface["second"] = interface["second"], interface["first"]
        self.assert_code("noncanonical_interface", Interface.from_wire, interface)
        wire = self.root.to_wire(); wire["axes"] = None
        self.assert_code("invalid_axes", Frame.from_wire, wire)
        wire = self.frames.to_wire(); wire["frames"] = {}
        self.assert_code("frame_limit", FrameSet.from_wire, wire)

    def test_complete_codec_budgets_are_enforced_for_definition_sets(self):
        before = self.frames.to_wire()
        size = len(codec.dumps(before).encode())
        with patch.object(codec, "MAX_BYTES", size):
            self.assertEqual(FrameSet.from_wire(before), self.frames)
        with patch.object(codec, "MAX_BYTES", size - 1):
            self.assert_code("json_size", FrameSet.from_wire, before)
            self.assert_code("json_size", FrameSet, self.frames.frames)
        self.assertEqual(self.frames.to_wire(), before)
        interface = Interface(ident("i"), Endpoint("known", self.a), Endpoint("unknown", self.b))
        with patch.object(codec, "MAX_NODES", 10):
            self.assert_code("json_nodes", InterfaceSet, (interface,))

    def test_snapshot_order_is_independent_of_definition_submission_order(self):
        a = FrameSet((self.root, self.child)).to_wire()
        b = FrameSet((self.child, self.root)).to_wire()
        self.assertEqual(codec.dumps(a), codec.dumps(b))
        first = Interface(ident("one"), Endpoint("known", self.a), Endpoint("unknown", self.b))
        second = Interface(ident("two"), first.first, first.second)
        self.assertEqual(InterfaceSet((first, second)).to_wire(), InterfaceSet((second, first)).to_wire())

    def test_fresh_import_does_not_load_unrelated_families(self):
        code = "import json,sys; import noyau.spatial; print(json.dumps(sorted(x for x in sys.modules if x.startswith('noyau.'))))"
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code],
                                 cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, check=True)
        modules = set(json.loads(result.stdout))
        self.assertEqual(modules, {"noyau.codec", "noyau.contracts", "noyau.values", "noyau.spatial"})

    def test_portable_conformance_vectors(self):
        path = Path(__file__).parent / "fixtures/c02a-vectors.json"
        document = json.loads(path.read_text())
        self.assertEqual(document["schema"], "noyau.c02a_vectors")
        for case in document["cases"]:
            with self.subTest(name=case["name"]):
                def execute():
                    frames = FrameSet.from_wire(case["frames"])
                    value_type = Point if case["input"]["schema"] == "noyau.point" else Vector
                    value = value_type.from_wire(case["input"])
                    result = frames.transform(value, StableId.from_wire(case["target"]))
                    return result.to_wire()
                if "error" in case:
                    self.assert_code(case["error"], execute)
                else:
                    self.assertEqual(execute(), case["expected"])


if __name__ == "__main__":
    unittest.main()
