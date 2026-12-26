"""Boundary cases that matter for portable identity and origin records."""

import unittest

from noyau.contracts import (
    INT64_MAX, INT64_MIN, ContractError, Origin, StableId,
    checked_int, parse_integer,
)


class ContractTests(unittest.TestCase):
    def test_identity_roundtrip_and_namespace_separation(self):
        value = StableId("sample", "A-12")
        self.assertEqual(value, StableId.from_wire(value.to_wire()))
        self.assertNotEqual(value, StableId("other", "A-12"))
        wire = value.to_wire()
        wire["value"] = "changed"
        self.assertEqual(value.value, "A-12")

    def test_identity_rejects_empty_ambiguous_or_unbounded_values(self):
        for namespace, value in [
            ("", "a"), ("Name", "a"), ("é", "a"), ("a", ""),
            ("a", "has space"), ("a", "x" * 129), ("x" * 65, "a"),
            (True, "a"), ("a", 12),
        ]:
            with self.subTest(namespace=namespace, value=value):
                with self.assertRaises(ContractError) as error:
                    StableId(namespace, value)
                self.assertEqual(error.exception.code, "invalid_id")

    def test_record_rejects_missing_or_unknown_semantics(self):
        for wire in [
            {"namespace": "a"},
            {"namespace": "a", "value": "1", "extra": True},
            ["a", "1"],
        ]:
            with self.subTest(wire=wire):
                with self.assertRaises(ContractError):
                    StableId.from_wire(wire)

    def test_integer_contract_excludes_implicit_numeric_conversions(self):
        for value in [True, False, 1.0, "1", None]:
            with self.subTest(value=value):
                with self.assertRaises(ContractError) as error:
                    checked_int(value, "value")
                self.assertEqual(error.exception.code, "invalid_integer")

    def test_integer_bounds_survive_text_roundtrip(self):
        for value in [INT64_MIN, 0, INT64_MAX, 2**53 + 1]:
            self.assertEqual(value, parse_integer(str(value), "value"))
        for value in [str(INT64_MIN - 1), str(INT64_MAX + 1)]:
            with self.assertRaises(ContractError) as error:
                parse_integer(value, "value")
            self.assertEqual(error.exception.code, "integer_range")

    def test_noncanonical_integer_encodings_are_rejected(self):
        for value in [1, "+1", "01", "-0", " 1", "1.0", "1e2", "١", "9" * 1000]:
            with self.subTest(value=str(value)[:20]):
                with self.assertRaises(ContractError):
                    parse_integer(value, "value")

    def test_origin_requires_source_and_input_identity(self):
        source = StableId("source", "external")
        cause = StableId("input", "1")
        origin = Origin("boundary", source, cause)
        self.assertEqual(origin, Origin.from_wire(origin.to_wire()))
        wire = origin.to_wire()
        wire["source"]["value"] = "different"
        self.assertEqual(origin.source, source)
        for kind, producer, input_id in [
            ("unspecified", source, cause), ("input", None, cause),
            ("input", source, None), ([], source, cause),
        ]:
            with self.assertRaises(ContractError) as error:
                Origin(kind, producer, input_id)
            self.assertEqual(error.exception.code, "invalid_origin")


if __name__ == "__main__":
    unittest.main()
