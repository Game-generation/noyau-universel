"""End-to-end boundaries of delayed, received-only information."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from noyau import codec
from noyau.commands import Accept, Command, CommandOwner, Reject, TransitionError
from noyau.contracts import ContractError, Origin, StableId
from noyau.information import (
    Assertion, Notice, ReceptionRule, RECEIVE_NOTICE, inbox_state, make_inbox_model,
)
from noyau.information_delivery import NOTICE_KIND, NoticeDelivery
from noyau.temporal import Clock, EventQueue, Instant, ScheduledItem


def sid(value):
    return StableId("delivery-test", value)


class NoticeDeliveryTests(TestCase):
    def setUp(self):
        self.clock = Clock(sid("clock"), sid("epoch"))
        self.origin = Origin("initial", sid("source"), sid("configuration"))
        self.receiver = sid("receiver")

    def make_delivery(self, *, rule=None, data=None, maximum=16, per_tick=16,
                      recipient=None, owner_max=None):
        recipient = self.receiver if recipient is None else recipient
        model = make_inbox_model(rule)
        owner = CommandOwner(sid("owner"), model,
            inbox_state(recipient, self.clock.id, data=data, max_notices=maximum, rule=rule),
            self.origin, max_receipts=maximum if owner_max is None else owner_max)
        queue = EventQueue(sid("queue"), self.clock, max_entries=maximum, instant_limit=per_tick)
        return NoticeDelivery(sid("delivery"), queue, owner), model

    def notice(self, name="first", *, at=2, emitted=5, due=12, recipient=None,
               assertion=None, content=None):
        if assertion is None:
            assertion = Assertion(sid("assertion-" + name), sid("subject"), sid("report"),
                sid("context"), {"reading": name} if content is None else content,
                self.clock.instant(at), self.origin)
        return Notice(sid(name), assertion, sid("sender"),
            self.receiver if recipient is None else recipient,
            self.clock.instant(emitted), self.clock.instant(due), self.origin)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def counting_rule(self, calls, *, parameters=None):
        def receive(data, notice):
            calls.append(notice.id)
            return Accept({"count": data["count"] + 1}, {"changed": True})
        def validate(data):
            if type(data) is not dict or set(data) != {"count"} or type(data["count"]) is not int:
                raise ContractError("invalid_count", "A count is required")
        return ReceptionRule(sid("count-rule"), 1, receive, validate, parameters)

    def test_reads_cannot_deliver_or_reveal_a_notice(self):
        stream, _ = self.make_delivery()
        notice = self.notice()
        stream.schedule(notice)
        before = stream.export_state()
        for _ in range(10):
            self.assertEqual(stream.received(), ())
            self.assertIsNone(stream.received_notice(notice.id))
            self.assertIsNone(stream.receipt(notice.id))
            self.assertEqual(stream.query_state()["received"], ())
            self.assertEqual(stream.query_progress(self.clock.instant(11))["status"], "not_due")
            self.assertIsNone(stream.deliver_next(self.clock.instant(11)))
        self.assertEqual(stream.export_state(), before)

    def test_transit_restore_and_three_distinct_dates(self):
        stream, model = self.make_delivery()
        notice = self.notice(at=2, emitted=5, due=12)
        stream.schedule(notice)
        wire = codec.dumps(stream.export_state())
        restored = NoticeDelivery.from_state(codec.loads(wire), model)
        self.assertEqual(codec.dumps(restored.export_state()), wire)
        self.assertEqual(restored.received(), ())
        receipt = restored.deliver_next(self.clock.instant(30))
        self.assertEqual(receipt.result["received_at"], self.clock.instant(12).to_wire())
        self.assertEqual(restored.now, self.clock.instant(12))
        self.assertEqual(restored.received()[0].assertion.at.ticks, 2)
        self.assertEqual(restored.received()[0].emitted_at.ticks, 5)
        self.assertEqual(receipt.command.origin, Origin("event", stream.id, notice.id))
        self.assertEqual(restored.advance_to(self.clock.instant(30)), self.clock.instant(30))

    def test_arrival_order_constructs_revisions_only_when_received(self):
        calls = []
        stream, model = self.make_delivery(rule=self.counting_rule(calls), data={"count": 0})
        slow, fast = self.notice("slow", emitted=3, due=20), self.notice("fast", emitted=5, due=10)
        stream.schedule(slow)
        stream.schedule(fast)
        restored = NoticeDelivery.from_state(stream.export_state(), model)
        first = restored.deliver_next(self.clock.instant(30))
        second = restored.deliver_next(self.clock.instant(30))
        self.assertEqual([first.command.id, second.command.id], [fast.id, slow.id])
        self.assertEqual([first.command.expected_revision, second.command.expected_revision], [0, 1])
        self.assertEqual(restored.query_state()["data"], {"count": 2})
        self.assertEqual(calls, [fast.id, slow.id])
        self.assertEqual(NoticeDelivery.from_state(restored.export_state(), model).received(), (fast, slow))

    def test_same_time_uses_phase_then_admission_rank(self):
        stream, model = self.make_delivery()
        a, b, c = (self.notice(name) for name in ("a", "b", "c"))
        stream.schedule(a, phase=1)
        stream.schedule(b, phase=0)
        stream.schedule(c, phase=0)
        self.assertEqual([stream.deliver_next(self.clock.instant(12)).command.id for _ in range(3)],
                         [b.id, c.id, a.id])
        self.assertEqual(NoticeDelivery.from_state(stream.export_state(), model).received(), (b, c, a))

    def test_duplicate_before_after_and_after_restore_does_not_repeat_effect(self):
        calls = []
        stream, model = self.make_delivery(rule=self.counting_rule(calls), data={"count": 0})
        notice = self.notice()
        self.assertEqual(stream.schedule(notice), 0)
        before = stream.export_state()
        self.assertEqual(stream.schedule(notice), 0)
        self.assertEqual(stream.export_state(), before)
        receipt = stream.deliver_next(self.clock.instant(12))
        after = stream.export_state()
        self.assertEqual(stream.schedule(notice), 0)
        self.assertIs(stream.receipt(notice.id), receipt)
        self.assertIsNone(stream.deliver_next(self.clock.instant(12)))
        self.assertEqual(stream.export_state(), after)
        restored = NoticeDelivery.from_state(after, model)
        self.assertEqual(restored.schedule(notice), 0)
        self.assertEqual(restored.receipt(notice.id), receipt)
        self.assertIsNone(restored.deliver_next(self.clock.instant(20)))
        self.assertEqual(calls, [notice.id])

    def test_changed_identity_or_phase_is_not_duplicate(self):
        stream, _ = self.make_delivery()
        notice = self.notice()
        stream.schedule(notice)
        before = stream.export_state()
        self.assert_code("id_conflict", stream.schedule, replace(notice, receive_at=self.clock.instant(13)))
        self.assert_code("id_conflict", stream.schedule, notice, phase=1)
        self.assertEqual(stream.export_state(), before)

    def test_same_assertion_may_be_forwarded_but_not_reassigned(self):
        stream, _ = self.make_delivery()
        notice = self.notice()
        stream.schedule(notice)
        stream.schedule(self.notice("copy", assertion=notice.assertion))
        changed = Assertion(notice.assertion.id, notice.assertion.subject, notice.assertion.kind,
            notice.assertion.context, {"reading": False}, notice.assertion.at, notice.assertion.origin)
        before = stream.export_state()
        self.assert_code("assertion_conflict", stream.schedule, self.notice("conflict", assertion=changed))
        self.assertEqual(stream.export_state(), before)

    def test_cancellation_keeps_identity_and_does_not_consume_owner_revision(self):
        stream, model = self.make_delivery()
        cancelled, received = self.notice("cancelled", due=8), self.notice("received", due=10)
        stream.schedule(cancelled)
        stream.schedule(received)
        self.assertEqual(stream.cancel(cancelled.id), "cancelled")
        state = stream.export_state()
        self.assertEqual(stream.cancel(cancelled.id), "cancelled")
        self.assertEqual(stream.export_state(), state)
        receipt = stream.deliver_next(self.clock.instant(30))
        self.assertEqual(receipt.command.expected_revision, 0)
        self.assertIsNone(stream.received_notice(cancelled.id))
        self.assertEqual(stream.cancel(received.id), "delivered")
        restored = NoticeDelivery.from_state(stream.export_state(), model)
        self.assertEqual(restored.schedule(cancelled), 0)
        self.assertEqual(restored.received(), (received,))

    def test_two_destinations_do_not_share_receptions(self):
        first, _ = self.make_delivery()
        second, _ = self.make_delivery(recipient=sid("other-recipient"))
        a = self.notice()
        b = self.notice("copy", recipient=sid("other-recipient"), assertion=a.assertion, due=20)
        first.schedule(a)
        second.schedule(b)
        first.deliver_next(self.clock.instant(12))
        self.assertIsNone(second.deliver_next(self.clock.instant(12)))
        self.assertEqual(second.received(), ())
        self.assert_code("wrong_recipient", first.schedule, b)

    def test_effect_refusal_preserves_data_but_receives_notice(self):
        def refuse(data, notice):
            data["count"] = 999
            return Reject("no_permission", {"required": "explicit"})
        rule = ReceptionRule(sid("refuse"), 1, refuse, lambda data: None)
        stream, model = self.make_delivery(rule=rule, data={"count": 4})
        notice = self.notice()
        stream.schedule(notice)
        receipt = stream.deliver_next(self.clock.instant(12))
        self.assertEqual(stream.query_state()["data"], {"count": 4})
        self.assertEqual(stream.received(), (notice,))
        self.assertEqual(receipt.result["effect"]["status"], "refused")
        self.assertEqual(receipt.result["effect"]["result"]["code"], "no_permission")
        self.assertEqual(NoticeDelivery.from_state(stream.export_state(), model).received(), (notice,))

    def test_exception_keeps_notice_in_transit_without_any_publication(self):
        def fail(data, notice):
            data["count"] += 1
            raise RuntimeError("effect failure")
        rule = ReceptionRule(sid("failure"), 1, fail, lambda data: None)
        stream, model = self.make_delivery(rule=rule, data={"count": 0})
        stream.schedule(self.notice())
        before = stream.export_state()
        with self.assertRaises(TransitionError):
            stream.deliver_next(self.clock.instant(30))
        self.assertEqual(stream.export_state(), before)
        self.assertEqual(stream.received(), ())
        self.assertEqual(stream.query_progress()["status"], "ready")
        self.assertEqual(NoticeDelivery.from_state(before, model).export_state(), before)

    def test_queue_commit_failure_cannot_publish_prepared_owner_effect(self):
        calls = []
        stream, _ = self.make_delivery(rule=self.counting_rule(calls), data={"count": 0})
        stream.schedule(self.notice())
        before = stream.export_state()
        with patch.object(EventQueue, "commit", side_effect=RuntimeError("injected commit failure")):
            with self.assertRaises(RuntimeError):
                stream.deliver_next(self.clock.instant(12))
        self.assertEqual(stream.export_state(), before)
        self.assertEqual(stream.query_state()["data"], {"count": 0})
        self.assertEqual(stream.received(), ())

    def test_combined_budget_failure_cannot_publish_either_component(self):
        stream, _ = self.make_delivery()
        stream.schedule(self.notice())
        before = stream.export_state()
        # Separately valid queue and owner are not enough: reject the final
        # shared candidate, after both private operations have succeeded.
        original = NoticeDelivery._check_budget
        def bounded(instance, candidate):
            if candidate.owner.revision:
                raise ContractError("json_size", "injected complete bundle bound")
            return original(instance, candidate)
        with patch.object(NoticeDelivery, "_check_budget", bounded):
            self.assert_code("json_size", stream.deliver_next, self.clock.instant(12))
        self.assertEqual(stream.export_state(), before)

    def test_actual_codec_limit_can_block_reception_without_losing_notice(self):
        stream, _ = self.make_delivery()
        stream.schedule(self.notice(content={"text": "x" * 500}))
        before = stream.export_state()
        current_bytes = len(codec.dumps(before).encode("utf-8"))
        with patch.object(codec, "MAX_BYTES", current_bytes + 100):
            with self.assertRaises((ContractError, TransitionError)):
                stream.deliver_next(self.clock.instant(12))
        self.assertEqual(stream.export_state(), before)
        self.assertIsNotNone(stream.deliver_next(self.clock.instant(12)))

    def test_failed_schedule_leaves_no_identity_or_queue_rank(self):
        stream, _ = self.make_delivery()
        before = stream.export_state()
        notice = self.notice(content={"text": "x" * 1000})
        with patch.object(codec, "MAX_BYTES", len(codec.dumps(before).encode("utf-8")) + 30):
            with self.assertRaises(ContractError):
                stream.schedule(notice)
        self.assertEqual(stream.export_state(), before)
        self.assertEqual(stream.schedule(notice), 0)

    def test_capacity_includes_cancelled_identities(self):
        stream, _ = self.make_delivery(maximum=1)
        notice = self.notice()
        stream.schedule(notice)
        stream.cancel(notice.id)
        before = stream.export_state()
        self.assert_code("capacity_exceeded", stream.schedule, self.notice("second"))
        self.assertEqual(stream.schedule(notice), 0)
        self.assertEqual(stream.export_state(), before)

    def test_receipt_capacity_also_bounds_admission(self):
        stream, _ = self.make_delivery(maximum=4, owner_max=1)
        stream.schedule(self.notice())
        self.assert_code("capacity_exceeded", stream.schedule, self.notice("second"))

    def test_instant_budget_cannot_be_bypassed_by_advancing_time(self):
        stream, model = self.make_delivery(per_tick=1)
        a, b = self.notice("a"), self.notice("b")
        stream.schedule(a)
        stream.schedule(b)
        stream.deliver_next(self.clock.instant(30))
        before = stream.export_state()
        self.assert_code("instant_limit", stream.deliver_next, self.clock.instant(30))
        self.assert_code("instant_limit", stream.advance_to, self.clock.instant(30))
        self.assertEqual(stream.query_progress()["blocker"], "instant_limit")
        restored = NoticeDelivery.from_state(before, model)
        self.assert_code("instant_limit", restored.deliver_next, self.clock.instant(30))
        restored.cancel(b.id)
        self.assertEqual(restored.advance_to(self.clock.instant(30)), self.clock.instant(30))
        self.assertEqual(stream.export_state(), before)

    def test_pending_notice_prevents_advance_and_empty_delivery_does_not_advance(self):
        stream, _ = self.make_delivery()
        stream.schedule(self.notice())
        self.assertIsNone(stream.deliver_next(self.clock.instant(11)))
        self.assertEqual(stream.now.ticks, 0)
        stream.advance_to(self.clock.instant(11))
        self.assert_code("pending_delivery", stream.advance_to, self.clock.instant(30))
        stream.deliver_next(self.clock.instant(30))
        self.assertIsNone(stream.deliver_next(self.clock.instant(30)))
        self.assertEqual(stream.now.ticks, 12)

    def test_clock_and_time_boundaries_are_explicit(self):
        stream, _ = self.make_delivery()
        self.assert_code("clock_mismatch", stream.deliver_next, Instant(sid("other-clock"), 12))
        self.assert_code("invalid_time", stream.deliver_next, 12)
        stream.advance_to(self.clock.instant(20))
        self.assert_code("past_target", stream.query_progress, self.clock.instant(19))
        self.assert_code("past_target", stream.deliver_next, self.clock.instant(19))

    def test_future_emission_requires_no_global_clock_inference(self):
        stream, _ = self.make_delivery()
        notice = self.notice(at=2, emitted=20, due=30)
        stream.schedule(notice)
        self.assertEqual(stream.now.ticks, 0)
        self.assertIsNone(stream.deliver_next(self.clock.instant(29)))
        stream.deliver_next(self.clock.instant(30))
        self.assertEqual(stream.received(), (notice,))

    def test_original_components_and_returned_data_are_not_live_aliases(self):
        model = make_inbox_model()
        queue = EventQueue(sid("queue"), self.clock)
        data = {"list": []}
        owner = CommandOwner(sid("owner"), model,
            inbox_state(self.receiver, self.clock.id, data=data), self.origin)
        stream = NoticeDelivery(sid("delivery"), queue, owner)
        data["list"].append("external")
        notice = self.notice()
        owner.apply(Command(notice.id, owner.id, RECEIVE_NOTICE, 1, 0, notice.to_wire(), self.origin))
        queue.schedule(ScheduledItem(notice.id, notice.receive_at, 0, owner.id, NOTICE_KIND,
                                     notice.to_wire(), notice.origin))
        self.assertEqual(stream.received(), ())
        self.assertEqual(stream.query_progress()["status"], "empty")
        view = stream.query_state()
        view["data"]["list"].append("changed")
        self.assertEqual(stream.query_state()["data"], {"list": []})

    def test_received_queries_reuse_values_without_json_or_rule_execution(self):
        stream, _ = self.make_delivery()
        notice = self.notice()
        stream.schedule(notice)
        receipt = stream.deliver_next(self.clock.instant(12))
        view = stream.received()
        with patch.object(codec, "dumps", side_effect=AssertionError("unexpected encoding")), \
             patch.object(codec, "loads", side_effect=AssertionError("unexpected decoding")):
            for _ in range(25):
                self.assertIs(stream.received(), view)
                self.assertIs(stream.received_notice(notice.id), notice)
                self.assertIs(stream.receipt(notice.id), receipt)

    def test_reentrant_callback_cannot_schedule_into_delivery(self):
        holder = {}
        def receive(data, notice):
            holder["stream"].schedule(self.notice("nested", due=20))
            return Accept(data, None)
        rule = ReceptionRule(sid("reentrant"), 1, receive, lambda data: None)
        stream, _ = self.make_delivery(rule=rule)
        holder["stream"] = stream
        stream.schedule(self.notice())
        before = stream.export_state()
        with self.assertRaises(TransitionError) as caught:
            stream.deliver_next(self.clock.instant(12))
        self.assertEqual(caught.exception.__cause__.code, "reentrant_write")
        self.assertEqual(stream.export_state(), before)

    def test_import_never_reexecutes_receive_callback(self):
        calls = []
        rule = self.counting_rule(calls)
        stream, model = self.make_delivery(rule=rule, data={"count": 0})
        stream.schedule(self.notice())
        stream.deliver_next(self.clock.instant(12))
        checkpoint = stream.export_state()
        restored = NoticeDelivery.from_state(checkpoint, model)
        self.assertEqual(restored.export_state(), checkpoint)
        self.assertEqual(len(calls), 1)

    def test_import_requires_exact_rule_parameters_not_python_numeric_equality(self):
        calls = []
        rule = self.counting_rule(calls, parameters={"factor": 1})
        stream, model = self.make_delivery(rule=rule, data={"count": 0})
        stream.schedule(self.notice())
        stream.deliver_next(self.clock.instant(12))
        state = stream.export_state()
        state["owner"]["receipts"][0]["result"]["effect"]["rule"]["parameters"]["factor"] = True
        self.assert_code("model_mismatch", NoticeDelivery.from_state, state, model)
        wrong_model = make_inbox_model(self.counting_rule(calls, parameters={"factor": True}))
        self.assert_code("reception_rule_mismatch", NoticeDelivery.from_state, stream.export_state(), wrong_model)

    def test_import_rejects_tampered_cross_component_links(self):
        stream, model = self.make_delivery()
        stream.schedule(self.notice())
        stream.deliver_next(self.clock.instant(12))
        good = stream.export_state()
        def payload_content(s):
            s["queue"]["records"][0]["item"]["payload"]["assertion"]["content"] = {"different": True}
        def queue_target(s):
            s["queue"]["records"][0]["item"]["target"] = sid("different").to_wire()
        def command_origin(s):
            s["owner"]["receipts"][0]["command"]["origin"]["cause"] = sid("different").to_wire()
        def result_date(s):
            s["owner"]["receipts"][0]["result"]["received_at"]["ticks"] = "13"
        def result_id(s):
            s["owner"]["receipts"][0]["result"]["notice_id"] = sid("different").to_wire()
        def remove_received(s):
            s["owner"]["state"]["received"] = []
        for corrupt in (payload_content, queue_target, command_origin, result_date, result_id, remove_received):
            with self.subTest(corrupt=corrupt.__name__):
                altered = deepcopy(good)
                corrupt(altered)
                with self.assertRaises(ContractError):
                    NoticeDelivery.from_state(altered, model)
        self.assertEqual(stream.export_state(), good)

    def test_import_rejects_conflicting_assertions_while_in_transit(self):
        stream, model = self.make_delivery()
        first = self.notice()
        second = self.notice("copy", assertion=first.assertion)
        stream.schedule(first)
        stream.schedule(second)
        state = stream.export_state()
        state["queue"]["records"][1]["item"]["payload"]["assertion"]["content"] = {"different": True}
        self.assert_code("assertion_conflict", NoticeDelivery.from_state, state, model)

    def test_import_rejects_impossible_individual_ack_revision(self):
        stream, model = self.make_delivery()
        stream.schedule(self.notice("a", at=0, emitted=0, due=0))
        stream.schedule(self.notice("b", at=0, emitted=0, due=0))
        stream.deliver_next(self.clock.instant(0))
        stream.deliver_next(self.clock.instant(0))
        state = stream.export_state()
        # Legal as a standalone EventQueue batch, impossible in this adapter.
        state["queue"]["revision"] = "3"
        EventQueue.from_state(state["queue"])
        self.assert_code("invalid_state", NoticeDelivery.from_state, state, model)

    def test_import_rejects_delivered_status_without_any_reception(self):
        stream, model = self.make_delivery()
        stream.schedule(self.notice())
        state = stream.export_state()
        queue = EventQueue.from_state(state["queue"])
        queue.commit(queue.preview_until(self.clock.instant(12), 1))
        state["queue"] = queue.export_state()
        self.assert_code("invalid_state", NoticeDelivery.from_state, state, model)

    def test_contradictory_assertions_remain_distinct_received_information(self):
        stream, model = self.make_delivery()
        yes, no = self.notice("yes", content={"open": True}), self.notice("no", content={"open": False})
        stream.schedule(yes)
        stream.schedule(no)
        stream.deliver_next(self.clock.instant(12))
        stream.deliver_next(self.clock.instant(12))
        restored = NoticeDelivery.from_state(stream.export_state(), model)
        self.assertEqual([n.assertion.content for n in restored.received()], [{"open": True}, {"open": False}])
        self.assertIsNone(restored.query_state()["data"])

    def test_nonempty_components_and_noncanonical_types_are_refused(self):
        stream, model = self.make_delivery()
        stream.schedule(self.notice())
        queue = EventQueue.from_state(stream.export_state()["queue"])
        owner = CommandOwner.from_state(stream.export_state()["owner"], model)
        self.assert_code("nonempty_components", NoticeDelivery, sid("new"), queue, owner)
        self.assert_code("invalid_notice", stream.schedule, self.notice().to_wire())
        self.assert_code("invalid_id", stream.received_notice, "first")
        class DerivedDelivery(NoticeDelivery):
            pass
        self.assert_code("invalid_components", DerivedDelivery.from_state, stream.export_state(), model)

