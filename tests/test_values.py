import copy
from dataclasses import FrozenInstanceError
from fractions import Fraction
import unittest

from noyau.contracts import ContractError, INT64_MAX, INT64_MIN, StableId
from noyau.values import Quantity, Unit


class ValueTests(unittest.TestCase):
    def setUp(self):
        self.dimension = StableId("dimension", "sample")
        self.base = Unit(StableId("unit", "base"), self.dimension)
        self.quarter = Unit(StableId("unit", "quarter"), self.dimension, Fraction(1, 4))

    def assert_code(self, code, function, *args):
        with self.assertRaises(ContractError) as caught:
            function(*args)
        self.assertEqual(caught.exception.code, code)

    def test_exact_signed_conversion_and_arithmetic(self):
        quantity = Quantity(Fraction(3, 2), self.base)
        deduction = Quantity(-2, self.quarter)
        self.assertEqual(quantity.convert_to(self.quarter).value, 6)
        self.assertEqual((quantity + deduction).value, 1)
        self.assertEqual((quantity - deduction).value, 2)
        self.assertEqual(deduction.convert_to(self.base).value, Fraction(-1, 2))
        self.assertEqual(quantity.convert_to(self.quarter).convert_to(self.base), quantity)
        self.assertEqual(quantity.value, Fraction(3, 2))
        self.assertIs((quantity + deduction).unit, self.base)

    def test_dimensions_and_conflicting_identity_rejected_without_mutation(self):
        original = Quantity(2, self.base)
        before = original.to_wire()
        other_dimension = Unit(StableId("unit", "different"), StableId("dimension", "other"))
        self.assert_code("incompatible_dimension", original.convert_to, other_dimension)
        self.assert_code("incompatible_dimension", original.__add__, Quantity(1, other_dimension))
        conflict = Unit(self.base.id, self.dimension, 2)
        self.assert_code("unit_conflict", original.convert_to, conflict)
        self.assertEqual(original.to_wire(), before)

    def test_no_lossy_or_implicit_numeric_input(self):
        for value in (True, False, 1.0, float("nan"), float("inf"), "1"):
            with self.subTest(value=value):
                self.assert_code("invalid_rational", Quantity, value, self.base)
                self.assert_code("invalid_rational", Unit, self.base.id, self.dimension, value)
        for scale in (0, -1, Fraction(-1, 3)):
            self.assert_code("invalid_scale", Unit, self.base.id, self.dimension, scale)
        self.assert_code("invalid_unit", Quantity, 1, "base")
        self.assert_code("invalid_unit", Unit, "unit", self.dimension)

    def test_bounds_apply_to_reduced_rationals_and_final_results(self):
        self.assertEqual(Quantity(Fraction(INT64_MAX * 3, 3), self.base).value, INT64_MAX)
        self.assertEqual(Quantity(INT64_MIN, self.base).value, INT64_MIN)
        self.assertEqual(Quantity(Fraction(1, INT64_MAX), self.base).value.denominator, INT64_MAX)
        for value in (INT64_MAX + 1, INT64_MIN - 1, Fraction(1, INT64_MAX + 1)):
            self.assert_code("integer_range", Quantity, value, self.base)
        doubled = Unit(StableId("unit", "double"), self.dimension, 2)
        right = Quantity(INT64_MAX, doubled)
        self.assert_code("integer_range", right.convert_to, self.base)
        self.assertEqual((Quantity(-INT64_MAX, self.base) + right).value, INT64_MAX)
        self.assert_code("integer_range", Quantity(INT64_MAX, self.base).__add__, Quantity(1, self.base))
        a = Quantity(Fraction(1, INT64_MAX), self.base)
        b = Quantity(Fraction(1, INT64_MAX - 1), self.base)
        self.assert_code("integer_range", a.__add__, b)
        self.assertEqual(a.value, Fraction(1, INT64_MAX))

    def test_wire_round_trip_preserves_large_values_and_isolated_records(self):
        quantity = Quantity(Fraction(2**53 + 1, 2), self.quarter)
        wire = quantity.to_wire()
        self.assertEqual(wire["value"], {"numerator": "9007199254740993", "denominator": "2"})
        self.assertEqual(Quantity.from_wire(wire), quantity)
        self.assertEqual(Unit.from_wire(self.quarter.to_wire()), self.quarter)
        wire["unit"]["id"]["value"] = "changed"
        wire["value"]["numerator"] = "0"
        self.assertEqual(quantity.value, Fraction(2**53 + 1, 2))
        self.assertEqual(quantity.unit.id.value, "quarter")
        with self.assertRaises(FrozenInstanceError):
            quantity.value = 0

    def test_wire_schema_version_and_rational_validation(self):
        original = Quantity(1, self.base).to_wire()
        for field, value, code in (
            ("schema", "unrecognised", "unsupported_schema"),
            ("version", 2, "unsupported_version"),
            ("version", True, "unsupported_version"),
        ):
            wire = copy.deepcopy(original)
            wire[field] = value
            before = copy.deepcopy(wire)
            self.assert_code(code, Quantity.from_wire, wire)
            self.assertEqual(wire, before)
        for numerator, denominator, code in (
            ("01", "1", "invalid_integer"),
            ("1", "0", "integer_range"),
            ("2", "4", "noncanonical_rational"),
            ("0", "2", "noncanonical_rational"),
            (str(INT64_MAX + 1), "1", "integer_range"),
            (1, "1", "invalid_integer"),
        ):
            wire = copy.deepcopy(original)
            wire["value"] = {"numerator": numerator, "denominator": denominator}
            self.assert_code(code, Quantity.from_wire, wire)
        wire = copy.deepcopy(original)
        wire["extra"] = True
        self.assert_code("invalid_record", Quantity.from_wire, wire)


if __name__ == "__main__":
    unittest.main()
