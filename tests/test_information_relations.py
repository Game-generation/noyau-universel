"""Explicit, optional effects of notices on existing relation dimensions."""

from copy import deepcopy
from fractions import Fraction
import subprocess
import sys
import unittest

from noyau import codec
from noyau.commands import Accept, Command, CommandOwner, Reject
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.information import (
    Assertion, Notice, RECEIVE_NOTICE, inbox_state, make_inbox_model,
)
from noyau.information_relations import MODEL, relation_delta_rule
from noyau.relations import RelationIndex, RelationLink, RelationValue, ScalarScale
from noyau.temporal import Clock


def ident(value):
    return StableId("test", value)


class InformationRelationsTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock(ident("clock"), ident("epoch"))
        self.scale = ScalarScale(ident("dimension"), 2, -2, 2)
        self.other_scale = ScalarScale(ident("other-dimension"), 1, 0, 100)
        self.origin = Origin("event", ident("source"), ident("cause"))
        self.rule_id = ident("notice-influence")

    def rule(self, **overrides):
        arguments = {
            "assertion_kind": ident("report"), "context": ident("work"),
            "link_id": ident("link"), "scale": self.scale,
            "delta": Fraction(1, 3),
        }
        arguments.update(overrides)
        return relation_delta_rule(self.rule_id, 3, **arguments)

    def notice(self, name="notice", *, kind="report", context="work", content=None):
        assertion = Assertion(ident("assertion"), ident("subject"), ident(kind),
                              ident(context), content, self.clock.instant(2), self.origin)
        return Notice(ident(name), assertion, ident("sender"), ident("recipient"),
                      self.clock.instant(5), self.clock.instant(12), self.origin)

    def link(self, name="link", *, dimensions=None, source="first", target="second", context="personal"):
        if dimensions is None:
            dimensions = (RelationValue(self.scale, Fraction(1, 2)),
                          RelationValue(self.other_scale, 41))
        return RelationLink(ident(name), ident(source), ident(target), ident("association"),
                            ident(context), dimensions)

    def data(self, *, first=None):
        first = self.link() if first is None else first
        reverse = self.link("reverse", source="second", target="first")
        parallel = self.link("parallel")
        return RelationIndex(ident("relations"), (first, reverse, parallel), max_links=9).to_wire()

    def owner(self, rule, data=None):
        state = inbox_state(ident("recipient"), self.clock.id,
                            data=self.data() if data is None else data,
                            max_notices=8, rule=rule)
        return CommandOwner(ident("owner"), make_inbox_model(rule), state,
                            Origin("initial", ident("host"), ident("configuration")),
                            max_receipts=8)

    def command(self, notice, revision=0):
        return Command(notice.id, ident("owner"), RECEIVE_NOTICE, 1, revision,
                       notice.to_wire(), notice.origin)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_exact_change_is_explicit_and_traced(self):
        notice = self.notice()
        original = self.data()
        snapshot = deepcopy(original)
        result = self.rule().receive(original, notice)
        self.assertIs(type(result), Accept)
        updated = RelationIndex.from_wire(result.state)
        self.assertEqual(updated.read_dimension(ident("link"), self.scale.id).value, Fraction(5, 6))
        self.assertEqual(result.result["before"], {"numerator": "1", "denominator": "2"})
        self.assertEqual(result.result["after"], {"numerator": "5", "denominator": "6"})
        self.assertEqual(result.result["notice_id"], notice.id.to_wire())
        self.assertEqual(result.result["assertion_id"], notice.assertion.id.to_wire())
        self.assertEqual(result.result["received_at"], self.clock.instant(12).to_wire())
        self.assertEqual(result.result["link_id"], ident("link").to_wire())
        self.assertEqual(result.result["dimension_id"], self.scale.id.to_wire())
        self.assertEqual(result.result["rule_version"], "3")
        self.assertEqual(result.result["scale_version"], "2")
        self.assertTrue(result.result["changed"])
        self.assertEqual(original, snapshot)

    def test_unrelated_dimensions_links_direction_and_context_are_preserved(self):
        original = RelationIndex.from_wire(self.data())
        result = self.rule().receive(original.to_wire(), self.notice())
        updated = RelationIndex.from_wire(result.state)
        self.assertEqual(updated.id, original.id)
        self.assertEqual(updated.max_links, original.max_links)
        self.assertEqual(len(updated.links), len(original.links))
        for name in ("reverse", "parallel"):
            self.assertEqual(updated.get(ident(name)), original.get(ident(name)))
        before, after = original.get(ident("link")), updated.get(ident("link"))
        for field in ("id", "source", "target", "kind", "context"):
            self.assertEqual(getattr(before, field), getattr(after, field))
        self.assertEqual(after.dimension(self.other_scale.id), before.dimension(self.other_scale.id))
        # The link is explicitly selected, not inferred from sender/recipient.
        self.assertNotEqual(after.source, self.notice().recipient)
        self.assertNotEqual(after.context, self.notice().assertion.context)

    def test_content_cannot_choose_link_or_increment(self):
        rule = self.rule()
        plain = rule.receive(self.data(), self.notice())
        forged = rule.receive(self.data(), self.notice(content={
            "link_id": ident("reverse").to_wire(), "delta": "100000",
            "trust": True, "create": True,
        }))
        self.assertEqual(forged.state, plain.state)
        self.assertEqual(forged.result, plain.result)

    def test_kind_and_assertion_context_must_match(self):
        rule = self.rule()
        for notice in (self.notice(kind="other"), self.notice(context="other")):
            with self.subTest(notice=notice.id):
                result = rule.receive(self.data(), notice)
                self.assertIs(type(result), Reject)
                self.assertEqual(result.code, "unmatched_notice")

    def test_absence_unknown_and_known_zero_keep_distinct_meanings(self):
        rule = self.rule()
        states = (
            (RelationIndex(ident("relations"), ()).to_wire(), "missing_link"),
            (self.data(first=self.link(dimensions=())), "undeclared_dimension"),
            (self.data(first=self.link(dimensions=(RelationValue(self.scale),))), "unknown_dimension"),
        )
        for data, code in states:
            with self.subTest(code=code):
                old = deepcopy(data)
                result = rule.receive(data, self.notice())
                self.assertIs(type(result), Reject)
                self.assertEqual(result.code, code)
                self.assertEqual(data, old)
        zero = self.data(first=self.link(dimensions=(RelationValue(self.scale, 0),)))
        changed = RelationIndex.from_wire(rule.receive(zero, self.notice()).state)
        self.assertEqual(changed.read_dimension(ident("link"), self.scale.id).value, Fraction(1, 3))

    def test_scale_definition_and_version_must_match_completely(self):
        for expected in (
            ScalarScale(self.scale.id, 3, -2, 2),
            ScalarScale(self.scale.id, 2, -3, 3),
        ):
            with self.subTest(expected=expected):
                decision = self.rule(scale=expected).receive(self.data(), self.notice())
                self.assertIs(type(decision), Reject)
                self.assertEqual(decision.code, "scale_mismatch")
                self.assertEqual(decision.details["expected_scale"], expected.to_wire())
                self.assertEqual(decision.details["actual_scale"], self.scale.to_wire())

    def test_bounds_are_inclusive_without_saturation(self):
        for delta, after in ((Fraction(3, 2), 2), (Fraction(-5, 2), -2)):
            with self.subTest(delta=delta):
                result = self.rule(delta=delta).receive(self.data(), self.notice())
                self.assertIs(type(result), Accept)
                self.assertEqual(RelationIndex.from_wire(result.state).read_dimension(
                    ident("link"), self.scale.id).value, after)
        for delta in (Fraction(3, 2) + Fraction(1, 100), Fraction(-5, 2) - Fraction(1, 100)):
            decision = self.rule(delta=delta).receive(self.data(), self.notice())
            self.assertIs(type(decision), Reject)
            self.assertEqual(decision.code, "value_out_of_range")

    def test_portable_rational_limit_is_distinct_from_scalar_bounds(self):
        scale = ScalarScale(self.scale.id, 2, 0, 1)
        link = self.link(dimensions=(RelationValue(scale, Fraction(1, INT64_MAX)),))
        data = RelationIndex(ident("relations"), (link,)).to_wire()
        result = self.rule(scale=scale, delta=Fraction(1, INT64_MAX - 1)).receive(data, self.notice())
        self.assertIs(type(result), Reject)
        self.assertEqual(result.code, "unrepresentable_value")
        exact = self.rule(scale=scale, delta=Fraction(-1, INT64_MAX)).receive(data, self.notice())
        self.assertIs(type(exact), Accept)
        self.assertEqual(RelationIndex.from_wire(exact.state).read_dimension(
            ident("link"), scale.id).value, 0)

    def test_zero_delta_is_an_accepted_unchanged_effect(self):
        data = self.data()
        result = self.rule(delta=0).receive(data, self.notice())
        self.assertIs(type(result), Accept)
        self.assertEqual(result.state, data)
        self.assertFalse(result.result["changed"])
        self.assertEqual(result.result["before"], result.result["after"])
        result.state["links"].clear()
        self.assertEqual(len(data["links"]), 3)

    def test_parameters_are_complete_exact_and_defensively_read(self):
        rule = self.rule(delta=Fraction(1, 7))
        expected = {
            "operation": MODEL, "assertion_kind": ident("report").to_wire(),
            "context": ident("work").to_wire(), "link_id": ident("link").to_wire(),
            "scale": self.scale.to_wire(), "delta": {"numerator": "1", "denominator": "7"},
        }
        manifest = rule.manifest()
        self.assertEqual(manifest, {"id": self.rule_id.to_wire(), "version": "3", "parameters": expected})
        manifest["parameters"]["delta"]["numerator"] = "999"
        self.assertEqual(rule.manifest()["parameters"], expected)
        result = rule.receive(self.data(), self.notice())
        self.assertEqual(RelationIndex.from_wire(result.state).read_dimension(
            ident("link"), self.scale.id).value, Fraction(9, 14))

    def test_configuration_rejects_noncanonical_values(self):
        class IntSubclass(int):
            pass
        class IdSubclass(StableId):
            pass
        class FractionSubclass(Fraction):
            pass
        for value in (True, 1.0, "1", IntSubclass(1), FractionSubclass(1)):
            self.assert_code("invalid_rational", self.rule, delta=value)
        for value in (INT64_MAX + 1, Fraction(1, INT64_MAX + 1)):
            self.assert_code("integer_range", self.rule, delta=value)
        for name in ("assertion_kind", "context", "link_id"):
            self.assert_code("invalid_id", self.rule, **{name: IdSubclass("test", "x")})
        self.assert_code("invalid_scale", self.rule, scale=self.scale.to_wire())
        self.assert_code("invalid_notice", self.rule().receive, self.data(), object())

    def test_invalid_relation_data_is_a_contract_error_not_an_effect_refusal(self):
        data = self.data()
        data["links"][0]["dimensions"][0]["value"] = {"numerator": "1", "denominator": "0"}
        with self.assertRaises(ContractError):
            self.rule().validate_data(data)
        with self.assertRaises(ContractError):
            self.rule().receive(data, self.notice(kind="other"))

    def test_small_exact_cases_match_an_independent_fraction_oracle(self):
        notice = self.notice()
        for before in (Fraction(-2), Fraction(-3, 2), Fraction(0), Fraction(1, 2), Fraction(2)):
            for delta in (Fraction(-2), Fraction(-1, 3), Fraction(0), Fraction(1, 3), Fraction(2)):
                with self.subTest(before=before, delta=delta):
                    data = self.data(first=self.link(dimensions=(RelationValue(self.scale, before),)))
                    result = self.rule(delta=delta).receive(data, notice)
                    expected = before + delta
                    if -2 <= expected <= 2:
                        self.assertIs(type(result), Accept)
                        actual = RelationIndex.from_wire(result.state).read_dimension(ident("link"), self.scale.id)
                        self.assertEqual(actual.value, expected)
                    else:
                        self.assertIs(type(result), Reject)
                        self.assertEqual(result.code, "value_out_of_range")

    def test_inbox_publishes_received_notice_and_relation_effect_together(self):
        rule, notice = self.rule(), self.notice()
        owner = self.owner(rule)
        before = owner.query()
        self.assertEqual(before["received"], [])
        receipt = owner.apply(self.command(notice))
        after = owner.query()
        self.assertEqual(after["received"], [notice.to_wire()])
        self.assertEqual(after["data"], rule.receive(before["data"], notice).state)
        self.assertEqual(receipt.result["effect"]["status"], "accepted")
        self.assertEqual(receipt.result["effect"]["rule"], rule.manifest())
        self.assertEqual(owner.revision, 1)

    def test_impossible_effect_still_records_reception_without_changing_relations(self):
        rule, notice = self.rule(), self.notice()
        data = self.data(first=self.link(dimensions=(RelationValue(self.scale),)))
        owner = self.owner(rule, data)
        receipt = owner.apply(self.command(notice))
        state = owner.query()
        self.assertEqual(state["received"], [notice.to_wire()])
        self.assertEqual(state["data"], data)
        self.assertEqual(receipt.result["effect"]["status"], "refused")
        self.assertEqual(receipt.result["effect"]["result"]["code"], "unknown_dimension")
        self.assertEqual(owner.revision, 1)

    def test_owner_replay_and_restoration_do_not_apply_delta_twice(self):
        rule, notice = self.rule(), self.notice()
        owner = self.owner(rule)
        command = self.command(notice)
        first = owner.apply(command)
        expected = owner.export_state()
        self.assertEqual(owner.apply(command), first)
        self.assertEqual(owner.export_state(), expected)
        restored = CommandOwner.from_state(codec.loads(codec.dumps(expected)), make_inbox_model(rule))
        self.assertEqual(restored.apply(command), first)
        self.assertEqual(restored.export_state(), expected)
        self.assertEqual(RelationIndex.from_wire(restored.query()["data"]).read_dimension(
            ident("link"), self.scale.id).value, Fraction(5, 6))

    def test_distinct_notice_ids_with_same_assertion_are_distinct_effects(self):
        rule, notice = self.rule(), self.notice()
        owner = self.owner(rule)
        owner.apply(self.command(notice))
        second = self.notice("second-notice")
        self.assertEqual(second.assertion.id, notice.assertion.id)
        owner.apply(self.command(second, revision=1))
        self.assertEqual(len(owner.query()["received"]), 2)
        self.assertEqual(RelationIndex.from_wire(owner.query()["data"]).read_dimension(
            ident("link"), self.scale.id).value, Fraction(7, 6))

    def test_restoration_refuses_changed_rule_parameters(self):
        rule = self.rule()
        owner = self.owner(rule)
        owner.apply(self.command(self.notice()))
        saved = owner.export_state()
        for changed in (self.rule(delta=1), self.rule(link_id=ident("reverse")),
                        self.rule(context=ident("other"))):
            with self.subTest(parameters=changed.manifest()["parameters"]):
                with self.assertRaises(ContractError):
                    CommandOwner.from_state(saved, make_inbox_model(changed))
        self.assertEqual(owner.export_state(), saved)

    def test_adapter_loads_without_space_mechanics_or_ui(self):
        source = """
import sys
import noyau.information_relations
for name in ('noyau.spatial', 'noyau.occupancy', 'noyau.mechanics',
             'noyau.graphics', 'noyau.graphics_tk', 'tkinter'):
    assert name not in sys.modules, name
"""
        result = subprocess.run([sys.executable, "-B", "-c", source], text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
