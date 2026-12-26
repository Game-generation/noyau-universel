"""Conservation, sequential solvency and local atomicity for exact stocks."""

from dataclasses import FrozenInstanceError
from fractions import Fraction
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import unittest

from noyau.stocks import (
    ResourceKind, StockBin, Transfer, StockBook, StockPlan, StockChange,
    MAX_QUANTITY, MAX_TOTAL_QUANTITY, MAX_KINDS, MAX_BINS, MAX_TRANSFERS, MODEL,
)


WATER = ResourceKind("water-ml/v1", "mL")
OIL = ResourceKind("oil-ml/v1", "mL")


def book():
    return StockBook((WATER, OIL), (
        StockBin("a", WATER.id, 10, 10),
        StockBin("b", WATER.id, 0, 5),
        StockBin("c", WATER.id, 0, 10),
        StockBin("oil", OIL.id, 3, 10),
    ))


class StockTests(unittest.TestCase):
    def test_handwritten_conformance_vectors(self):
        data = json.loads((Path(__file__).parent / "fixtures/c05a-vectors.json").read_text())
        self.assertEqual(data["profile"], MODEL)
        for case in data["cases"]:
            initial = StockBook(tuple(ResourceKind(*values) for values in data["kinds"]),
                                tuple(StockBin(*values) for values in case["bins"]))
            transfers = tuple(Transfer(*values) for values in case["transfers"])
            plan = initial.prepare_transfers(transfers)
            expected = case["expected"]
            with self.subTest(case=case["name"]):
                self.assertEqual((plan.accepted, plan.reason, plan.failed_at),
                                 (expected["accepted"], expected["reason"], expected["failed_at"]))
                self.assertEqual(plan.transfers, transfers)
                self.assertEqual(plan.model, MODEL)
                self.assertEqual([change.after.id for change in plan.changes], expected["changed"])
                actual = initial.commit(plan) if plan.accepted else initial
                self.assertEqual({identity: value.quantity for identity, value in actual.bins.items()},
                                 expected["quantities"])
                self.assertEqual([actual.total(kind) for kind in actual.kinds],
                                 [initial.total(kind) for kind in initial.kinds])
                if not plan.accepted:
                    self.assertIsNone(plan.result)
                elif not plan.changes:
                    self.assertIs(actual, initial)

    def test_transfer_prepares_without_changing_source_and_preserves_metadata(self):
        initial = book()
        plan = initial.prepare_transfer("a", "b", 4)
        self.assertIs(plan.source, initial)
        self.assertEqual(initial.bin("a").quantity, 10)
        self.assertEqual(initial.bin("b").quantity, 0)
        result = initial.commit(plan)
        self.assertEqual((result.bin("a").quantity, result.bin("b").quantity), (6, 4))
        self.assertEqual((result.bin("a").resource, result.bin("a").capacity), (WATER.id, 10))
        self.assertEqual((result.bin("b").resource, result.bin("b").capacity), (WATER.id, 5))
        self.assertIs(result.kind(WATER.id), WATER)
        self.assertTrue(all(type(change) is StockChange for change in plan.changes))

    def test_receive_then_forward_and_inverse_order_have_different_outcomes(self):
        initial = book()
        ordered = initial.prepare_transfers((Transfer("a", "b", 5), Transfer("b", "c", 5)))
        reversed_plan = initial.prepare_transfers((Transfer("b", "c", 5), Transfer("a", "b", 5)))
        self.assertTrue(ordered.accepted)
        self.assertEqual(ordered.result.bin("c").quantity, 5)
        self.assertIs(ordered.result.bin("b"), initial.bin("b"))
        self.assertEqual(tuple(change.after.id for change in ordered.changes), ("a", "c"))
        self.assertEqual((reversed_plan.reason, reversed_plan.failed_at), ("insufficient_stock", 0))
        self.assertIsNone(reversed_plan.result)

    def test_final_balanced_cycle_does_not_allow_borrowing_at_its_start(self):
        initial = StockBook((WATER,), (StockBin("a", WATER.id, 0, 1), StockBin("b", WATER.id, 1, 1)))
        refused = initial.prepare_transfers((Transfer("a", "b", 1), Transfer("b", "a", 1)))
        accepted = initial.prepare_transfers((Transfer("b", "a", 1), Transfer("a", "b", 1)))
        self.assertEqual((refused.reason, refused.failed_at), ("insufficient_stock", 0))
        self.assertIsNone(refused.result)
        self.assertTrue(accepted.accepted)
        self.assertIs(initial.commit(accepted), initial)
        self.assertEqual(len(accepted.transfers), 2)

    def test_late_insufficient_stock_refuses_every_transfer_and_retains_request_provenance(self):
        initial = book()
        requests = (Transfer("a", "c", 8), Transfer("a", "b", 3), Transfer("c", "a", 1))
        plan = initial.prepare_transfers(requests)
        self.assertEqual((plan.reason, plan.failed_at), ("insufficient_stock", 1))
        self.assertIsNone(plan.result)
        self.assertEqual(plan.changes, ())
        self.assertEqual(plan.transfers, requests)
        self.assertEqual((initial.bin("a").quantity, initial.bin("c").quantity), (10, 0))

    def test_late_capacity_refusal_does_not_publish_earlier_debit(self):
        initial = book()
        plan = initial.prepare_transfers((Transfer("a", "b", 4), Transfer("a", "b", 2)))
        self.assertEqual((plan.reason, plan.failed_at), ("capacity_exceeded", 1))
        self.assertIsNone(plan.result)
        self.assertEqual(plan.changes, ())
        self.assertEqual((initial.bin("a").quantity, initial.bin("b").quantity), (10, 0))

    def test_unknown_endpoints_are_explicit_refusals_even_late_in_batch(self):
        initial = book()
        for request, reason in ((Transfer("missing", "a", 1), "unknown_source"),
                                (Transfer("a", "missing", 1), "unknown_target"),
                                (Transfer("missing", "absent", 1), "unknown_source")):
            plan = initial.prepare_transfers((Transfer("a", "b", 1), request))
            self.assertEqual((plan.reason, plan.failed_at), (reason, 1))
            self.assertIsNone(plan.result)
            self.assertEqual(plan.changes, ())

    def test_kind_identity_is_required_even_with_equal_units(self):
        initial = book()
        self.assertEqual(initial.kind(WATER.id).unit, initial.kind(OIL.id).unit)
        plan = initial.prepare_transfer("a", "oil", 1)
        self.assertEqual(plan.reason, "resource_mismatch")
        self.assertIsNone(plan.result)
        self.assertEqual(initial.total(WATER.id), 10)
        self.assertEqual(initial.total(OIL.id), 3)

    def test_self_transfer_is_an_explicit_business_refusal(self):
        request = Transfer("a", "a", 1)
        plan = book().prepare_transfers((request,))
        self.assertEqual((plan.accepted, plan.reason, plan.failed_at), (False, "same_bin", 0))
        self.assertEqual(plan.changes, ())

    def test_zero_and_full_capacity_boundaries_do_not_create_or_lose_units(self):
        initial = StockBook((WATER,), (StockBin("a", WATER.id, 5, 5),
                                      StockBin("b", WATER.id, 0, 5),
                                      StockBin("closed", WATER.id, 0, 0)))
        refused = initial.prepare_transfer("a", "closed", 1)
        self.assertEqual(refused.reason, "capacity_exceeded")
        filled = initial.commit(initial.prepare_transfer("a", "b", 5))
        self.assertEqual((filled.bin("a").quantity, filled.bin("b").quantity), (0, 5))
        self.assertEqual(filled.total(WATER.id), 5)
        self.assertEqual(filled.prepare_transfer("a", "b", 1).reason, "insufficient_stock")

    def test_multiresource_batches_preserve_each_total_separately(self):
        initial = StockBook((WATER, OIL), (StockBin("w1", WATER.id, 9, 20),
                                         StockBin("w2", WATER.id, 1, 20),
                                         StockBin("o1", OIL.id, 7, 20),
                                         StockBin("o2", OIL.id, 2, 20)))
        plan = initial.prepare_transfers((Transfer("w1", "w2", 4), Transfer("o1", "o2", 3)))
        result = initial.commit(plan)
        self.assertEqual((result.total(WATER.id), result.total(OIL.id)), (10, 9))
        self.assertEqual((result.bin("w1").quantity, result.bin("w2").quantity,
                          result.bin("o1").quantity, result.bin("o2").quantity), (5, 5, 4, 5))
        self.assertIs(result._totals, initial._totals)

    def test_batches_match_independent_prefix_incidence_oracle(self):
        # Derive every prefix directly from the initial vector and the signed
        # incidence columns of all requests in that prefix. No pending-stock
        # overlay or production transition function is reused by this oracle.
        rng = random.Random(50501)
        accepted_count = refused_count = 0
        for case in range(100):
            count = rng.randrange(2, 7)
            capacities = [rng.randrange(4, 21) for _ in range(count)]
            quantities = [rng.randrange(capacity + 1) for capacity in capacities]
            requests = []
            for _ in range(rng.randrange(1, 9)):
                source, target = rng.sample(range(count), 2)
                requests.append((source, target, rng.randrange(1, 7)))
            expected_failure = None
            expected = list(quantities)
            for end in range(1, len(requests) + 1):
                prefix = requests[:end]
                expected = [quantities[i] + sum(amount * ((target == i) - (source == i))
                                                for source, target, amount in prefix)
                            for i in range(count)]
                source, target, _ = requests[end - 1]
                if expected[source] < 0:
                    expected_failure = ("insufficient_stock", end - 1)
                    break
                if expected[target] > capacities[target]:
                    expected_failure = ("capacity_exceeded", end - 1)
                    break
            initial = StockBook((WATER,), tuple(StockBin(str(i), WATER.id, quantity, capacity)
                                                for i, (quantity, capacity)
                                                in enumerate(zip(quantities, capacities))))
            plan = initial.prepare_transfers(tuple(Transfer(str(s), str(t), q) for s, t, q in requests))
            with self.subTest(case=case):
                self.assertEqual([initial.bin(str(i)).quantity for i in range(count)], quantities)
                if expected_failure is not None:
                    refused_count += 1
                    self.assertFalse(plan.accepted)
                    self.assertEqual((plan.reason, plan.failed_at), expected_failure)
                    self.assertIsNone(plan.result)
                else:
                    accepted_count += 1
                    self.assertTrue(plan.accepted)
                    self.assertEqual([plan.result.bin(str(i)).quantity for i in range(count)], expected)
                    self.assertEqual(plan.result.total(WATER.id), sum(quantities))
        self.assertGreater(accepted_count, 0)
        self.assertGreater(refused_count, 0)

    def test_maximum_per_bin_transfer_is_exact_beyond_float_integer_range(self):
        initial = StockBook((WATER,), (StockBin("a", WATER.id, MAX_QUANTITY, MAX_QUANTITY),
                                      StockBin("b", WATER.id, 0, MAX_QUANTITY),
                                      StockBin("c", WATER.id, MAX_QUANTITY, MAX_QUANTITY)))
        result = initial.commit(initial.prepare_transfer("a", "b", MAX_QUANTITY))
        self.assertEqual(result.bin("a").quantity, 0)
        self.assertEqual(result.bin("b").quantity, MAX_QUANTITY)
        self.assertEqual(result.total(WATER.id), 2 * MAX_QUANTITY)
        self.assertGreater(result.total(WATER.id), MAX_QUANTITY)
        self.assertIs(type(result.total(WATER.id)), int)

    def test_maximum_derived_total_and_bin_count_are_accepted_exactly(self):
        values = tuple(StockBin(f"b{i:05}", WATER.id, MAX_QUANTITY, MAX_QUANTITY)
                       for i in range(MAX_BINS))
        initial = StockBook((WATER,), values)
        self.assertEqual(initial.total(WATER.id), MAX_TOTAL_QUANTITY)
        self.assertEqual(len(initial.bins), MAX_BINS)
        with self.assertRaisesRegex(ValueError, "limit"):
            StockBook((WATER,), values + (StockBin("extra", WATER.id, 0, 1),))

    def test_empty_books_known_zero_totals_and_unknowns_remain_distinct(self):
        self.assertEqual(dict(StockBook().bins), {})
        initial = StockBook((WATER,))
        self.assertEqual(initial.total(WATER.id), 0)
        with self.assertRaises(KeyError):
            initial.total("unknown")
        with self.assertRaises(KeyError):
            initial.kind("unknown")
        with self.assertRaises(KeyError):
            initial.bin("unknown")

    def test_noop_batches_preserve_snapshot_but_keep_their_complete_requests(self):
        initial = book()
        empty = initial.prepare_transfers(())
        cycle_requests = (Transfer("a", "b", 4), Transfer("b", "a", 4))
        cycle = initial.prepare_transfers(cycle_requests)
        for plan in (empty, cycle):
            self.assertTrue(plan.accepted)
            self.assertIs(initial.commit(plan), initial)
            self.assertEqual(plan.result.revision, 0)
            self.assertEqual(plan.changes, ())
        self.assertEqual(cycle.transfers, cycle_requests)

    def test_unchanged_bins_and_totals_are_reused_without_reconstructing_contents(self):
        values = tuple(StockBin(f"bin-{i:04}", WATER.id, 1, 10) for i in range(1000))
        initial = StockBook((WATER,), values)
        plan = initial.prepare_transfer("bin-0000", "bin-0001", 1)
        result = initial.commit(plan)
        self.assertEqual(len(plan.changes), 2)
        self.assertEqual(sum(result.bin(value.id) is value for value in values), 998)
        self.assertIs(result.kinds, initial.kinds)
        self.assertIs(result._totals, initial._totals)
        self.assertIsNot(result.bins, initial.bins)
        self.assertEqual(initial.bin("bin-0000").quantity, 1)

    def test_one_revision_per_net_batch_and_fresh_plan_on_each_snapshot(self):
        initial = book()
        first = initial.prepare_transfers((Transfer("a", "b", 2), Transfer("a", "c", 2)))
        current = initial.commit(first)
        self.assertEqual(current.revision, 1)
        second = current.prepare_transfer("b", "c", 1)
        after = current.commit(second)
        self.assertEqual(after.revision, 2)
        self.assertEqual(initial.revision, 0)
        self.assertEqual(current.bin("b").quantity, 2)

    def test_stale_plan_is_rejected_by_changed_or_equal_but_distinct_owner(self):
        initial = book()
        old = initial.prepare_transfer("a", "b", 1)
        current = initial.commit(initial.prepare_transfer("a", "c", 2))
        clone = StockBook(initial.kinds, initial.bins)
        for owner in (current, clone):
            with self.assertRaisesRegex(ValueError, "stale_plan"):
                owner.commit(old)
        self.assertIs(initial.commit(old), old.result)

    def test_refused_or_wrong_plan_cannot_be_committed(self):
        initial = book()
        refused = initial.prepare_transfer("b", "a", 1)
        with self.assertRaisesRegex(ValueError, "refused_plan"):
            initial.commit(refused)
        for value in (None, {}, Transfer("a", "b", 1)):
            with self.assertRaises(TypeError):
                initial.commit(value)
        with self.assertRaisesRegex(ValueError, "stale_plan"):
            initial.commit(object.__new__(StockPlan))

    def test_repeated_request_is_not_claimed_to_be_persistently_idempotent(self):
        initial = book()
        request = Transfer("a", "b", 2)
        first = initial.commit(initial.prepare_transfers((request,)))
        second = first.commit(first.prepare_transfers((request,)))
        self.assertEqual((first.bin("a").quantity, second.bin("a").quantity), (8, 6))
        self.assertEqual((first.bin("b").quantity, second.bin("b").quantity), (2, 4))
        self.assertEqual(second.total(WATER.id), initial.total(WATER.id))

    def test_quantities_and_capacities_require_strict_bounded_integers(self):
        for invalid in (True, False, 1.0, "1", Fraction(1), None, math.inf, math.nan):
            with self.assertRaises(TypeError):
                StockBin("a", WATER.id, invalid, MAX_QUANTITY)
            with self.assertRaises(TypeError):
                StockBin("a", WATER.id, 0, invalid)
            with self.assertRaises(TypeError):
                Transfer("a", "b", invalid)
        for invalid in (-1, MAX_QUANTITY + 1, 10 ** 400):
            with self.assertRaises(ValueError):
                StockBin("a", WATER.id, invalid, MAX_QUANTITY)
            with self.assertRaises(ValueError):
                StockBin("a", WATER.id, 0, invalid)
            with self.assertRaises(ValueError):
                Transfer("a", "b", invalid)
        with self.assertRaises(ValueError):
            Transfer("a", "b", 0)
        with self.assertRaises(ValueError):
            StockBin("a", WATER.id, 2, 1)
        with self.assertRaises(TypeError):
            StockBin("a", WATER.id, 0)

    def test_names_units_and_lookup_ids_are_bounded_opaque_strings(self):
        constructors = (lambda value: ResourceKind(value, "unit"),
                        lambda value: ResourceKind("kind", value),
                        lambda value: StockBin(value, WATER.id, 0, 1),
                        lambda value: StockBin("bin", value, 0, 1),
                        lambda value: Transfer(value, "target", 1),
                        lambda value: Transfer("source", value, 1))
        for constructor in constructors:
            for invalid in ("", " leading", "trailing ", "x\ny", "x" * 129):
                with self.assertRaises(ValueError):
                    constructor(invalid)
            for invalid in (None, True, 1):
                with self.assertRaises(TypeError):
                    constructor(invalid)
            constructor("x" * 128)
        for method in (book().kind, book().bin, book().total):
            with self.assertRaises(TypeError):
                method(True)
        self.assertEqual(ResourceKind("kind", "µL").unit, "µL")

    def test_book_rejects_undeclared_resources_duplicates_and_mismatched_map_keys(self):
        value = StockBin("a", WATER.id, 0, 10)
        with self.assertRaisesRegex(ValueError, "undeclared"):
            StockBook((), (value,))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            StockBook((WATER, WATER), ())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            StockBook((WATER,), (value, value))
        with self.assertRaisesRegex(ValueError, "mapping keys"):
            StockBook({"wrong": WATER}, ())
        with self.assertRaisesRegex(ValueError, "mapping keys"):
            StockBook((WATER,), {"wrong": value})
        with self.assertRaises(TypeError):
            StockBook((WATER,), (object(),))

    def test_kind_limit_and_container_types_are_explicit(self):
        kinds = tuple(ResourceKind(f"kind-{i}", "count") for i in range(MAX_KINDS + 1))
        self.assertEqual(len(StockBook(kinds[:-1]).kinds), MAX_KINDS)
        with self.assertRaisesRegex(ValueError, "limit"):
            StockBook(kinds)
        for values in (iter(()), None, {WATER}, "kinds"):
            with self.assertRaises(TypeError):
                StockBook(values)
        for values in (iter(()), None, set(), "bins"):
            with self.assertRaises(TypeError):
                StockBook((WATER,), values)

    def test_batch_limit_type_and_subclass_validation_precedes_evaluation(self):
        initial = StockBook((WATER,), (StockBin("a", WATER.id, 1, 1), StockBin("b", WATER.id, 0, 1)))
        requests = tuple(Transfer("a", "b", 1) if i % 2 == 0 else Transfer("b", "a", 1)
                         for i in range(MAX_TRANSFERS))
        self.assertTrue(initial.prepare_transfers(requests).accepted)
        with self.assertRaisesRegex(ValueError, "limit"):
            initial.prepare_transfers(requests + (Transfer("a", "b", 1),))
        for invalid in (iter(()), {}, None, set()):
            with self.assertRaises(TypeError):
                initial.prepare_transfers(invalid)
        with self.assertRaises(TypeError):
            initial.prepare_transfers((Transfer("a", "b", 1), object()))

        class DerivedTransfer(Transfer):
            pass

        class DerivedBin(StockBin):
            pass

        class DerivedKind(ResourceKind):
            pass

        with self.assertRaises(TypeError):
            initial.prepare_transfers((DerivedTransfer("a", "b", 1),))
        with self.assertRaises(TypeError):
            StockBook((WATER,), (DerivedBin("a", WATER.id, 0, 1),))
        with self.assertRaises(TypeError):
            StockBook((DerivedKind("kind", "count"),))
        self.assertEqual(initial.bin("a").quantity, 1)

    def test_input_collections_are_detached_and_requested_order_is_preserved(self):
        kinds = [WATER]
        bins = [StockBin("a", WATER.id, 10, 10), StockBin("b", WATER.id, 0, 10)]
        initial = StockBook(kinds, bins)
        requests = [Transfer("a", "b", 5), Transfer("b", "a", 2)]
        plan = initial.prepare_transfers(requests)
        kinds.clear()
        bins.clear()
        requests.reverse()
        self.assertEqual(tuple(value.quantity for value in plan.transfers), (5, 2))
        self.assertEqual(plan.result.bin("a").quantity, 7)
        self.assertEqual(initial.bin("a").quantity, 10)
        kind_mapping = {WATER.id: WATER}
        bin_mapping = {"a": StockBin("a", WATER.id, 1, 1)}
        second = StockBook(kind_mapping, bin_mapping)
        kind_mapping.clear()
        bin_mapping.clear()
        self.assertEqual(second.total(WATER.id), 1)

    def test_values_plans_and_published_mappings_are_immutable(self):
        initial = book()
        request = Transfer("a", "b", 1)
        plan = initial.prepare_transfers((request,))
        for value, name in ((WATER, "unit"), (initial.bin("a"), "quantity"),
                            (request, "quantity"), (initial, "bins"), (plan, "result"),
                            (plan.changes[0], "after")):
            with self.assertRaises(FrozenInstanceError):
                setattr(value, name, None)
        for mapping in (initial.kinds, initial.bins, initial._totals,
                        plan.result.kinds, plan.result.bins):
            with self.assertRaises(TypeError):
                mapping["injected"] = None

    def test_noop_does_not_hide_unavailable_capacity_or_missing_source(self):
        initial = StockBook((WATER,), (StockBin("a", WATER.id, 1, 1), StockBin("b", WATER.id, 1, 1)))
        plan = initial.prepare_transfers((Transfer("a", "b", 1), Transfer("b", "a", 1)))
        self.assertEqual((plan.reason, plan.failed_at), ("capacity_exceeded", 0))
        self.assertIsNone(plan.result)
        missing = initial.prepare_transfers((Transfer("missing", "a", 1), Transfer("a", "missing", 1)))
        self.assertEqual(missing.reason, "unknown_source")

    def test_stocks_imports_no_other_noyau_modules_or_gui(self):
        code = (
            "import sys; import noyau.stocks; "
            "assert {n for n in sys.modules if n.startswith('noyau.')} == {'noyau.stocks'}; "
            "assert 'tkinter' not in sys.modules; "
            "assert 'sqlite3' not in sys.modules; "
            "assert 'numpy' not in sys.modules"
        )
        result = subprocess.run([sys.executable, "-S", "-c", code],
                                cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
