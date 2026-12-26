"""Language-neutral examples with independently stated expected results."""

from fractions import Fraction
from pathlib import Path
import unittest

from noyau import codec
from noyau.contracts import ContractError, Origin, StableId, parse_integer
from noyau.temporal import Clock, EventQueue, ScheduledItem
from noyau.values import Quantity, Unit


def ident(value):
    return StableId("vector", value)


def rational(pair):
    return Fraction(parse_integer(pair[0], "numerator"),
                    parse_integer(pair[1], "denominator", 1))


class ConformanceVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).parent / "fixtures" / "c01a-vectors.json"
        cls.vectors = codec.loads(path.read_text(encoding="utf-8"))

    def test_quantity_vectors(self):
        for case in self.vectors["quantities"]:
            with self.subTest(case=case["id"]):
                source = Unit(ident("source-unit"), ident("dimension"), rational(case["from_scale"]))
                target = Unit(ident("target-unit"), ident("dimension"), rational(case["to_scale"]))
                quantity = Quantity(rational(case["value"]), source)
                if "error" in case:
                    with self.assertRaises(ContractError) as error:
                        quantity.convert_to(target)
                    self.assertEqual(error.exception.code, case["error"])
                else:
                    result = quantity.convert_to(target)
                    self.assertEqual(result.value, rational(case["expected"]))
                    self.assertEqual(result, Quantity.from_wire(codec.loads(codec.dumps(result.to_wire()))))

    def test_duration_vectors(self):
        for case in self.vectors["durations"]:
            with self.subTest(case=case["id"]):
                clock = Clock(ident("clock"), ident("epoch"), rational(case["quantum"]))
                if "error" in case:
                    with self.assertRaises(ContractError) as error:
                        clock.duration_from_seconds(rational(case["seconds"]))
                    self.assertEqual(error.exception.code, case["error"])
                else:
                    result = clock.duration_from_seconds(rational(case["seconds"]))
                    self.assertEqual(result.ticks, parse_integer(case["expected_ticks"], "ticks", 0))

    def test_queue_vectors_with_resume_between_batches(self):
        case = self.vectors["queue"]
        clock = Clock(ident("clock"), ident("epoch"))
        queue = EventQueue(ident("queue"), clock)
        origin = Origin("initial", ident("source"), ident("definition"))
        for row in case["schedule"]:
            queue.schedule(ScheduledItem(
                ident(row["id"]), clock.instant(parse_integer(row["tick"], "tick", 0)),
                parse_integer(row["phase"], "phase", 0), ident("target"), ident("notification"),
                None, origin,
            ))
        for key in case["cancel"]:
            queue.cancel(ident(key))
        for expected in case["batches"]:
            before = queue.export_state()
            batch = queue.preview_until(clock.instant(parse_integer(case["target"], "target", 0)),
                                        parse_integer(expected["limit"], "limit", 1))
            self.assertEqual(before, queue.export_state())
            self.assertEqual([r.item.id.value for r in batch.records], expected["expected_ids"])
            self.assertEqual(str(batch.reached.ticks), expected["reached"])
            self.assertEqual(batch.reason, expected["reason"])
            queue.commit(batch)
            queue = EventQueue.from_state(codec.loads(codec.dumps(queue.export_state())))
        self.assertEqual(queue.query(ident("d")).status, "cancelled")


if __name__ == "__main__":
    unittest.main()
