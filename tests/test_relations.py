"""Conformance of the independent, static C03a relation profile."""

from contextlib import ExitStack
from copy import deepcopy
from dataclasses import FrozenInstanceError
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
from noyau.relations import (
    MAX_DIMENSIONS, MAX_LINKS, DimensionReading, RelationIndex, RelationLink,
    RelationValue, ScalarScale,
)


def ident(value):
    return StableId("test", value)


def node_count(value):
    if type(value) is dict:
        return 1 + sum(node_count(key) + node_count(child) for key, child in value.items())
    if type(value) is list:
        return 1 + sum(node_count(child) for child in value)
    return 1


class RelationsTests(unittest.TestCase):
    def setUp(self):
        self.scale = ScalarScale(ident("dimension"), 1, -1, 1)

    def link(self, name="ab", *, source="a", target="b", kind="association", context="work", dimensions=()):
        return RelationLink(ident(name), ident(source), ident(target), ident(kind), ident(context), dimensions)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_scale_and_values_are_exact_and_bounded(self):
        scale = ScalarScale(ident("wide"), INT64_MAX, INT64_MIN, INT64_MAX)
        value = RelationValue(scale, Fraction(2**53 + 1, 2))
        self.assertEqual(value.value, Fraction(2**53 + 1, 2))
        self.assertEqual(RelationValue.from_wire(value.to_wire()), value)
        self.assertEqual(value.to_wire()["value"], {"numerator": "9007199254740993", "denominator": "2"})
        self.assertEqual(ScalarScale.from_wire(scale.to_wire()), scale)
        tiny = RelationValue(self.scale, Fraction(1, INT64_MAX))
        self.assertEqual(tiny.value.denominator, INT64_MAX)
        for number in (-1, 0, 1):
            self.assertEqual(RelationValue(self.scale, number).value, Fraction(number))
        for number in (-2, 2):
            self.assert_code("value_out_of_range", RelationValue, self.scale, number)

    def test_scale_rejects_reversed_bounds_and_invalid_versions(self):
        self.assert_code("invalid_bounds", ScalarScale, ident("bad"), 1, 2, 1)
        for version in (0, -1, INT64_MAX + 1):
            self.assert_code("integer_range", ScalarScale, ident("bad"), version, 0, 1)
        for version in (True, 1.0, "1"):
            self.assert_code("invalid_integer", ScalarScale, ident("bad"), version, 0, 1)
        constant = ScalarScale(ident("constant"), 1, Fraction(1, 3), Fraction(1, 3))
        self.assertEqual(RelationValue(constant, Fraction(1, 3)).value, Fraction(1, 3))
        self.assert_code("value_out_of_range", RelationValue, constant, 0)

    def test_nonexact_numeric_inputs_do_not_acquire_a_value(self):
        class IntSubclass(int):
            pass
        class FractionSubclass(Fraction):
            pass
        for number in (True, False, 0.0, float("nan"), "0", IntSubclass(0), FractionSubclass(0)):
            with self.subTest(number=number):
                self.assert_code("invalid_rational", RelationValue, self.scale, number)
                self.assert_code("invalid_rational", ScalarScale, ident("bad"), 1, number, 1)
        for number in (INT64_MAX + 1, INT64_MIN - 1, Fraction(1, INT64_MAX + 1)):
            self.assert_code("integer_range", ScalarScale, ident("bad"), 1, number, number)

    def test_four_dimension_states_remain_distinct(self):
        empty = self.link("empty")
        unknown = self.link("unknown", dimensions=(RelationValue(self.scale),))
        zero = self.link("zero", dimensions=(RelationValue(self.scale, 0),))
        index = RelationIndex(ident("index"), (empty, unknown, zero))
        expected = (("missing", "missing_link", None), ("empty", "undeclared", None),
                    ("unknown", "unknown", None), ("zero", "known", Fraction(0)))
        for subject in (index, RelationIndex.from_wire(codec.loads(codec.dumps(index.to_wire())))):
            for name, status, value in expected:
                reading = subject.read_dimension(ident(name), self.scale.id)
                self.assertEqual((reading.status, reading.value), (status, value))
                self.assertEqual(reading.scale, self.scale if status in {"unknown", "known"} else None)
            self.assertIsNone(subject.get(ident("missing")))
            self.assertIsNone(subject.get(ident("empty")).dimension(self.scale.id))
            self.assertIsNone(subject.get(ident("unknown")).dimension(self.scale.id).value)
            self.assertEqual(subject.get(ident("zero")).dimension(self.scale.id).value, 0)

    def test_direction_context_and_type_are_never_inferred(self):
        link = self.link(dimensions=(RelationValue(self.scale, 0),))
        index = RelationIndex(ident("index"), (link,))
        self.assertEqual(index.query(source=ident("a"), target=ident("b"), context=ident("work")), (link,))
        self.assertEqual(index.query(source=ident("b"), target=ident("a")), ())
        self.assertEqual(index.query(context=ident("personal")), ())
        self.assertEqual(index.query(kind=ident("right-of-access")), ())
        self.assertEqual(index.query(source=ident("unknown-participant")), ())
        self.assertEqual(len(index.links), 1)

    def test_parallel_links_and_self_links_are_explicit_and_preserved(self):
        first = self.link("one")
        second = self.link("two", dimensions=(RelationValue(self.scale, 1),))
        own = self.link("self", source="a", target="a")
        index = RelationIndex(ident("index"), (second, own, first))
        self.assertEqual(index.query(source=ident("a"), target=ident("b")), (first, second))
        self.assertEqual(index.query(source=ident("a"), target=ident("a")), (own,))
        self.assertEqual(RelationIndex.from_wire(index.to_wire()), index)

    def test_duplicate_identity_is_rejected_even_for_equal_records(self):
        first = self.link()
        for second in (first, self.link(target="c"), self.link(dimensions=(RelationValue(self.scale, 0),))):
            self.assert_code("duplicate_relation", RelationIndex, ident("index"), (first, second))
        wire = RelationIndex(ident("index"), (first,)).to_wire()
        wire["links"].append(deepcopy(wire["links"][0]))
        self.assert_code("duplicate_relation", RelationIndex.from_wire, wire)

    def test_dimension_identity_is_unique_within_each_link(self):
        v1 = RelationValue(self.scale)
        v2 = RelationValue(ScalarScale(self.scale.id, 2, -2, 2), 0)
        for values in ((v1, v1), (v1, v2)):
            self.assert_code("duplicate_dimension", self.link, dimensions=values)
        original = self.link(dimensions=(v1,)).to_wire()
        original["dimensions"].append(deepcopy(original["dimensions"][0]))
        self.assert_code("duplicate_dimension", RelationLink.from_wire, original)

    def test_conflicting_scale_definitions_are_rejected_across_links(self):
        changed = ScalarScale(self.scale.id, self.scale.version, -10, 10)
        first = self.link("first", dimensions=(RelationValue(self.scale),))
        second = self.link("second", dimensions=(RelationValue(changed),))
        self.assert_code("scale_conflict", RelationIndex, ident("index"), (first, second))
        wire = RelationIndex(ident("index"), (first, self.link("second"))).to_wire()
        wire["links"][1]["dimensions"] = second.to_wire()["dimensions"]
        self.assert_code("scale_conflict", RelationIndex.from_wire, wire)

    def test_distinct_scale_versions_coexist_without_conversion(self):
        updated = ScalarScale(self.scale.id, 2, -100, 100)
        first = self.link("first", dimensions=(RelationValue(self.scale, 1),))
        second = self.link("second", dimensions=(RelationValue(updated, 50),))
        index = RelationIndex(ident("index"), (first, second))
        self.assertEqual(index.read_dimension(first.id, self.scale.id).scale.version, 1)
        self.assertEqual(index.read_dimension(second.id, self.scale.id).scale.version, 2)
        self.assertEqual(index.read_dimension(second.id, self.scale.id).value, 50)
        self.assertEqual(RelationIndex.from_wire(index.to_wire()), index)

    def test_collection_order_is_canonical_not_an_interaction_order(self):
        other = ScalarScale(ident("aaa"), 1, 0, 10)
        one = self.link("one", dimensions=(RelationValue(self.scale, 0), RelationValue(other, 3)))
        two = self.link("two")
        text = codec.dumps(RelationIndex(ident("index"), (one, two)).to_wire())
        for order in itertools.permutations((one, two)):
            self.assertEqual(codec.dumps(RelationIndex(ident("index"), order).to_wire()), text)
        wire = RelationIndex(ident("index"), (one, two)).to_wire()
        wire["links"].reverse()
        wire["links"][1]["dimensions"].reverse()
        self.assertEqual(codec.dumps(RelationIndex.from_wire(wire).to_wire()), text)
        self.assertEqual([value.scale.id.value for value in one.dimensions], ["aaa", "dimension"])

    def test_mutable_inputs_and_exported_documents_are_isolated(self):
        dimensions = [RelationValue(self.scale, 0)]
        link = self.link(dimensions=dimensions)
        links = [link]
        index = RelationIndex(ident("index"), links)
        before = index.to_wire()
        dimensions.clear()
        links.clear()
        exported = index.to_wire()
        exported["links"][0]["dimensions"][0]["scale"]["minimum"]["numerator"] = "-999"
        exported["links"][0]["source"]["value"] = "other"
        exported["links"].clear()
        self.assertEqual(index.to_wire(), before)
        restored = RelationIndex.from_wire(before)
        before["links"].clear()
        self.assertEqual(restored, index)

    def test_every_public_value_and_index_is_immutable(self):
        value = RelationValue(self.scale, 0)
        link = self.link(dimensions=(value,))
        index = RelationIndex(ident("index"), (link,))
        reading = index.read_dimension(link.id, self.scale.id)
        for target, name, replacement in ((self.scale, "minimum", -9), (value, "value", Fraction(1)),
            (link, "source", ident("other")), (index, "links", ()), (index, "max_links", 1),
            (reading, "status", "unknown")):
            with self.assertRaises(FrozenInstanceError):
                setattr(target, name, replacement)
        with self.assertRaises(TypeError):
            index._by_id[ident("other")] = link
        with self.assertRaises(TypeError):
            index._filters["source"][ident("other")] = (link,)

    def test_reading_does_not_decode_encode_or_mutate(self):
        link = self.link(dimensions=(RelationValue(self.scale, 0),))
        index = RelationIndex(ident("index"), (link,))
        before = index.to_wire()
        with ExitStack() as stack:
            for owner, name in ((codec, "loads"), (codec, "dumps"),
                                (RelationLink, "to_wire"), (ScalarScale, "to_wire")):
                stack.enter_context(patch.object(owner, name, side_effect=AssertionError("Unexpected conversion in a read")))
            for _ in range(10):
                self.assertEqual(index.get(link.id), link)
                self.assertEqual(index.query(source=link.source, context=link.context), (link,))
                self.assertEqual(index.read_dimension(link.id, self.scale.id).status, "known")
                self.assertEqual(index.read_dimension(ident("absent"), self.scale.id).status, "missing_link")
        self.assertEqual(index.to_wire(), before)

    def test_query_matches_an_exhaustive_oracle(self):
        links = tuple(self.link(f"l-{i}", source=f"p{i % 5}", target=f"p{(i * 3) % 7}",
                                kind=f"k{i % 3}", context=f"c{i % 4}") for i in range(36))
        index = RelationIndex(ident("index"), links)
        for source, target, kind, context in itertools.product((None, ident("p0"), ident("absent")),
                (None, ident("p3")), (None, ident("k1")), (None, ident("c2"))):
            filters = {name: value for name, value in (("source", source), ("target", target),
                       ("kind", kind), ("context", context)) if value is not None}
            expected = tuple(sorted((link for link in links if all(getattr(link, name) == value
                                     for name, value in filters.items())),
                                     key=lambda link: (link.id.namespace, link.id.value)))
            with self.subTest(filters=filters):
                self.assertEqual(index.query(**filters), expected)

    def test_cardinalities_are_checked_before_element_iteration(self):
        self.assert_code("capacity_exceeded", self.link, dimensions=[None] * (MAX_DIMENSIONS + 1))
        self.assert_code("capacity_exceeded", RelationIndex, ident("index"), [None, None], max_links=1)
        for value in (iter(()), {}, None, ""):
            self.assert_code("invalid_collection", self.link, dimensions=value)
            self.assert_code("invalid_collection", RelationIndex, ident("index"), value)
        for maximum in (0, -1, MAX_LINKS + 1):
            self.assert_code("integer_range", RelationIndex, ident("index"), (), max_links=maximum)
        for maximum in (True, 1.0, "1"):
            self.assert_code("invalid_integer", RelationIndex, ident("index"), (), max_links=maximum)
        self.assertEqual(RelationIndex(ident("empty"), (), max_links=1).query(), ())

    def test_query_cost_follows_present_candidates_not_capacity(self):
        links = tuple(self.link(f"l-{i}", source="rare" if i == 0 else "common", target="b")
                      for i in range(80))
        counts = []
        original_eq = StableId.__eq__
        for capacity in (len(links), MAX_LINKS):
            subject = RelationIndex(ident("index"), links, max_links=capacity)
            comparisons = 0

            def counted_eq(left, right):
                nonlocal comparisons
                comparisons += 1
                return original_eq(left, right)

            with patch.object(StableId, "__eq__", counted_eq):
                result = subject.query(source=ident("rare"), target=ident("b"))
            self.assertEqual(result, (links[0],))
            # A full scan of all 80 present links would exceed this bound.
            self.assertLessEqual(comparisons, 8)
            counts.append(comparisons)
        self.assertEqual(counts[0], counts[1])

    def test_exact_cardinality_limit_and_full_document_budget(self):
        links = (self.link("one"), self.link("two"))
        index = RelationIndex(ident("index"), links, max_links=2)
        wire = index.to_wire()
        byte_limit = len(codec.dumps(wire).encode("utf-8"))
        for name, boundary in (("MAX_BYTES", byte_limit), ("MAX_NODES", node_count(wire))):
            with self.subTest(limit=name), patch.object(codec, name, boundary):
                self.assertEqual(RelationIndex(ident("index"), links, max_links=2).to_wire(), wire)
                self.assertEqual(RelationIndex.from_wire(wire).to_wire(), wire)
            with self.subTest(limit=name, delta=-1), patch.object(codec, name, boundary - 1):
                self.assert_code("json_size" if name == "MAX_BYTES" else "json_nodes",
                                 RelationIndex, ident("index"), links, max_links=2)
                self.assert_code("json_size" if name == "MAX_BYTES" else "json_nodes",
                                 RelationIndex.from_wire, wire)
        self.assertEqual(index.to_wire(), wire)

    def test_admission_checks_link_byte_total_before_large_snapshot(self):
        one = self.link("one", dimensions=(RelationValue(self.scale, 0),))
        two = self.link("two", dimensions=(RelationValue(self.scale, 0),))
        single = len(codec.dumps(one.to_wire()).encode("utf-8"))
        with patch.object(codec, "MAX_BYTES", single + 10):
            self.assert_code("json_size", RelationIndex, ident("index"), (one, two))
        self.assertEqual(one.dimension(self.scale.id).value, 0)

    def test_all_identity_boundaries_reject_python_subclasses(self):
        class LocalId(StableId):
            pass
        bad = LocalId("test", "local")
        self.assert_code("invalid_scale", ScalarScale, bad, 1, 0, 1)
        valid = self.link()
        args = [valid.id, valid.source, valid.target, valid.kind, valid.context]
        for index in range(5):
            changed = args.copy()
            changed[index] = bad
            self.assert_code("invalid_relation", RelationLink, *changed)
        self.assert_code("invalid_id", RelationIndex, bad)
        subject = RelationIndex(ident("index"), (valid,))
        self.assert_code("invalid_id", subject.get, bad)
        self.assert_code("invalid_id", valid.dimension, bad)
        self.assert_code("invalid_id", subject.read_dimension, bad, self.scale.id)
        self.assert_code("invalid_id", subject.read_dimension, valid.id, bad)
        for name in ("source", "target", "kind", "context"):
            self.assert_code("invalid_id", subject.query, **{name: bad})

    def test_value_subclasses_are_not_portable_specializations(self):
        class LocalScale(ScalarScale):
            pass
        class LocalValue(RelationValue):
            pass
        class LocalLink(RelationLink):
            pass
        class LocalReading(DimensionReading):
            pass
        class LocalIndex(RelationIndex):
            pass
        self.assert_code("invalid_scale", LocalScale, ident("s"), 1, 0, 1)
        self.assert_code("invalid_dimension", LocalValue, self.scale, 0)
        self.assert_code("invalid_relation", LocalLink, ident("l"), ident("a"), ident("b"), ident("k"), ident("c"))
        self.assert_code("invalid_reading", LocalReading, "missing_link")
        self.assert_code("invalid_relations", LocalIndex, ident("index"))
        self.assert_code("invalid_scale", RelationValue, object(), 0)
        self.assert_code("invalid_dimension", self.link, dimensions=(object(),))
        self.assert_code("invalid_relation", RelationIndex, ident("index"), (object(),))

    def test_wire_records_are_closed_and_versioned(self):
        values = (self.scale, RelationValue(self.scale, 0), self.link(), RelationIndex(ident("index")))
        for value in values:
            decoder = type(value).from_wire
            original = value.to_wire()
            with self.subTest(type=type(value).__name__):
                for field, replacement, expected in (("schema", "unknown", "unsupported_schema"),
                    ("version", 2, "unsupported_version"), ("version", True, "unsupported_version"),
                    ("extra", None, "invalid_record")):
                    wire = deepcopy(original)
                    wire[field] = replacement
                    before = deepcopy(wire)
                    self.assert_code(expected, decoder, wire)
                    self.assertEqual(wire, before)
                removed = deepcopy(original)
                del removed["schema"]
                self.assert_code("invalid_record", decoder, removed)

    def test_wire_rationals_are_reduced_and_integer_strings_canonical(self):
        original = RelationValue(self.scale, 0).to_wire()
        for numerator, denominator, expected in (("0", "2", "noncanonical_rational"),
            ("2", "4", "noncanonical_rational"), ("01", "1", "invalid_integer"),
            ("-0", "1", "invalid_integer"), ("1", "0", "integer_range"),
            (0, "1", "invalid_integer"), (str(INT64_MAX + 1), "1", "integer_range")):
            wire = deepcopy(original)
            wire["value"] = {"numerator": numerator, "denominator": denominator}
            self.assert_code(expected, RelationValue.from_wire, wire)
        for version in ("01", True, 1):
            wire = self.scale.to_wire()
            wire["definition_version"] = version
            self.assert_code("invalid_integer", ScalarScale.from_wire, wire)
        wire = self.scale.to_wire()
        wire["definition_version"] = "0"
        self.assert_code("integer_range", ScalarScale.from_wire, wire)

    def test_nested_wire_errors_do_not_modify_live_index(self):
        subject = RelationIndex(ident("index"), (self.link(dimensions=(RelationValue(self.scale, 0),)),))
        original = subject.to_wire()
        cases = []
        for path, replacement in (
            (("max_links",), "0"), (("links",), {}),
            (("links", 0, "dimensions"), {}),
            (("links", 0, "dimensions", 0, "value"), True),
            (("links", 0, "dimensions", 0, "scale", "maximum"), {"numerator": "-2", "denominator": "1"}),
            (("links", 0, "source", "namespace"), "invalid name")):
            current = deepcopy(original)
            parent = current
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = replacement
            cases.append(current)
        for snapshot in cases:
            unchanged = deepcopy(snapshot)
            with self.assertRaises(ContractError):
                RelationIndex.from_wire(snapshot)
            self.assertEqual(snapshot, unchanged)
            self.assertEqual(subject.to_wire(), original)

    def test_reading_constructor_rejects_inconsistent_states(self):
        for status in ("missing", True, None, 1):
            self.assert_code("invalid_reading", DimensionReading, status)
        for status in ("missing_link", "undeclared"):
            self.assert_code("invalid_reading", DimensionReading, status, self.scale)
            self.assert_code("invalid_reading", DimensionReading, status, None, 0)
        self.assert_code("invalid_scale", DimensionReading, "unknown")
        self.assert_code("invalid_reading", DimensionReading, "unknown", self.scale, 0)
        self.assert_code("invalid_rational", DimensionReading, "known", self.scale, None)
        self.assert_code("value_out_of_range", DimensionReading, "known", self.scale, 2)
        self.assertEqual(DimensionReading("known", self.scale, 0).value, Fraction(0))

    def test_portable_vectors_match_independent_expected_answers(self):
        fixture = json.loads((Path(__file__).parent / "fixtures/c03a-vectors.json").read_text())
        def number(value):
            return None if value is None else Fraction(int(value["numerator"]), int(value["denominator"]))
        scales = {row["id"]: ScalarScale(ident(row["id"]), int(row["definition_version"]),
                      number(row["minimum"]), number(row["maximum"])) for row in fixture["scales"]}
        links = tuple(self.link(row["id"], source=row["source"], target=row["target"],
                      kind=row["kind"], context=row["context"],
                      dimensions=tuple(RelationValue(scales[value["scale"]], number(value["value"]))
                                       for value in row["dimensions"])) for row in fixture["links"])
        index = RelationIndex(ident("fixture"), links)
        for subject in (index, RelationIndex.from_wire(codec.loads(codec.dumps(index.to_wire())))):
            for row in fixture["queries"]:
                with self.subTest(query=row["filters"]):
                    result = subject.query(**{key: ident(value) for key, value in row["filters"].items()})
                    self.assertEqual([value.id.value for value in result], row["expected_ids"])
            for row in fixture["readings"]:
                with self.subTest(reading=row):
                    result = subject.read_dimension(ident(row["link"]), ident(row["dimension"]))
                    self.assertEqual((result.status, result.value), (row["status"], number(row["value"])))

    def test_module_import_and_example_need_no_time_space_or_runtime(self):
        code = '''
import sys
from noyau.contracts import StableId
from noyau.relations import ScalarScale, RelationValue, RelationLink, RelationIndex
id = lambda value: StableId("autonomous", value)
scale = ScalarScale(id("opinion"), 1, -1, 1)
link = RelationLink(id("link"), id("organization-a"), id("organization-b"), id("association"), id("context"), (RelationValue(scale, 0),))
index = RelationIndex(id("index"), (link,))
assert index.read_dimension(link.id, scale.id).status == "known"
assert index.query(source=link.target, target=link.source) == ()
loaded = {name for name in sys.modules if name.startswith("noyau.")}
assert loaded <= {"noyau.contracts", "noyau.values", "noyau.codec", "noyau.relations"}, loaded
'''
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
