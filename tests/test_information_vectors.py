"""Portable C03b cases checked against handwritten results and a small oracle.

The oracle uses only raw fixture records, integer ordering and Fraction sums.
It does not call the queue, inbox, relation values or serialization machinery.
The fixture intentionally covers only the declared notice profile, not a
general communications simulator or a prediction of future capabilities.
"""

from fractions import Fraction
import json
from pathlib import Path
import unittest

from noyau import codec
from noyau.commands import CommandOwner
from noyau.contracts import ContractError, Origin, StableId
from noyau.information import Assertion, Notice, inbox_state, make_inbox_model
from noyau.information_delivery import NoticeDelivery
from noyau.information_relations import relation_delta_rule
from noyau.relations import RelationIndex, RelationLink, RelationValue, ScalarScale
from noyau.temporal import Clock, EventQueue


def ident(value):
    return StableId("vector", value)


def ratio(value):
    """The fixture's rational notation, independent of the product wire codec."""
    if value is None:
        return None
    result = Fraction(value)
    if value != f"{result.numerator}/{result.denominator}":
        raise ValueError("Fixture ratios must be reduced p/q strings")
    return result


def ratio_text(value):
    return None if value is None else f"{value.numerator}/{value.denominator}"


def oracle(case):
    """Expected observations for the fixture's small, fully specified domain."""
    if any(not int(row["fact"]) <= int(row["emission"]) <= int(row["reception"])
           for row in case["notices"]):
        return {"construction_error": "invalid_chronology"}
    notices = {row["id"]: row for row in case["notices"]}
    rank = {row["id"]: index for index, row in enumerate(case["notices"])}
    pending = set(notices)
    cancelled = set()
    received = []
    now = 0
    relation = case["relation"]
    reading = None if relation is None else relation["state"]
    value = None if relation is None else ratio(relation["value"])
    delta = None if relation is None else ratio(relation["delta"])
    observations = []
    for step in case["steps"]:
        observation = {}
        operation = step["op"]
        if operation in {"deliver", "advance"}:
            target = int(step["target"])
            due = sorted((name for name in pending if int(notices[name]["reception"]) <= target),
                         key=lambda name: (int(notices[name]["reception"]),
                                           int(notices[name]["phase"]), rank[name]))
            if operation == "advance":
                if due:
                    observation["error"] = "pending_delivery"
                else:
                    now = target
            elif not due:
                observation["result"] = None
            else:
                name = due[0]
                pending.remove(name)
                received.append(name)
                now = int(notices[name]["reception"])
                observation.update(result=name, at=str(now))
                if relation is None:
                    observation["effect"] = "none"
                elif reading != "known":
                    observation.update(effect="refused", refusal={
                        "missing_link": "missing_link", "undeclared": "undeclared_dimension",
                        "unknown": "unknown_dimension",
                    }[reading])
                elif not -2 <= value + delta <= 2:
                    observation.update(effect="refused", refusal="value_out_of_range")
                else:
                    value += delta
                    observation["effect"] = "accepted"
        elif operation == "reschedule":
            # The exact same retained identity does not reopen a delivery.
            observation["rank"] = str(rank[step["id"]])
        elif operation == "cancel":
            name = step["id"]
            if name in pending:
                pending.remove(name)
                cancelled.add(name)
            observation["status"] = ("delivered" if name in received else
                                     "cancelled" if name in cancelled else "unknown")
        elif operation != "restore":
            raise ValueError(f"Unknown fixture operation: {operation}")
        observation["expected"] = [list(received), str(now), str(len(received)),
                                   reading, ratio_text(value)]
        observations.append(observation)
    return {"steps": observations}


class InformationVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).parent / "fixtures" / "c03b-vectors.json"
        cls.vectors = json.loads(path.read_text(encoding="utf-8"))

    def test_handwritten_expectations_match_independent_oracle(self):
        self.assertEqual(self.vectors["schema"], "noyau.c03b_vectors")
        self.assertEqual(self.vectors["version"], 1)
        self.assertEqual(len(self.vectors["cases"]), 12)
        for case in self.vectors["cases"]:
            with self.subTest(case=case["name"]):
                expected = oracle(case)
                if "construction_error" in case:
                    self.assertEqual(expected, {"construction_error": case["construction_error"]})
                    continue
                for step, observed in zip(case["steps"], expected["steps"]):
                    requested = {key: value for key, value in step.items()
                                 if key not in {"op", "id", "target"}}
                    self.assertEqual(observed, requested)

    def notice(self, clock, row):
        assertion = Assertion(
            ident(row["assertion"]), ident("subject"), ident("report"), ident("work"),
            row["content"], clock.instant(int(row["fact"])),
            Origin("event", ident("source"), ident(row["assertion"])),
        )
        return Notice(
            ident(row["id"]), assertion, ident("a"), ident("b"),
            clock.instant(int(row["emission"])), clock.instant(int(row["reception"])),
            Origin("input", ident("a"), ident(row["id"])),
        )

    def flow(self, case, clock):
        relation = case["relation"]
        rule = data = None
        if relation is not None:
            scale = ScalarScale(ident("dimension"), 1, -2, 2)
            if relation["state"] == "missing_link":
                links = ()
            else:
                dimensions = () if relation["state"] == "undeclared" else (
                    RelationValue(scale, ratio(relation["value"])),
                )
                links = (RelationLink(ident("ab"), ident("a"), ident("b"),
                                      ident("association"), ident("work"), dimensions),)
            data = RelationIndex(ident("relations"), links).to_wire()
            rule = relation_delta_rule(
                ident("delta-rule"), 1, assertion_kind=ident("report"),
                context=ident("work"), link_id=ident("ab"), scale=scale,
                delta=ratio(relation["delta"]),
            )
        model = make_inbox_model(rule)
        owner = CommandOwner(
            ident("owner"), model,
            inbox_state(ident("b"), clock.id, data=data, max_notices=16, rule=rule),
            Origin("initial", ident("host"), ident("setup")), max_receipts=16,
        )
        return NoticeDelivery(ident("delivery"), EventQueue(ident("queue"), clock), owner), model

    def summary(self, flow, case):
        view = flow.query_state()
        status = value = None
        if case["relation"] is not None:
            reading = RelationIndex.from_wire(view["data"]).read_dimension(ident("ab"), ident("dimension"))
            status, value = reading.status, ratio_text(reading.value)
        return [[notice.id.value for notice in view["received"]],
                str(view["acknowledged_until"].ticks), str(view["owner_revision"]), status, value]

    def replay(self, case, *, restore):
        clock = Clock(ident("clock"), ident("epoch"))
        if "construction_error" in case:
            self.assertEqual(len(case["notices"]), 1)
            with self.assertRaises(ContractError) as error:
                self.notice(clock, case["notices"][0])
            self.assertEqual(error.exception.code, case["construction_error"])
            return None
        flow, model = self.flow(case, clock)
        by_id = {}
        for row in case["notices"]:
            notice = self.notice(clock, row)
            by_id[row["id"]] = (notice, int(row["phase"]))
            flow.schedule(notice, int(row["phase"]))
        self.assertEqual(flow.received(), ())
        for position, step in enumerate(case["steps"]):
            with self.subTest(case=case["name"], position=position, restore=restore):
                before = codec.dumps(flow.export_state())
                result = None
                operation = step["op"]
                if operation == "restore":
                    if restore:
                        flow = NoticeDelivery.from_state(codec.loads(before), model)
                    self.assertEqual(codec.dumps(flow.export_state()), before)
                else:
                    if operation == "deliver":
                        action = lambda: flow.deliver_next(clock.instant(int(step["target"])))
                    elif operation == "advance":
                        action = lambda: flow.advance_to(clock.instant(int(step["target"])))
                    elif operation == "reschedule":
                        action = lambda: flow.schedule(*by_id[step["id"]])
                    elif operation == "cancel":
                        action = lambda: flow.cancel(ident(step["id"]))
                    else:
                        self.fail(f"Unknown fixture operation: {operation}")
                    if "error" in step:
                        with self.assertRaises(ContractError) as error:
                            action()
                        self.assertEqual(error.exception.code, step["error"])
                        self.assertEqual(codec.dumps(flow.export_state()), before)
                    else:
                        result = action()
                if "result" in step:
                    if step["result"] is None:
                        self.assertIsNone(result)
                    else:
                        self.assertEqual(result.command.id, ident(step["result"]))
                        self.assertEqual(result.result["received_at"], clock.instant(int(step["at"])).to_wire())
                        self.assertEqual(result.result["effect"]["status"], step["effect"])
                        if "refusal" in step:
                            self.assertEqual(result.result["effect"]["result"]["code"], step["refusal"])
                if "rank" in step:
                    self.assertEqual(str(result), step["rank"])
                    self.assertEqual(codec.dumps(flow.export_state()), before)
                if "status" in step:
                    self.assertEqual(result, step["status"])
                after = codec.dumps(flow.export_state())
                self.assertEqual(self.summary(flow, case), step["expected"])
                received_ids = set(step["expected"][0])
                for name, (notice, _) in by_id.items():
                    if name in received_ids:
                        self.assertEqual(flow.received_notice(notice.id), notice)
                        self.assertIsNotNone(flow.receipt(notice.id))
                    else:
                        self.assertIsNone(flow.received_notice(notice.id))
                        self.assertIsNone(flow.receipt(notice.id))
                # Reading an inbox and its retained receipts cannot reveal a
                # pending payload or move the acknowledged temporal boundary.
                self.assertEqual(codec.dumps(flow.export_state()), after)
        return codec.dumps(flow.export_state())

    def test_portable_scenarios_match_the_handwritten_results(self):
        for case in self.vectors["cases"]:
            with self.subTest(case=case["name"]):
                self.replay(case, restore=True)

    def test_intermediate_restoration_preserves_complete_final_checkpoints(self):
        for case in self.vectors["cases"]:
            with self.subTest(case=case["name"]):
                self.assertEqual(self.replay(case, restore=True), self.replay(case, restore=False))


if __name__ == "__main__":
    unittest.main()
