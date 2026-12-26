"""The conservative motion query must not rewrite a placement convention."""

import math
import unittest

from noyau.occupancy import Bounds, Occupant, OccupancyIndex


class QueryToleranceTests(unittest.TestCase):
    def setUp(self):
        self.index = OccupancyIndex(Bounds((-5, -5, -5), (5, 5, 5)), tolerance=.1)
        self.target = Occupant("thin", (Bounds.from_size((.05, 1, 1)),))
        self.index = self.index.with_occupant(self.target)
        self.proposal = Occupant("proposal", (Bounds.from_size((1, 1, 1), at=(-.5, 0, 0)),))

    def test_local_zero_tolerance_finds_thin_candidate_without_changing_policy(self):
        before = self.index.stats()
        self.assertEqual(self.index.query(self.proposal.parts).ids, ())
        self.assertEqual(self.index.query(self.proposal.parts, tolerance=0).ids, ("thin",))
        self.assertTrue(self.index.check(self.proposal).allowed)
        self.assertEqual(self.index.stats(), before)
        self.assertEqual(self.index.tolerance, .1)

    def test_local_tolerance_preserves_budget_and_unknown_semantics(self):
        report = self.index.query(self.proposal.parts, tolerance=0, max_pair_tests=0)
        self.assertFalse(report.complete)
        self.assertEqual(report.reason, "budget_exhausted")
        outside = (Bounds((-6, 0, 0), (1, 1, 1)),)
        report = self.index.query(outside, tolerance=0)
        self.assertFalse(report.known)
        self.assertEqual(report.reason, "unknown_region")

    def test_invalid_override_does_not_change_the_index(self):
        before = self.index.stats()
        for invalid in (-1, math.inf, math.nan, True, "0"):
            with self.subTest(value=invalid):
                with self.assertRaises((ValueError, TypeError)):
                    self.index.query(self.proposal.parts, tolerance=invalid)
        self.assertEqual(self.index.stats(), before)


if __name__ == "__main__":
    unittest.main()
