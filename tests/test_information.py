"""The C03b values and inbox model, independently of any delivery queue."""

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
import subprocess
import sys
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.commands import Accept, AcceptedReceipt, Command, CommandOwner, Reject, TransitionError
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId
from noyau.information import (
    MAX_NOTICES, RECEIVE_NOTICE, Assertion, Notice, ReceptionRule,
    inbox_state, make_inbox_model,
)
from noyau.temporal import Instant


def ident(value):
    return StableId("test", value)


class InformationTests(unittest.TestCase):
    def setUp(self):
        self.clock = ident("clock")
        self.recipient = ident("receiver")
        self.origin = Origin("input", ident("source"), ident("cause"))

    def assertion(self, name="fact", *, content=None, at=2, clock=None):
        return Assertion(ident(name), ident("subject"), ident("report"), ident("context"),
                         {"value": 3} if content is None else content,
                         Instant(clock or self.clock, at), self.origin)

    def notice(self, name="delivery", *, assertion=None, recipient=None, clock=None, emitted=5, received=12):
        clock = clock or self.clock
        return Notice(ident(name), assertion or self.assertion(clock=clock), ident("relay"),
                      recipient or self.recipient, Instant(clock, emitted), Instant(clock, received), self.origin)

    def owner(self, *, rule=None, data=None, max_notices=128):
        model = make_inbox_model(rule)
        state = inbox_state(self.recipient, self.clock, data=data, max_notices=max_notices, rule=rule)
        return CommandOwner(ident("owner"), model, state, self.origin)

    def command(self, owner, notice, *, revision=None, command_id=None):
        return Command(command_id or notice.id, owner.id, RECEIVE_NOTICE, 1,
                       owner.revision if revision is None else revision, notice.to_wire(), self.origin)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    @staticmethod
    def validate_score(data):
        if (type(data) is not dict or set(data) != {"score"}
                or type(data["score"]) is not int or data["score"] < 0):
            raise ContractError("invalid_score", "A nonnegative integer score is required")

    def score_rule(self, receive=None, *, version=1, parameters=None):
        if receive is None:
            def receive(data, notice):
                data["score"] += notice.assertion.content["value"]
                return Accept(data, {"increment": notice.assertion.content["value"]})
        return ReceptionRule(ident("score-rule"), version, receive, self.validate_score, parameters)

    def test_assertion_copies_nested_content_and_wire_views(self):
        content = {"values": [False, None, {"text": "observation"}]}
        assertion = self.assertion(content=content)
        content["values"][2]["text"] = "changed caller"
        view = assertion.content
        view["values"].append("changed reader")
        wire = assertion.to_wire()
        wire["content"]["values"][2]["text"] = "changed export"
        self.assertEqual(assertion.content, {"values": [False, None, {"text": "observation"}]})
        with self.assertRaises(FrozenInstanceError):
            assertion.at = Instant(self.clock, 4)

    def test_wire_shape_has_distinct_assertion_and_delivery_identity(self):
        notice = self.notice()
        wire = notice.to_wire()
        self.assertEqual(wire["schema"], "noyau.notice")
        self.assertEqual(wire["version"], 1)
        self.assertEqual(wire["id"], {"namespace": "test", "value": "delivery"})
        self.assertEqual(wire["assertion"]["id"], {"namespace": "test", "value": "fact"})
        self.assertEqual(wire["assertion"]["at"]["ticks"], "2")
        self.assertEqual(wire["emitted_at"]["ticks"], "5")
        self.assertEqual(wire["receive_at"]["ticks"], "12")
        self.assertEqual(wire["sender"], {"namespace": "test", "value": "relay"})
        self.assertEqual(wire["assertion"]["origin"]["source"], {"namespace": "test", "value": "source"})
        self.assertEqual(Notice.from_wire(codec.loads(codec.dumps(wire))), notice)
        self.assertEqual(Assertion.from_wire(notice.assertion.to_wire()), notice.assertion)

    def test_equal_times_and_full_int64_ticks_are_exact(self):
        for at in (0, 2**53 + 1, INT64_MAX):
            notice = self.notice(assertion=self.assertion(at=at), emitted=at, received=at)
            restored = Notice.from_wire(codec.loads(codec.dumps(notice.to_wire())))
            self.assertEqual(restored.assertion.at.ticks, at)
            self.assertEqual(restored.receive_at.ticks, at)

    def test_notice_rejects_mixed_clocks_and_reversed_chronology(self):
        other = ident("other-clock")
        self.assert_code("clock_mismatch", self.notice, assertion=self.assertion(clock=other))
        self.assert_code("clock_mismatch", replace, self.notice(), receive_at=Instant(other, 12))
        self.assert_code("invalid_chronology", self.notice, assertion=self.assertion(at=6))
        self.assert_code("invalid_chronology", self.notice, emitted=5, received=4)

    def test_unknown_false_zero_and_contradiction_are_preserved(self):
        owner = self.owner()
        payloads = (None, False, 0, {"claim": True}, {"claim": False})
        for i, payload in enumerate(payloads):
            assertion = Assertion(ident("fact-" + str(i)), ident("subject"), ident("report"),
                                  ident("context"), payload, Instant(self.clock, 2), self.origin)
            notice = self.notice("delivery-" + str(i), assertion=assertion)
            owner.apply(self.command(owner, notice))
        received = [Notice.from_wire(wire).assertion.content for wire in owner.query()["received"]]
        self.assertIsNone(received[0])
        self.assertIs(received[1], False)
        self.assertIs(type(received[2]), int)
        self.assertEqual(received, list(payloads))

    def test_value_admission_rejects_subclasses_and_noncanonical_types(self):
        class DerivedId(StableId):
            pass
        class DerivedInstant(Instant):
            pass
        class DerivedOrigin(Origin):
            pass
        class DerivedAssertion(Assertion):
            pass
        class DerivedNotice(Notice):
            pass
        args = (ident("fact"), ident("subject"), ident("report"), ident("context"), {}, Instant(self.clock, 2), self.origin)
        self.assert_code("invalid_id", Assertion, DerivedId("test", "fact"), *args[1:])
        self.assert_code("invalid_time", Assertion, *args[:5], DerivedInstant(self.clock, 2), self.origin)
        self.assert_code("invalid_origin", Assertion, *args[:6], DerivedOrigin("input", ident("source"), ident("cause")))
        self.assert_code("invalid_assertion", DerivedAssertion, *args)
        notice = self.notice()
        self.assert_code("invalid_notice", DerivedNotice, notice.id, notice.assertion, notice.sender,
                         notice.recipient, notice.emitted_at, notice.receive_at, notice.origin)
        self.assert_code("invalid_assertion", Notice, ident("bad"), {}, notice.sender, notice.recipient,
                         notice.emitted_at, notice.receive_at, notice.origin)
        for content in (1.5, Fraction(1, 2), {1: "key"}, (1, 2)):
            with self.subTest(content=content), self.assertRaises(ContractError):
                self.assertion(content=content)

    def test_wire_rejects_unsupported_versions_unknown_fields_and_noncanonical_time(self):
        for value, constructor in ((self.assertion().to_wire(), Assertion.from_wire),
                                   (self.notice().to_wire(), Notice.from_wire)):
            for version in (True, "1", 0, 2):
                changed = deepcopy(value)
                changed["version"] = version
                self.assert_code("unsupported_version", constructor, changed)
            for field in ("schema", "id"):
                changed = deepcopy(value)
                del changed[field]
                self.assert_code("invalid_record", constructor, changed)
            changed = deepcopy(value)
            changed["unknown"] = None
            self.assert_code("invalid_record", constructor, changed)
        wire = self.notice().to_wire()
        wire["receive_at"]["ticks"] = "012"
        self.assert_code("invalid_integer", Notice.from_wire, wire)
        wire["receive_at"]["ticks"] = 12
        self.assert_code("invalid_integer", Notice.from_wire, wire)

    def test_entire_envelopes_must_fit_the_codec_not_only_content(self):
        assertion = self.assertion(content={"text": "x" * 80})
        size = len(codec.dumps(assertion.to_wire()).encode("utf-8"))
        with patch.object(codec, "MAX_BYTES", size - 1):
            self.assert_code("json_size", self.assertion, content={"text": "x" * 80})
        notice = self.notice()
        size = len(codec.dumps(notice.to_wire()).encode("utf-8"))
        with patch.object(codec, "MAX_BYTES", size - 1):
            self.assert_code("json_size", self.notice)
        with patch.object(codec, "MAX_STRING_BYTES", 8):
            self.assert_code("json_string", self.assertion, content="x" * 9)

    def test_rule_parameters_are_copied_and_manifest_is_versioned(self):
        parameters = {"increment": [3]}
        rule = self.score_rule(parameters=parameters)
        parameters["increment"].append(99)
        rule.parameters["increment"].append(101)
        manifest = rule.manifest()
        manifest["parameters"]["increment"].append(102)
        self.assertEqual(rule.manifest(), {"id": ident("score-rule").to_wire(),
                                          "version": "1", "parameters": {"increment": [3]}})
        with self.assertRaises(FrozenInstanceError):
            rule.version = 2
        for version in (True, 1.0, "1"):
            self.assert_code("invalid_integer", self.score_rule, version=version)
        for version in (0, INT64_MAX + 1):
            self.assert_code("integer_range", self.score_rule, version=version)
        self.assert_code("invalid_reception_rule", ReceptionRule, ident("bad"), 1, None, lambda data: None)
        self.assert_code("invalid_reception_rule", ReceptionRule, ident("bad"), 1, lambda data, n: None, None)
        self.assert_code("invalid_reception_rule", make_inbox_model, {})

    def test_initial_state_contains_no_received_notice_and_copies_data(self):
        data = {"custom": [1]}
        state = inbox_state(self.recipient, self.clock, data=data)
        data["custom"].append(2)
        self.assertEqual(state["received"], [])
        self.assertEqual(state["data"], {"custom": [1]})
        self.assertIsNone(state["rule"])
        self.assertEqual(state["max_notices"], "128")
        model = make_inbox_model()
        self.assertEqual(len(model.capabilities), 1)
        self.assertEqual(model.capabilities[0].id, RECEIVE_NOTICE)
        self.assertIsNone(model.validate_state(state))

    def test_initial_state_requires_rule_manifest_and_validated_data(self):
        rule = self.score_rule(parameters={"mode": "add"})
        state = inbox_state(self.recipient, self.clock, data={"score": 0}, rule=rule)
        self.assertEqual(state["rule"], rule.manifest())
        self.assert_code("invalid_score", inbox_state, self.recipient, self.clock, data={"score": -1}, rule=rule)
        self.assert_code("reception_rule_mismatch", make_inbox_model().validate_state, state)
        self.assert_code("reception_rule_mismatch", make_inbox_model(self.score_rule(version=2)).validate_state, state)
        self.assert_code("reception_rule_mismatch", make_inbox_model(self.score_rule(parameters={"mode": "replace"})).validate_state, state)
        for maximum in (0, MAX_NOTICES + 1):
            self.assert_code("integer_range", inbox_state, self.recipient, self.clock, max_notices=maximum)
        self.assert_code("invalid_integer", inbox_state, self.recipient, self.clock, max_notices=True)

    def test_received_state_import_checks_identity_order_recipient_and_clock(self):
        model = make_inbox_model()
        state = inbox_state(self.recipient, self.clock, max_notices=2)
        first, second = self.notice("one", received=12), self.notice("two", received=14)
        state["received"] = [first.to_wire(), second.to_wire()]
        self.assertIsNone(model.validate_state(state))
        cases = (([first.to_wire(), first.to_wire()], "duplicate_notice"),
                 ([second.to_wire(), first.to_wire()], "invalid_chronology"),
                 ([self.notice(recipient=ident("other")).to_wire()], "wrong_recipient"),
                 ([self.notice(clock=ident("other-clock")).to_wire()], "clock_mismatch"),
                 ([first.to_wire(), second.to_wire(), self.notice("three").to_wire()], "capacity_exceeded"))
        for notices, error in cases:
            with self.subTest(error=error):
                state["received"] = notices
                self.assert_code(error, model.validate_state, state)
        state["received"] = ()
        self.assert_code("json_type", model.validate_state, state)

    def test_data_validator_must_be_pure_and_return_none(self):
        def mutate(data):
            data["score"] += 1
        def mutate_then_fail(data):
            data["score"] += 1
            raise ValueError("bad validator")
        for validate in (mutate, mutate_then_fail):
            rule = ReceptionRule(ident("rule"), 1, lambda data, notice: Reject("unused"), validate)
            data = {"score": 0}
            self.assert_code("validator_mutated_state", inbox_state, self.recipient, self.clock,
                             rule=rule, data=data)
            self.assertEqual(data, {"score": 0})
        rule = ReceptionRule(ident("rule"), 1, lambda data, notice: Reject("unused"), lambda data: True)
        self.assert_code("invalid_validator_result", inbox_state, self.recipient, self.clock, rule=rule)
        def fail(data):
            raise RuntimeError("failed without mutation")
        rule = ReceptionRule(ident("rule"), 1, lambda data, notice: Reject("unused"), fail)
        with self.assertRaises(TransitionError) as caught:
            inbox_state(self.recipient, self.clock, rule=rule)
        self.assertEqual(caught.exception.code, "validator_failed")

    def test_reception_without_effect_preserves_data_and_declared_time(self):
        owner = self.owner(data={"other": [1]})
        notice = self.notice()
        result = owner.apply(self.command(owner, notice))
        self.assertIs(type(result), AcceptedReceipt)
        self.assertEqual(result.result, {"notice_id": notice.id.to_wire(),
                                        "received_at": {"clock_id": self.clock.to_wire(), "ticks": "12"},
                                        "effect": {"status": "none", "rule": None, "result": None}})
        self.assertEqual(owner.query()["data"], {"other": [1]})
        self.assertEqual(owner.query()["received"], [notice.to_wire()])
        self.assertEqual(owner.revision, 1)

    def test_reception_effect_and_notice_are_published_in_one_owner_revision(self):
        rule = self.score_rule(parameters={"unit": "game-score"})
        owner = self.owner(rule=rule, data={"score": 4})
        notice = self.notice()
        receipt = owner.apply(self.command(owner, notice))
        self.assertEqual(owner.query()["data"], {"score": 7})
        self.assertEqual(owner.query()["received"], [notice.to_wire()])
        self.assertEqual((receipt.before_revision, receipt.after_revision), (0, 1))
        self.assertEqual(receipt.result["effect"], {"status": "accepted", "rule": rule.manifest(),
                                                  "result": {"increment": 3}})

    def test_refused_effect_still_receives_notice_and_discards_callback_edits(self):
        def reject(data, notice):
            data["score"] = 999
            return Reject("not_applicable", {"why": "unknown dimension"})
        rule = self.score_rule(reject)
        owner = self.owner(rule=rule, data={"score": 4})
        notice = self.notice()
        receipt = owner.apply(self.command(owner, notice))
        self.assertIs(type(receipt), AcceptedReceipt)
        self.assertEqual(owner.query()["data"], {"score": 4})
        self.assertEqual(len(owner.query()["received"]), 1)
        self.assertEqual(receipt.result["effect"], {
            "status": "refused", "rule": rule.manifest(),
            "result": {"schema": "noyau.rejection", "version": 1,
                       "code": "not_applicable", "details": {"why": "unknown dimension"}},
        })

    def test_exception_and_bad_return_do_not_publish_any_part(self):
        def fail(data, notice):
            data["score"] = 500
            raise RuntimeError("effect failed")
        for receive in (fail, lambda data, notice: {"invalid": "decision"}):
            owner = self.owner(rule=self.score_rule(receive), data={"score": 4})
            before = codec.dumps(owner.export_state())
            with self.assertRaises(TransitionError):
                owner.apply(self.command(owner, self.notice()))
            self.assertEqual(codec.dumps(owner.export_state()), before)

    def test_invalid_effect_state_does_not_publish_reception_or_receipt(self):
        rule = self.score_rule(lambda data, notice: Accept({"score": -1}, "invalid score"))
        owner = self.owner(rule=rule, data={"score": 4})
        before = owner.export_state()
        self.assert_code("invalid_score", owner.apply, self.command(owner, self.notice()))
        self.assertEqual(owner.export_state(), before)
        self.assertIsNone(owner.receipt(self.notice().id))

    def test_exact_replay_after_restart_does_not_repeat_effect(self):
        calls = []
        def receive(data, notice):
            calls.append(notice.id)
            return Accept({"score": data["score"] + 3}, {"applied": True})
        rule = self.score_rule(receive)
        owner = self.owner(rule=rule, data={"score": 1})
        command = self.command(owner, self.notice())
        receipt = owner.apply(command)
        self.assertIs(owner.apply(command), receipt)
        restored = CommandOwner.from_state(codec.loads(codec.dumps(owner.export_state())), make_inbox_model(rule))
        self.assertEqual(restored.apply(command).to_wire(), receipt.to_wire())
        self.assertEqual(restored.query()["data"], {"score": 4})
        self.assertEqual(len(restored.query()["received"]), 1)
        self.assertEqual(calls, [self.notice().id])

    def test_duplicate_delivery_identity_cannot_change_payload(self):
        owner = self.owner()
        notice = self.notice()
        owner.apply(self.command(owner, notice))
        changed = self.notice(assertion=self.assertion(content={"value": 8}))
        before = owner.export_state()
        self.assert_code("id_conflict", owner.apply, self.command(owner, changed, revision=0))
        self.assertEqual(owner.export_state(), before)

    def test_same_assertion_in_distinct_notices_is_not_silently_deduplicated(self):
        owner = self.owner(rule=self.score_rule(), data={"score": 0})
        assertion = self.assertion()
        for name in ("one", "two"):
            notice = self.notice(name, assertion=assertion)
            owner.apply(self.command(owner, notice))
        self.assertEqual(owner.query()["data"], {"score": 6})
        self.assertEqual(len(owner.query()["received"]), 2)

    def test_assertion_identity_cannot_change_across_received_notices(self):
        first = self.assertion(content={"value": 1})
        changed = (
            self.assertion(content={"value": True}),
            self.assertion(content={"value": 2}),
            self.assertion(content={"value": 1}, at=3),
            Assertion(first.id, first.subject, first.kind, first.context, first.content,
                      first.at, Origin("input", ident("another-source"), ident("cause"))),
        )
        owner = self.owner()
        notice = self.notice("first", assertion=first)
        owner.apply(self.command(owner, notice))
        before = owner.export_state()
        for assertion in changed:
            with self.subTest(assertion=assertion):
                second = self.notice("second", assertion=assertion)
                refusal = owner.apply(self.command(owner, second))
                self.assertEqual(refusal.code, "assertion_conflict")
                self.assertEqual(owner.export_state(), before)
                state = owner.query()
                state["received"].append(second.to_wire())
                self.assert_code("assertion_conflict", make_inbox_model().validate_state, state)

    def test_assertion_identity_consistency_is_local_to_the_inbox(self):
        first, second = self.owner(), self.owner()
        first_notice = self.notice("one", assertion=self.assertion(content={"value": 1}))
        second_notice = self.notice("two", assertion=self.assertion(content={"value": 2}))
        first.apply(self.command(first, first_notice))
        second.apply(self.command(second, second_notice))
        self.assertEqual(Notice.from_wire(first.query()["received"][0]).assertion.content, {"value": 1})
        self.assertEqual(Notice.from_wire(second.query()["received"][0]).assertion.content, {"value": 2})

    def test_wrong_recipient_clock_or_past_reception_have_no_effect(self):
        owner = self.owner()
        owner.apply(self.command(owner, self.notice()))
        bad = ((self.notice("other", recipient=ident("other")), "wrong_recipient"),
               (self.notice("clock", clock=ident("other-clock")), "clock_mismatch"),
               (self.notice("old", received=11), "past_reception"))
        before = owner.export_state()
        for notice, code in bad:
            with self.subTest(code=code):
                refusal = owner.apply(self.command(owner, notice))
                self.assertIs(type(refusal), Reject)
                self.assertEqual(refusal.code, code)
                self.assertEqual(owner.export_state(), before)

    def test_capacity_refuses_without_evicting_replay_identity(self):
        owner = self.owner(max_notices=1)
        first = self.command(owner, self.notice("one"))
        receipt = owner.apply(first)
        before = owner.export_state()
        refusal = owner.apply(self.command(owner, self.notice("two")))
        self.assertEqual(refusal.code, "capacity_exceeded")
        self.assertEqual(owner.export_state(), before)
        self.assertIs(owner.apply(first), receipt)

    def test_command_identity_must_be_notice_identity(self):
        owner = self.owner()
        before = owner.export_state()
        with self.assertRaises(TransitionError) as caught:
            owner.apply(self.command(owner, self.notice(), command_id=ident("different-command")))
        self.assertIsInstance(caught.exception.__cause__, ContractError)
        self.assertEqual(caught.exception.__cause__.code, "notice_identity_mismatch")
        self.assertEqual(owner.export_state(), before)

    def test_imported_received_identity_cannot_be_applied_again_without_receipt(self):
        model = make_inbox_model()
        state = inbox_state(self.recipient, self.clock)
        notice = self.notice()
        state["received"] = [notice.to_wire()]
        owner = CommandOwner(ident("owner"), model, state, self.origin)
        before = owner.export_state()
        refusal = owner.apply(self.command(owner, notice))
        self.assertEqual(refusal.code, "notice_already_received")
        self.assertEqual(owner.export_state(), before)

    def test_read_views_do_not_mutate_reception_history_or_optional_data(self):
        owner = self.owner(rule=self.score_rule(), data={"score": 0})
        owner.apply(self.command(owner, self.notice()))
        before = codec.dumps(owner.export_state())
        view = owner.query()
        view["received"][0]["assertion"]["content"]["value"] = 99
        view["data"]["score"] = 77
        self.assertEqual(codec.dumps(owner.export_state()), before)

    def test_import_is_independent_of_relations_geometry_agents_and_rendering(self):
        code = (
            "import sys\n"
            "import noyau.information\n"
            "for name in ('noyau.relations', 'noyau.occupancy', 'noyau.motion', "
            "'noyau.mechanics', 'noyau.graphics', 'noyau.graphics_tk', 'tkinter'):\n"
            "    assert name not in sys.modules, name\n"
        )
        completed = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
