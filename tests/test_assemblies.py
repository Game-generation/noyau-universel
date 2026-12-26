"""Static assembly contracts: ownership, references and exact partial balances."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.assemblies import (AdditiveProperty, Balance, Component, Contribution, MAX_COMPONENTS,
                              MAX_CONTRIBUTIONS, MAX_PROPERTIES, MAX_SELECTION, MAX_VIEWS,
                              Nomenclature, ViewReference)
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.values import Quantity, Unit


def ident(value):
    return StableId("assembly-test", value)


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.mass = AdditiveProperty(ident("mass"), ident("mass-dimension"))
        self.kg = Unit(ident("kg"), self.mass.dimension)
        self.g = Unit(ident("g"), self.mass.dimension, Fraction(1, 1000))
        self.origin = Origin("initial", ident("source"), ident("configuration"))

    def part(self, name, amount=None, children=(), unit=None, property_id=None):
        own = () if amount is None else (Contribution(property_id or self.mass.id, Quantity(amount, unit or self.kg)),)
        return Component(ident(name), self.origin, own, tuple(ident(child) for child in children))

    def catalogue(self, components=(), views=(), properties=None):
        return Nomenclature(ident("catalogue"), (self.mass,) if properties is None else properties,
                            components, views)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_two_views_and_overlapping_selections_count_each_instance_once(self):
        panel = self.part("panel", 2)
        support = self.part("support", 500, unit=self.g)
        frame = self.part("frame", 1, children=("panel", "support"))
        views = (ViewReference(ident("front"), panel.id), ViewReference(ident("back"), panel.id))
        catalogue = self.catalogue((support, frame, panel), views)
        selection = (catalogue.resolve_view(ident("front")).id,
                     catalogue.resolve_view(ident("back")).id, frame.id, frame.id)
        balance = catalogue.balance(selection, self.mass.id, self.kg)
        self.assertTrue(balance.complete)
        self.assertEqual(balance.total, Quantity(Fraction(7, 2), self.kg))
        self.assertEqual(balance.known_total, balance.total)
        self.assertEqual(balance.component_ids, (frame.id, panel.id, support.id))
        self.assertEqual(balance.roots, (frame.id, panel.id))
        self.assertEqual(catalogue.parent_of(panel.id), frame.id)
        self.assertEqual(catalogue.roots(), (frame.id,))

    def test_own_quantity_is_added_to_descendants_not_used_as_a_cached_total(self):
        catalogue = self.catalogue((self.part("parent", 7, ("child",)), self.part("child", 3)))
        self.assertEqual(catalogue.balance((ident("parent"),), self.mass.id, self.kg).total.value, 10)
        self.assertEqual(catalogue.balance((ident("child"),), self.mass.id, self.kg).total.value, 3)

    def test_missing_is_distinct_from_zero_including_on_structural_parents(self):
        unknown = self.part("unknown")
        zero = self.part("zero", 0)
        known = self.part("known", 2)
        group = self.part("group", children=("unknown", "zero", "known"))
        catalogue = self.catalogue((unknown, zero, known, group))
        balance = catalogue.balance((group.id,), self.mass.id, self.kg)
        self.assertFalse(balance.complete)
        self.assertIsNone(balance.total)
        self.assertEqual(balance.known_total, Quantity(2, self.kg))
        self.assertEqual(balance.missing_ids, (group.id, unknown.id))
        zero_balance = catalogue.balance((zero.id,), self.mass.id, self.kg)
        self.assertTrue(zero_balance.complete)
        self.assertEqual(zero_balance.total, Quantity(0, self.kg))
        self.assertEqual(catalogue.component(ident("absent")), None)
        self.assertIsNone(unknown.contribution(self.mass.id))
        self.assert_code("unknown_component", catalogue.balance, (ident("absent"),), self.mass.id, self.kg)

    def test_empty_selection_and_empty_catalogue_are_explicit_zero(self):
        catalogue = self.catalogue()
        report = catalogue.balance((), self.mass.id, self.kg)
        self.assertEqual(report.component_ids, ())
        self.assertEqual(report.total, Quantity(0, self.kg))
        self.assertEqual(catalogue.roots(), ())
        self.assertEqual(Nomenclature.from_state(catalogue.export_state()), catalogue)

    def test_unrelated_properties_are_not_implicitly_aggregated(self):
        volume = AdditiveProperty(ident("volume"), ident("volume-dimension"))
        litre = Unit(ident("litre"), volume.dimension)
        part = Component(ident("part"), self.origin,
                         (Contribution(self.mass.id, Quantity(2, self.kg)),
                          Contribution(volume.id, Quantity(3, litre))))
        catalogue = self.catalogue((part,), properties=(volume, self.mass))
        self.assertEqual(catalogue.balance((part.id,), volume.id, litre).total.value, 3)
        self.assertEqual(catalogue.balance((part.id,), self.mass.id, self.kg).total.value, 2)
        self.assert_code("unknown_property", catalogue.balance, (part.id,), ident("temperature"), self.kg)
        self.assert_code("incompatible_dimension", catalogue.balance, (part.id,), volume.id, self.kg)

    def test_signed_contributions_require_an_explicit_policy(self):
        negative = self.part("negative", -1)
        self.assert_code("negative_quantity", self.catalogue, (negative,))
        signed = AdditiveProperty(self.mass.id, self.mass.dimension, allow_negative=True)
        catalogue = self.catalogue((negative,), properties=(signed,))
        self.assertEqual(catalogue.balance((negative.id,), signed.id, self.kg).total.value, -1)
        self.assert_code("invalid_property", AdditiveProperty, self.mass.id, self.mass.dimension, 1, 1)

    def test_exact_unit_conversion_and_final_bound_without_intermediate_quantity(self):
        signed = AdditiveProperty(self.mass.id, self.mass.dimension, allow_negative=True)
        double = Unit(ident("double"), self.mass.dimension, 2)
        parts = (self.part("a", INT64_MAX, unit=double), self.part("b", -INT64_MAX))
        catalogue = self.catalogue(parts, properties=(signed,))
        self.assert_code("integer_range", parts[0].own_contributions[0].quantity.convert_to, self.kg)
        self.assertEqual(catalogue.balance(catalogue.roots(), self.mass.id, self.kg).total.value, INT64_MAX)
        self.assertEqual(catalogue.balance(catalogue.roots(), self.mass.id, double).total.value, Fraction(INT64_MAX, 2))

    def test_final_overflow_leaves_catalogue_unchanged(self):
        catalogue = self.catalogue((self.part("a", INT64_MAX), self.part("b", 1)))
        snapshot = codec.dumps(catalogue.export_state())
        self.assert_code("integer_range", catalogue.balance, catalogue.roots(), self.mass.id, self.kg)
        self.assertEqual(codec.dumps(catalogue.export_state()), snapshot)
        double = Unit(ident("double"), self.mass.dimension, 2)
        self.assertEqual(catalogue.balance(catalogue.roots(), self.mass.id, double).total.value, 2**62)

    def test_incompatible_and_conflicting_units_are_rejected(self):
        other = Unit(ident("other"), ident("other-dimension"))
        self.assert_code("incompatible_dimension", self.catalogue, (self.part("a", 1, unit=other),))
        conflicting = Unit(self.kg.id, self.kg.dimension, 2)
        self.assert_code("unit_conflict", self.catalogue,
                         (self.part("a", 1), self.part("b", 1, unit=conflicting)))
        catalogue = self.catalogue((self.part("a", 1),))
        self.assert_code("unit_conflict", catalogue.balance, (), self.mass.id, conflicting)
        self.assert_code("incompatible_dimension", catalogue.balance, (), self.mass.id, other)
        self.assert_code("invalid_unit", catalogue.balance, (), self.mass.id, "kg")

    def test_unit_conflicts_are_detected_across_different_properties(self):
        other_property = AdditiveProperty(ident("other-property"), ident("other-dimension"))
        conflicting = Unit(self.kg.id, other_property.dimension)
        parts = (self.part("a", 1), self.part("b", 2, unit=conflicting, property_id=other_property.id))
        self.assert_code("unit_conflict", self.catalogue, parts, properties=(self.mass, other_property))

    def test_undeclared_properties_and_missing_components_are_rejected(self):
        self.assert_code("unknown_property", self.catalogue, (self.part("a", 1, property_id=ident("other")),))
        self.assert_code("unknown_component", self.catalogue, (self.part("a", 1, ("absent",)),))
        self.assert_code("unknown_component", self.catalogue, (), (ViewReference(ident("view"), ident("absent")),))
        catalogue = self.catalogue((self.part("a", 1),))
        self.assertIsNone(catalogue.view(ident("absent")))
        self.assertIsNone(catalogue.definition(ident("absent")))
        self.assert_code("unknown_view", catalogue.resolve_view, ident("absent"))
        self.assert_code("unknown_component", catalogue.parent_of, ident("absent"))
        self.assertIsNone(catalogue.parent_of(ident("a")))

    def test_duplicate_declarations_are_errors_even_when_values_match(self):
        part = self.part("a", 1)
        view = ViewReference(ident("view"), part.id)
        self.assert_code("duplicate_property", self.catalogue, (), properties=(self.mass, self.mass))
        self.assert_code("duplicate_component", self.catalogue, (part, part))
        self.assert_code("duplicate_view", self.catalogue, (part,), (view, view))
        own = Contribution(self.mass.id, Quantity(1, self.kg))
        self.assert_code("duplicate_contribution", Component, ident("a"), self.origin, (own, own))
        self.assert_code("duplicate_reference", Component, ident("a"), self.origin, (), (ident("b"), ident("b")))

    def test_single_owner_does_not_prevent_multiple_nonowning_views(self):
        child = self.part("c", 1)
        self.assert_code("multiple_parents", self.catalogue,
                         (self.part("a", 0, ("c",)), self.part("b", 0, ("c",)), child))
        catalogue = self.catalogue((self.part("a", 0, ("c",)), child),
            (ViewReference(ident("v1"), child.id), ViewReference(ident("v2"), child.id)))
        self.assertEqual(catalogue.resolve_view(ident("v1")), catalogue.resolve_view(ident("v2")))

    def test_cycles_and_disconnected_cycles_are_rejected(self):
        for parts in ((self.part("a", 1, ("a",)),),
                      (self.part("a", 1, ("b",)), self.part("b", 2, ("a",))),
                      (self.part("root", 1), self.part("a", 1, ("b",)), self.part("b", 2, ("a",)))):
            with self.subTest(parts=[part.id for part in parts]):
                self.assert_code("composition_cycle", self.catalogue, parts)

    def test_deep_composition_uses_iterative_traversal_and_flat_wire_records(self):
        length = 1200
        parts = tuple(self.part(f"p{i:04}", children=() if i + 1 == length else (f"p{i+1:04}",))
                      for i in range(length))
        catalogue = self.catalogue(parts)
        result = catalogue.balance((parts[0].id,), self.mass.id, self.kg)
        self.assertEqual(len(result.component_ids), length)
        self.assertEqual(len(result.missing_ids), length)
        self.assertEqual(result.known_total.value, 0)
        restored = Nomenclature.from_state(catalogue.export_state())
        self.assertEqual(restored.balance((parts[0].id,), self.mass.id, self.kg), result)

    def test_inputs_queries_and_exports_do_not_expose_mutable_aliases(self):
        own = [Contribution(self.mass.id, Quantity(2, self.kg))]
        children = [ident("child")]
        root = Component(ident("root"), self.origin, own, children)
        child = self.part("child", 3)
        parts, definitions, views = [root, child], [self.mass], [ViewReference(ident("view"), root.id)]
        catalogue = self.catalogue(parts, views, definitions)
        before = catalogue.export_state()
        own.clear(); children.clear(); parts.clear(); definitions.clear(); views.clear()
        wire = catalogue.export_state()
        wire["components"][0]["origin"]["source"]["value"] = "changed"
        wire["components"].clear(); wire["properties"].clear(); wire["views"].clear()
        self.assertEqual(catalogue.export_state(), before)
        with self.assertRaises(FrozenInstanceError):
            catalogue.components = ()
        with self.assertRaises(FrozenInstanceError):
            root.children = ()
        with self.assertRaises(TypeError):
            catalogue._component_map[root.id] = child
        self.assertEqual(catalogue.balance((root.id,), self.mass.id, self.kg).total.value, 5)

    def test_collection_limits_precede_traversal_of_invalid_contents(self):
        for action in (
            lambda: Nomenclature(ident("n"), [None] * (MAX_PROPERTIES + 1), ()),
            lambda: self.catalogue([None] * (MAX_COMPONENTS + 1)),
            lambda: self.catalogue((), [None] * (MAX_VIEWS + 1)),
            lambda: Component(ident("c"), self.origin, [None] * (MAX_PROPERTIES + 1)),
            lambda: Component(ident("c"), self.origin, (), [None] * (MAX_COMPONENTS + 1)),
            lambda: self.catalogue().balance([None] * (MAX_SELECTION + 1), self.mass.id, self.kg),
        ):
            self.assert_code("capacity_exceeded", action)
        definitions = tuple(AdditiveProperty(ident(f"property-{i}"), self.mass.dimension) for i in range(MAX_PROPERTIES))
        own = tuple(Contribution(row.id, Quantity(0, self.kg)) for row in definitions)
        parts = tuple(Component(ident(f"component-{i}"), self.origin, own) for i in range(MAX_CONTRIBUTIONS // MAX_PROPERTIES + 1))
        self.assert_code("capacity_exceeded", self.catalogue, parts, properties=definitions)

    def test_collection_types_and_canonical_nested_values_are_strict(self):
        class OtherId(StableId): pass
        class OtherOrigin(Origin): pass
        class OtherQuantity(Quantity): pass
        class OtherUnit(Unit): pass
        class OtherProperty(AdditiveProperty): pass
        class OtherContribution(Contribution): pass
        class OtherComponent(Component): pass
        class OtherView(ViewReference): pass
        bad_id = OtherId("assembly-test", "bad")
        self.assert_code("invalid_id", self.part("a").contribution, bad_id)
        self.assert_code("invalid_id", AdditiveProperty, bad_id, self.mass.dimension)
        self.assert_code("invalid_origin", Component, ident("a"), OtherOrigin("initial", ident("s"), ident("c")))
        self.assert_code("invalid_quantity", Contribution, self.mass.id, OtherQuantity(1, self.kg))
        self.assert_code("invalid_contribution", OtherContribution, self.mass.id, Quantity(1, self.kg))
        self.assert_code("invalid_property", OtherProperty, self.mass.id, self.mass.dimension)
        self.assert_code("invalid_component", OtherComponent, ident("a"), self.origin)
        self.assert_code("invalid_view", OtherView, ident("v"), ident("a"))
        catalogue = self.catalogue((self.part("a", 1),))
        self.assert_code("invalid_unit", catalogue.balance, (), self.mass.id, OtherUnit(self.kg.id, self.kg.dimension))
        self.assert_code("invalid_id", catalogue.component, bad_id)
        self.assert_code("invalid_id", catalogue.resolve_view, bad_id)
        self.assert_code("invalid_id", catalogue.balance, (bad_id,), self.mass.id, self.kg)
        self.assert_code("invalid_collection", self.catalogue, iter(()))
        self.assert_code("invalid_collection", catalogue.balance, {ident("a")}, self.mass.id, self.kg)

    def test_public_roots_and_exports_reject_subtypes_without_erasing_identity(self):
        class OtherNomenclature(Nomenclature): pass
        class OtherBalance(Balance): pass
        self.assert_code("invalid_nomenclature", OtherNomenclature, ident("n"), (), ())
        self.assert_code("invalid_balance", OtherBalance, ident("n"), self.mass.id, (), (), Quantity(0, self.kg), ())
        part = self.part("a", 1)
        catalogue = self.catalogue((part,))
        report = catalogue.balance(catalogue.roots(), self.mass.id, self.kg)
        rows = ((self.mass, "invalid_property"), (part.own_contributions[0], "invalid_contribution"),
                (part, "invalid_component"), (ViewReference(ident("v"), part.id), "invalid_view"),
                (catalogue, "invalid_nomenclature"), (report, "invalid_balance"))
        for value, code in rows:
            with self.subTest(type=type(value).__name__):
                subtype = type("Other" + type(value).__name__, (type(value),), {})
                export = "export_state" if type(value) is Nomenclature else "to_wire"
                restore = "from_state" if type(value) is Nomenclature else "from_wire"
                self.assert_code(code, getattr(subtype, restore), getattr(value, export)())
                # Exercise the export boundary even for a foreign instance
                # created without the normal constructor.
                self.assert_code(code, getattr(type(value), export), object.__new__(subtype))

    def test_normalization_and_round_trip_preserve_values_and_canonical_order(self):
        a, b = self.part("a", 1000, unit=self.g), self.part("b", 2)
        root = self.part("root", 0, ("b", "a"))
        v1, v2 = ViewReference(ident("v1"), a.id), ViewReference(ident("v2"), a.id)
        catalogue = self.catalogue((root, b, a), (v2, v1))
        alternate = self.catalogue((a, root, b), (v1, v2))
        self.assertEqual(codec.dumps(catalogue.export_state()), codec.dumps(alternate.export_state()))
        self.assertEqual(Nomenclature.from_state(codec.loads(codec.dumps(catalogue.export_state()))), catalogue)
        self.assertEqual(AdditiveProperty.from_wire(self.mass.to_wire()), self.mass)
        self.assertEqual(Component.from_wire(root.to_wire()), root)
        self.assertEqual(Contribution.from_wire(a.own_contributions[0].to_wire()), a.own_contributions[0])
        self.assertEqual(ViewReference.from_wire(v1.to_wire()), v1)
        report = catalogue.balance((root.id,), self.mass.id, self.kg)
        self.assertEqual(Balance.from_wire(codec.loads(codec.dumps(report.to_wire()))), report)
        report.to_wire()["missing_ids"].append(ident("fake").to_wire())
        self.assertTrue(report.complete)

    def test_wire_records_are_closed_and_versioned(self):
        catalogue = self.catalogue((self.part("a", 1),), (ViewReference(ident("v"), ident("a")),))
        report = catalogue.balance(catalogue.roots(), self.mass.id, self.kg)
        values = [(self.mass, AdditiveProperty.from_wire),
                  (catalogue.components[0].own_contributions[0], Contribution.from_wire),
                  (catalogue.components[0], Component.from_wire),
                  (catalogue.views[0], ViewReference.from_wire),
                  (report, Balance.from_wire)]
        for value, read in values:
            for field, replacement, code in (("schema", "other", "unsupported_schema"),
                                              ("version", True, "unsupported_version"),
                                              ("version", 2, "unsupported_version"),
                                              ("extra", None, "invalid_record")):
                wire = value.to_wire(); wire[field] = replacement
                with self.subTest(type=type(value).__name__, field=field):
                    before = deepcopy(wire)
                    self.assert_code(code, read, wire)
                    self.assertEqual(wire, before)
        for field, replacement, code in (("schema", "other", "unsupported_schema"),
                                          ("version", True, "unsupported_version"),
                                          ("version", 2, "unsupported_version"),
                                          ("extra", None, "invalid_record")):
            wire = catalogue.export_state(); wire[field] = replacement
            self.assert_code(code, Nomenclature.from_state, wire)

    def test_import_revalidates_ownership_and_references_without_modifying_input(self):
        catalogue = self.catalogue((self.part("a", 1, ("b",)), self.part("b", 2)))
        baseline = catalogue.export_state()
        corruptions = []
        duplicate = deepcopy(baseline); duplicate["components"].append(deepcopy(duplicate["components"][0])); corruptions.append((duplicate, "duplicate_component"))
        cycle = deepcopy(baseline); cycle["components"][1]["children"] = [ident("a").to_wire()]; corruptions.append((cycle, "composition_cycle"))
        missing = deepcopy(baseline); missing["components"][0]["children"] = [ident("absent").to_wire()]; corruptions.append((missing, "unknown_component"))
        bad_quantity = deepcopy(baseline); bad_quantity["components"][0]["own_contributions"][0]["quantity"]["value"]["numerator"] = "01"; corruptions.append((bad_quantity, "invalid_integer"))
        for wire, code in corruptions:
            with self.subTest(code=code):
                before = deepcopy(wire)
                self.assert_code(code, Nomenclature.from_state, wire)
                self.assertEqual(wire, before)
        self.assertEqual(catalogue.export_state(), baseline)

    def test_import_rejects_nonlist_collections_and_unbounded_documents(self):
        catalogue = self.catalogue((self.part("a", 1),))
        for name in ("properties", "components", "views"):
            wire = catalogue.export_state(); wire[name] = {}
            self.assert_code("invalid_collection", Nomenclature.from_state, wire)
        wire = catalogue.export_state()
        wire["components"][0]["children"] = {}
        self.assert_code("invalid_collection", Nomenclature.from_state, wire)
        with patch.object(codec, "MAX_BYTES", 128):
            self.assert_code("json_size", Nomenclature.from_state, catalogue.export_state())
            self.assert_code("json_size", self.catalogue, (self.part("a", 1),))

    def test_balance_report_checks_its_own_reference_sets(self):
        self.assert_code("invalid_balance", Balance, ident("c"), self.mass.id,
                         (ident("absent"),), (), Quantity(0, self.kg), ())
        self.assert_code("invalid_balance", Balance, ident("c"), self.mass.id,
                         (), (), Quantity(0, self.kg), (ident("absent"),))
        self.assert_code("duplicate_reference", Balance, ident("c"), self.mass.id,
                         (), (ident("a"), ident("a")), Quantity(0, self.kg), ())

    def test_balance_report_rejects_locally_impossible_sums_and_selections(self):
        baseline = self.catalogue().balance((), self.mass.id, self.kg).to_wire()
        for roots, components, missing, amount in (
            ((), (), (), 42),
            ((), (ident("a"),), (), 1),
            ((), (ident("a"),), (ident("a"),), 0),
            ((ident("a"),), (ident("a"),), (ident("a"),), 1),
        ):
            with self.subTest(roots=roots, components=components, missing=missing, amount=amount):
                self.assert_code("invalid_balance", Balance, ident("c"), self.mass.id,
                                 roots, components, Quantity(amount, self.kg), missing)
                wire = deepcopy(baseline)
                wire.update(roots=[row.to_wire() for row in roots],
                            component_ids=[row.to_wire() for row in components],
                            missing_ids=[row.to_wire() for row in missing],
                            known_total=Quantity(amount, self.kg).to_wire())
                self.assert_code("invalid_balance", Balance.from_wire, wire)

    def test_inspection_needs_no_codec_or_domain_execution(self):
        catalogue = self.catalogue((self.part("a", 2),), (ViewReference(ident("v"), ident("a")),))
        before = catalogue.export_state()
        with patch.object(codec, "dumps", side_effect=AssertionError("unexpected codec")), \
             patch.object(codec, "loads", side_effect=AssertionError("unexpected codec")):
            for _ in range(3):
                self.assertEqual(catalogue.resolve_view(ident("v")).id, ident("a"))
                self.assertIsNone(catalogue.parent_of(ident("a")))
                self.assertEqual(catalogue.component(ident("a")).contribution(self.mass.id).quantity.value, 2)
                self.assertEqual(catalogue.definition(self.mass.id), self.mass)
                self.assertEqual(catalogue.roots(), (ident("a"),))
        self.assertEqual(catalogue.export_state(), before)

    def test_aggregate_size_is_rejected_before_full_wire_materialization(self):
        parts = tuple(self.part(name, 1) for name in ("a", "b", "c", "d"))
        entry_size = len(codec.dumps(parts[0].to_wire()).encode("utf-8"))
        with patch.object(codec, "MAX_BYTES", entry_size * 2), \
             patch.object(Nomenclature, "export_state", side_effect=AssertionError("premature full export")):
            self.assert_code("json_size", self.catalogue, parts)

    def test_published_balance_also_satisfies_complete_codec_budget(self):
        catalogue = self.catalogue((self.part("a", 2),))
        report = catalogue.balance(catalogue.roots(), self.mass.id, self.kg)
        encoded_size = len(codec.dumps(report.to_wire()).encode("utf-8"))
        baseline = catalogue.export_state()
        with patch.object(codec, "MAX_BYTES", encoded_size - 1):
            self.assert_code("json_size", catalogue.balance, catalogue.roots(), self.mass.id, self.kg)
            self.assert_code("json_size", Balance, report.catalogue_id, report.property_id,
                             report.roots, report.component_ids, report.known_total, report.missing_ids)
        with patch.object(codec, "MAX_BYTES", encoded_size):
            self.assertEqual(catalogue.balance(catalogue.roots(), self.mass.id, self.kg), report)
        self.assertEqual(catalogue.export_state(), baseline)

    def test_module_import_is_independent_of_other_families(self):
        script = """
import sys
import noyau.assemblies
for name in ('temporal', 'commands', 'delivery', 'spatial', 'relations'):
    assert 'noyau.' + name not in sys.modules, name
assert not any(name.startswith(('numpy', 'pygame', 'PySide', 'OpenGL')) for name in sys.modules)
"""
        result = subprocess.run([sys.executable, "-B", "-S", "-c", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_portable_vectors_match_independent_expected_balances(self):
        path = Path(__file__).parent / "fixtures" / "c02b-vectors.json"
        vectors = codec.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(vectors["schema"], "noyau.c02b_vectors")
        self.assertEqual(vectors["version"], 1)
        for case in vectors["cases"]:
            with self.subTest(case=case["name"]):
                catalogue = Nomenclature.from_state(case["catalogue"])
                unit = Unit.from_wire(case["output_unit"])
                roots = tuple(StableId.from_wire(identity) for identity in case["roots"])
                report = catalogue.balance(roots, StableId.from_wire(case["property_id"]), unit)
                expected = case["expected"]
                self.assertEqual(report.known_total.to_wire(), expected["known_total"])
                self.assertEqual(report.complete, expected["complete"])
                self.assertEqual(None if report.total is None else report.total.to_wire(), expected["total"])
                self.assertEqual([identity.to_wire() for identity in report.roots], expected["roots"])
                self.assertEqual([identity.to_wire() for identity in report.component_ids], expected["component_ids"])
                self.assertEqual([identity.to_wire() for identity in report.missing_ids], expected["missing_ids"])
                restored = Nomenclature.from_state(codec.loads(codec.dumps(catalogue.export_state())))
                self.assertEqual(restored.balance(roots, report.property_id, unit), report)
        for case in vectors["rejected_catalogues"]:
            with self.subTest(case=case["name"]):
                self.assert_code(case["error"], Nomenclature.from_state, case["catalogue"])


if __name__ == "__main__":
    unittest.main()
