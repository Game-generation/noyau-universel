"""Conformance risks for one optional command owner; no application model."""

from dataclasses import FrozenInstanceError
import unittest
from unittest.mock import patch

from noyau import codec
from noyau.commands import (
    Accept, AcceptedReceipt, Capability, Command, CommandOwner, MAX_CAPABILITIES,
    MAX_RECEIPTS, OwnerModel, Reject, TransitionError,
)
from noyau.contracts import ContractError, INT64_MAX, Origin, StableId


def ident(value: str) -> StableId:
    return StableId("test", value)


def validate_counter(state):
    if (type(state) is not dict or set(state) != {"count"}
            or type(state["count"]) is not int or not 0 <= state["count"] <= 10):
        raise ContractError("invalid_counter", "Test counter is outside its domain")


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.initial_origin = Origin("initial", ident("source"), ident("configuration"))
        self.input_origin = Origin("input", ident("source"), ident("request"))
        self.calls = []

        def transition(state, command):
            self.calls.append(command.id)
            payload = command.payload
            if type(payload) is not int:
                return Reject("invalid_delta")
            state["count"] += payload
            if not 0 <= state["count"] <= 10:
                return Reject("counter_limit", {"requested": state["count"]})
            return Accept(state, {"count": state["count"]})

        self.transition = transition
        self.model = self.make_model()

    def make_model(self, transition=None, validator=validate_counter):
        capability = Capability(ident("add"), 1, transition or self.transition)
        return OwnerModel(ident("counter-model"), 1, [capability], validator)

    def owner(self, model=None, **limits):
        return CommandOwner(ident("owner"), model or self.model, {"count": 0},
                            self.initial_origin, **limits)

    def command(self, name="a", revision=0, payload=1, **overrides):
        fields = {"id": ident(name), "target": ident("owner"), "capability": ident("add"),
                  "capability_version": 1, "expected_revision": revision,
                  "payload": payload, "origin": self.input_origin}
        fields.update(overrides)
        return Command(**fields)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_acceptance_publishes_state_revision_and_receipt_together(self):
        owner = self.owner()
        command = self.command(payload=3)
        receipt = owner.apply(command)
        self.assertIsInstance(receipt, AcceptedReceipt)
        self.assertEqual((owner.query(), owner.revision), ({"count": 3}, 1))
        self.assertEqual((receipt.before_revision, receipt.after_revision), (0, 1))
        self.assertEqual(receipt.result, {"count": 3})
        self.assertEqual(receipt.command, command)
        self.assertEqual(owner.receipt(command.id), receipt)
        self.assertEqual(owner.export_state()["receipts"], [receipt.to_wire()])

    def test_explicit_refusal_does_not_mutate_or_consume_identity(self):
        owner = self.owner()
        before = owner.export_state()
        command = self.command(payload=11)
        refusal = owner.apply(command)
        self.assertEqual(refusal, Reject("counter_limit", {"requested": 11}))
        self.assertEqual(owner.export_state(), before)
        self.assertIsNone(owner.receipt(command.id))
        self.assertEqual(owner.apply(command), refusal)
        self.assertEqual(len(self.calls), 2)
        accepted = owner.apply(self.command(payload=2))
        self.assertEqual(accepted.after_revision, 1)
        self.assertEqual(owner.query(), {"count": 2})

    def test_exact_repeat_precedes_revision_and_capacity_checks(self):
        owner = self.owner(max_receipts=2)
        first = self.command(payload=3)
        receipt = owner.apply(first)
        owner.apply(self.command("b", 1, 2))
        before = owner.export_state()
        repeated = Command.from_wire(codec.loads(codec.dumps(first.to_wire())))
        self.assertEqual(owner.apply(repeated), receipt)
        self.assertEqual(owner.export_state(), before)
        self.assertEqual(len(self.calls), 2)
        self.assert_code("capacity_exceeded", owner.apply, self.command("c", 2))
        self.assertEqual(owner.export_state(), before)

    def test_repeated_id_compares_every_command_field_before_other_checks(self):
        owner = self.owner(max_receipts=1)
        original = self.command()
        owner.apply(original)
        before = owner.export_state()
        changed = [
            self.command(target=ident("another-owner")),
            self.command(capability=ident("absent")),
            self.command(capability_version=2),
            self.command(revision=1),
            self.command(payload=True),
            self.command(origin=Origin("event", ident("source"), ident("another-cause"))),
        ]
        for command in changed:
            with self.subTest(command=command):
                self.assert_code("id_conflict", owner.apply, command)
                self.assertEqual(owner.export_state(), before)
        self.assertEqual(self.calls, [original.id])

    def test_command_equality_is_canonical_but_preserves_json_types(self):
        first = self.command(payload={"b": [1], "a": False})
        same = self.command(payload={"a": False, "b": [1]})
        changed = self.command(payload={"a": 0, "b": [1]})
        self.assertEqual(first, same)
        self.assertNotEqual(first, changed)

    def test_preconditions_do_not_invoke_the_transition_or_change_state(self):
        owner = self.owner()
        before = owner.export_state()
        failures = [
            ("wrong_target", self.command(target=ident("other"))),
            ("unknown_capability", self.command(capability=ident("absent"))),
            ("unsupported_capability_version", self.command(capability_version=2)),
            ("stale_revision", self.command(revision=1)),
            ("invalid_command", {}),
        ]
        for code, command in failures:
            with self.subTest(code=code):
                self.assert_code(code, owner.apply, command)
                self.assertEqual(owner.export_state(), before)
        self.assertEqual(self.calls, [])
        owner.apply(self.command())
        self.assertEqual(owner.revision, 1)

    def test_accepted_noop_still_advances_revision_once(self):
        owner = self.owner()
        command = self.command(payload=0)
        receipt = owner.apply(command)
        self.assertEqual(owner.query(), {"count": 0})
        self.assertEqual(owner.revision, 1)
        self.assertEqual(owner.apply(command), receipt)
        self.assertEqual(owner.revision, 1)

    def test_transition_exception_is_distinct_and_preserves_cause(self):
        failure = RuntimeError("consumer failed")

        def broken(state, command):
            state["count"] = 9
            raise failure

        owner = self.owner(self.make_model(broken))
        before = owner.export_state()
        for _ in range(2):
            with self.assertRaises(TransitionError) as caught:
                owner.apply(self.command())
            self.assertEqual(caught.exception.code, "transition_failed")
            self.assertIs(caught.exception.__cause__, failure)
            self.assertEqual(owner.export_state(), before)

    def test_transition_contract_exception_is_not_an_explicit_refusal(self):
        failure = ContractError("consumer_bug", "Wrong callback implementation")

        def broken(state, command):
            raise failure

        owner = self.owner(self.make_model(broken))
        with self.assertRaises(TransitionError) as caught:
            owner.apply(self.command())
        self.assertIs(caught.exception.__cause__, failure)
        self.assertEqual(owner.revision, 0)

    def test_invalid_candidate_result_and_return_protocol_do_not_commit(self):
        transitions = [
            (lambda state, cmd: Accept({"count": 11}, None), ContractError, "invalid_counter"),
            (lambda state, cmd: Accept(state, 1.5), TransitionError, "transition_failed"),
            (lambda state, cmd: Accept({"count": object()}, None), TransitionError, "transition_failed"),
            (lambda state, cmd: None, ContractError, "invalid_transition_result"),
            (lambda state, cmd: {"accepted": True}, ContractError, "invalid_transition_result"),
        ]
        for transition, error_type, code in transitions:
            with self.subTest(code=code, transition=transition):
                owner = self.owner(self.make_model(transition))
                before = owner.export_state()
                with self.assertRaises(error_type) as caught:
                    owner.apply(self.command())
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(owner.export_state(), before)

    def test_validator_mutation_never_silently_changes_candidate(self):
        def mutating(state):
            validate_counter(state)
            if state["count"]:
                state["count"] = 0

        owner = self.owner(self.make_model(validator=mutating))
        before = owner.export_state()
        self.assert_code("validator_mutated_state", owner.apply, self.command())
        self.assertEqual(owner.export_state(), before)

        def invalid_mutation(state):
            if state["count"]:
                state["bad"] = object()

        owner = self.owner(self.make_model(validator=invalid_mutation))
        self.assert_code("validator_mutated_state", owner.apply, self.command())
        self.assertEqual(owner.revision, 0)

    def test_validator_failure_and_wrong_return_are_not_acceptances(self):
        failure = LookupError("missing definition")

        def broken(state):
            if state["count"]:
                raise failure

        owner = self.owner(self.make_model(validator=broken))
        before = owner.export_state()
        with self.assertRaises(TransitionError) as caught:
            owner.apply(self.command())
        self.assertEqual(caught.exception.code, "validator_failed")
        self.assertIs(caught.exception.__cause__, failure)
        self.assertEqual(owner.export_state(), before)

        def bad_return(state):
            return True if state["count"] else None

        owner = self.owner(self.make_model(validator=bad_return))
        self.assert_code("invalid_validator_result", owner.apply, self.command())
        self.assertEqual(owner.revision, 0)

    def test_validator_mutation_and_failure_preserve_original_cause(self):
        failure = RuntimeError("validator failed after modifying its copy")
        for value in (9, object()):
            def broken(state):
                if state["count"]:
                    state["count"] = value
                    raise failure

            owner = self.owner(self.make_model(validator=broken))
            before = owner.export_state()
            with self.subTest(value=value):
                error = self.assert_code("validator_mutated_state", owner.apply, self.command())
                self.assertIs(error.__cause__, failure)
                self.assertEqual(owner.export_state(), before)

    def test_reads_during_transition_and_validation_see_old_committed_state(self):
        observed = []
        owner = None

        def inspect_transition(state, command):
            state["count"] = 4
            observed.append((owner.query(), owner.revision, owner.receipt(command.id), owner.export_state()))
            return Accept(state, None)

        def inspect_validator(state):
            validate_counter(state)
            if owner is not None:
                observed.append((owner.query(), owner.revision, owner.receipt(ident("a")), owner.export_state()))

        owner = self.owner(self.make_model(inspect_transition, inspect_validator))
        before = owner.export_state()
        owner.apply(self.command())
        self.assertEqual(observed, [({"count": 0}, 0, None, before)] * 2)
        self.assertEqual((owner.query(), owner.revision), ({"count": 4}, 1))

    def test_reentrant_write_fails_without_losing_outer_guard(self):
        seen = []
        owner = None

        def transition(state, command):
            for name in ("nested1", "nested2"):
                try:
                    owner.apply(self.command(name))
                except ContractError as error:
                    seen.append(error.code)
            return Accept({"count": 1}, None)

        owner = self.owner(self.make_model(transition))
        owner.apply(self.command())
        self.assertEqual(seen, ["reentrant_write", "reentrant_write"])
        self.assertEqual(owner.revision, 1)
        self.assertIsNone(owner.receipt(ident("nested1")))
        self.assertIsNone(owner.receipt(ident("nested2")))

    def test_uncaught_reentrant_failure_rolls_back_and_releases_guard(self):
        owner = None

        def transition(state, command):
            state["count"] = 7
            owner.apply(command)

        owner = self.owner(self.make_model(transition))
        before = owner.export_state()
        for _ in range(2):
            with self.assertRaises(TransitionError) as caught:
                owner.apply(self.command())
            self.assertEqual(caught.exception.__cause__.code, "reentrant_write")
            self.assertEqual(owner.export_state(), before)

    def test_state_payload_result_rejection_and_exports_have_no_mutable_alias(self):
        initial = {"items": [1]}
        payload = {"items": [2]}
        candidate = {"items": [3]}
        result = {"items": [4]}
        decision = Accept(candidate, result)
        candidate["items"].append(99)
        result["items"].append(99)
        decision.state["items"].append(88)
        decision.result["items"].append(88)
        model = self.make_model(lambda state, command: decision, lambda state: None)
        owner = CommandOwner(ident("owner"), model, initial, self.initial_origin)
        command = self.command(payload=payload)
        initial["items"].append(99)
        payload["items"].append(99)
        owner.query()["items"].append(88)
        command.payload["items"].append(88)
        self.assertEqual(owner.query(), {"items": [1]})
        receipt = owner.apply(command)
        receipt.result["items"].append(77)
        exported = owner.export_state()
        exported["state"]["items"].append(77)
        exported["receipts"][0]["command"]["payload"]["items"].append(77)
        exported["model"]["capabilities"].clear()
        self.assertEqual(owner.query(), {"items": [3]})
        self.assertEqual(receipt.result, {"items": [4]})
        self.assertEqual(owner.receipt(command.id).command.payload, {"items": [2]})
        details = {"items": [5]}
        refusal = Reject("limited", details)
        details["items"].append(99)
        refusal.details["items"].append(88)
        self.assertEqual(refusal.details, {"items": [5]})

    def test_models_and_capabilities_are_immutable_definitions(self):
        capabilities = [Capability(ident("z"), 2, self.transition),
                        Capability(ident("a"), 1, self.transition)]
        model = OwnerModel(ident("model"), 1, capabilities, validate_counter)
        capabilities.clear()
        self.assertEqual([cap.id for cap in model.capabilities], [ident("a"), ident("z")])
        model.manifest()["capabilities"].clear()
        self.assertEqual(len(model.capabilities), 2)
        with self.assertRaises(FrozenInstanceError):
            model.version = 2
        with self.assertRaises(FrozenInstanceError):
            model.capabilities[0].version = 2

    def test_capability_versions_are_explicit_and_unambiguous(self):
        one = Capability(ident("add"), 1, self.transition)
        two = Capability(ident("add"), 2, lambda state, cmd: Accept({"count": 7}, "v2"))
        model = OwnerModel(ident("model"), 1, [two, one], validate_counter)
        owner = self.owner(model)
        receipt = owner.apply(self.command(capability_version=2))
        self.assertEqual((owner.query(), receipt.result), ({"count": 7}, "v2"))
        self.assert_code("duplicate_capability", OwnerModel, ident("model"), 1,
                         [one, one], validate_counter)

    def test_resume_preserves_results_repetition_and_future_behavior(self):
        owner = self.owner()
        first = self.command(payload=2)
        receipt = owner.apply(first)
        snapshot = codec.loads(codec.dumps(owner.export_state()))
        restored = CommandOwner.from_state(snapshot, self.model)
        calls = len(self.calls)
        self.assertEqual(restored.apply(first), receipt)
        self.assertEqual(len(self.calls), calls)
        snapshot["state"]["count"] = 9
        snapshot["receipts"].clear()
        self.assertEqual(restored.export_state(), owner.export_state())
        for name, revision, delta in (("b", 1, 4), ("refused", 2, 9), ("c", 2, -1)):
            command = self.command(name, revision, delta)
            self.assertEqual(owner.apply(command), restored.apply(command))
            self.assertEqual(owner.export_state(), restored.export_state())

    def test_resume_requires_exact_model_and_capability_manifest(self):
        owner = self.owner()
        owner.apply(self.command())
        snapshot = owner.export_state()
        alternatives = [
            OwnerModel(ident("other"), 1, self.model.capabilities, validate_counter),
            OwnerModel(self.model.id, 2, self.model.capabilities, validate_counter),
            OwnerModel(self.model.id, 1, [], validate_counter),
            OwnerModel(self.model.id, 1, [Capability(ident("add"), 2, self.transition)], validate_counter),
        ]
        for model in alternatives:
            with self.subTest(model=model):
                self.assert_code("model_mismatch", CommandOwner.from_state, snapshot, model)
        self.assertEqual(owner.export_state(), snapshot)

    def test_resume_checks_closed_shapes_identity_target_and_revision_chain(self):
        owner = self.owner()
        owner.apply(self.command("a"))
        owner.apply(self.command("b", 1))
        original = owner.export_state()

        def altered(path, value):
            state = codec.loads(codec.dumps(original))
            part = state
            for key in path[:-1]:
                part = part[key]
            part[path[-1]] = value
            return state

        invalid = [
            altered(["version"], True),
            altered(["version"], 2),
            altered(["unknown"], None),
            altered(["revision"], "1"),
            altered(["revision"], "02"),
            altered(["max_receipts"], "1"),
            altered(["state", "count"], 99),
            altered(["receipts", 1, "command", "id"], ident("a").to_wire()),
            altered(["receipts", 1, "command", "target"], ident("other").to_wire()),
            altered(["receipts", 1, "command", "capability"], ident("absent").to_wire()),
            altered(["receipts", 1, "command", "capability_version"], "2"),
            altered(["receipts", 1, "command", "expected_revision"], "0"),
            altered(["receipts", 1, "before_revision"], "0"),
            altered(["receipts", 1, "after_revision"], "3"),
            altered(["receipts", 1, "extra"], None),
            altered(["receipts", 1, "command", "extra"], None),
            altered(["receipts", 1, "result"], 1.5),
            altered(["model", "extra"], None),
            altered(["initial_origin", "kind"], "invented"),
        ]
        for index, snapshot in enumerate(invalid):
            with self.subTest(index=index), self.assertRaises(ContractError):
                CommandOwner.from_state(snapshot, self.model)
        reordered = codec.loads(codec.dumps(original))
        reordered["receipts"].reverse()
        self.assert_code("invalid_state", CommandOwner.from_state, reordered, self.model)
        self.assertEqual(owner.export_state(), original)

    def test_resume_validates_without_reexecuting_transitions(self):
        owner = self.owner()
        owner.apply(self.command())
        snapshot = owner.export_state()

        def must_not_run(state, command):
            self.fail("Restoration must not execute a transition")

        model = self.make_model(must_not_run)
        restored = CommandOwner.from_state(snapshot, model)
        self.assertEqual(restored.export_state(), snapshot)
        self.assertEqual(restored.apply(self.command()), owner.receipt(ident("a")))

    def test_snapshot_capacity_failure_preserves_accepted_history_and_retries(self):
        model = self.make_model(lambda state, cmd: Accept(state, cmd.payload))
        owner = self.owner(model)
        first = self.command(payload="small")
        receipt = owner.apply(first)
        before = owner.export_state()
        with patch.object(codec, "MAX_BYTES", 4096):
            self.assert_code("json_size", owner.apply, self.command("large", 1, "x" * 2500))
            self.assertEqual(owner.export_state(), before)
            self.assertEqual(owner.apply(first), receipt)
            self.assertEqual(CommandOwner.from_state(before, model).export_state(), before)
            # The failed request did not reserve its identity.
            owner.apply(self.command("large", 1, "fits"))
        self.assertEqual(owner.revision, 2)

    def test_constructor_checks_snapshot_envelope_not_only_domain_data(self):
        with patch.object(codec, "MAX_BYTES", 700):
            model = self.make_model(validator=lambda state: None)
            self.assert_code("json_size", CommandOwner, ident("owner"), model,
                             "x" * 600, self.initial_origin)

    def test_large_contract_integers_use_decimal_strings(self):
        large = 2**53 + 1
        command = self.command(revision=large, capability_version=large)
        wire = command.to_wire()
        self.assertEqual(wire["expected_revision"], str(large))
        self.assertEqual(wire["capability_version"], str(large))
        self.assertEqual(Command.from_wire(codec.loads(codec.dumps(wire))), command)
        receipt = AcceptedReceipt(command, large, large + 1, None)
        self.assertEqual(AcceptedReceipt.from_wire(codec.loads(codec.dumps(receipt.to_wire()))), receipt)
        last = self.command(revision=INT64_MAX - 1)
        self.assertEqual(AcceptedReceipt(last, INT64_MAX - 1, INT64_MAX, None).after_revision, INT64_MAX)
        self.assert_code("integer_range", AcceptedReceipt, self.command(revision=INT64_MAX),
                         INT64_MAX, INT64_MAX + 1, None)

    def test_wire_records_are_closed_and_integer_types_are_strict(self):
        values = [self.command(), Reject("limited", {"reason": "test"}),
                  AcceptedReceipt(self.command(), 0, 1, None)]
        for value in values:
            self.assertEqual(type(value).from_wire(value.to_wire()), value)
            for changed in ({"extra": None}, {"version": True}, {"version": "1"}):
                wire = {**value.to_wire(), **changed}
                with self.subTest(value=type(value).__name__, changed=changed), self.assertRaises(ContractError):
                    type(value).from_wire(wire)
        for field in ("expected_revision", "capability_version"):
            for value in (True, 1, "01", "+1", "-0"):
                wire = self.command().to_wire()
                wire[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ContractError):
                    Command.from_wire(wire)

    def test_constructor_bounds_do_not_coerce_or_accept_invalid_definitions(self):
        for value in (True, 1.0, -1, INT64_MAX + 1):
            with self.subTest(revision=value), self.assertRaises(ContractError):
                self.command(revision=value)
        for value in (0, -1, True, 1.0, MAX_RECEIPTS + 1):
            with self.subTest(max_receipts=value), self.assertRaises(ContractError):
                self.owner(max_receipts=value)
        self.assert_code("invalid_id", self.command, target="owner")
        self.assert_code("invalid_origin", self.command, origin=None)
        self.assert_code("invalid_transition", Capability, ident("cap"), 1, None)
        self.assert_code("invalid_validator", OwnerModel, ident("model"), 1, [], None)
        self.assert_code("invalid_capability", OwnerModel, ident("model"), 1, [None], validate_counter)
        self.assert_code("invalid_capabilities", OwnerModel, ident("model"), 1,
                         [self.model.capabilities[0]] * (MAX_CAPABILITIES + 1), validate_counter)
        self.assert_code("invalid_capabilities", OwnerModel, ident("model"), 1,
                         iter(self.model.capabilities), validate_counter)
        self.assert_code("invalid_rejection", Reject, "")
        self.assert_code("invalid_rejection", Reject, "Not a stable code")
        self.assert_code("invalid_receipt", AcceptedReceipt, self.command(), 0, 2, None)

    def test_an_unrelated_abstract_automaton_uses_the_same_owner_contract(self):
        def validator(state):
            if state not in ("idle", "ready"):
                raise ContractError("invalid_mode", "Test automaton requires a known mode")

        def toggle(state, command):
            return Accept("ready" if state == "idle" else "idle", None)

        capability = Capability(ident("toggle"), 1, toggle)
        model = OwnerModel(ident("automaton-model"), 1, [capability], validator)
        owner = CommandOwner(ident("owner"), model, "idle", self.initial_origin)
        command = self.command(capability=capability.id, payload=None)
        owner.apply(command)
        self.assertEqual(owner.query(), "ready")
        restored = CommandOwner.from_state(owner.export_state(), model)
        restored.apply(self.command("b", 1, None, capability=capability.id))
        self.assertEqual(restored.query(), "idle")


if __name__ == "__main__":
    unittest.main()
