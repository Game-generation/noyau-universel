"""Public C01e/C01d comparisons; the previous seven modules remain frozen.

Each side constructs its own exact Python types from the same portable inputs.
Observations include return values, diagnostics, canonical checkpoints and
failure atomicity. This is a regression oracle, not a proof of all histories.
"""

from contextlib import ExitStack
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch


REFERENCE = "tests.reference_c01d"
CANDIDATE = "noyau"


def portable(value):
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) in (list, tuple):
        return [portable(item) for item in value]
    if type(value) is dict:
        return {key: portable(item) for key, item in value.items()}
    if type(value).__name__ == "DeliveryOutcome":
        return {key: portable(getattr(value, key)) for key in (
            "command_id", "at", "result", "owner_revision", "acknowledged")}
    return portable(value.to_wire())


def captured(function):
    try:
        return ("ok", function())
    except Exception as error:
        cause = error.__cause__
        return ("error", type(error).__name__, getattr(error, "code", None), str(error),
                None if cause is None else (type(cause).__name__, getattr(cause, "code", None)))


class Engine:
    def __init__(self, prefix, **options):
        self.codec, self.c, self.t, self.d, self.k = (
            importlib.import_module(prefix + "." + name)
            for name in ("codec", "commands", "temporal", "delivery", "contracts"))
        self.clock = self.t.Clock(self.ident("clock"), self.ident("epoch"))
        self.model = self.c.OwnerModel(self.ident("model"), 1,
            (self.c.Capability(self.ident("change"), 1, self.transition),), self.validate)
        self.options = options
        self.flow = None

    def ident(self, value):
        return self.k.StableId("diff", value)

    def validate(self, state):
        if (type(state) is not dict or set(state) != {"value", "note"}
                or type(state["value"]) is not int or state["value"] < 0):
            raise self.k.ContractError("domain_state", "Expected a nonnegative counter and a note")

    def transition(self, state, command):
        payload = command.payload
        mode = payload.get("mode", "accept")
        if mode == "reject":
            return self.c.Reject("domain_refusal", payload.get("note"))
        if mode == "raise":
            state["value"] = 999
            raise RuntimeError("deterministic callback failure")
        if mode == "invalid":
            return self.c.Accept({"value": -1, "note": None}, None)
        state["value"] += payload.get("delta", 1)
        if state["value"] < 0:
            return self.c.Reject("negative", {"candidate": state["value"]})
        state["note"] = payload.get("note", state["note"])
        return self.c.Accept(state, {"value": state["value"], "echo": state["note"]})

    def create(self):
        queue = self.t.EventQueue(self.ident("queue"), self.clock,
            max_entries=self.options.get("max_entries", 64),
            instant_limit=self.options.get("instant_limit", 8))
        owner = self.c.CommandOwner(self.ident("owner"), self.model,
            {"value": 0, "note": None}, self.k.Origin("initial", self.ident("source"), self.ident("config")),
            max_receipts=self.options.get("max_receipts", 64))
        self.flow = self.d.ScheduledCommands(self.ident("flow"), queue, owner)

    def command(self, name, revision=0, payload=None):
        return self.c.Command(self.ident(name), self.ident("owner"), self.ident("change"),
            1, revision, {"delta": 1} if payload is None else payload,
            self.k.Origin("input", self.ident("source"), self.ident(name)))

    def operation(self, action, *args):
        if action == "schedule":
            name, tick, phase, revision, payload = args
            return self.flow.schedule(self.command(name, revision, payload), self.clock.instant(tick), phase)
        if action in ("process", "advance", "progress"):
            method = {"process": "process_next", "advance": "advance_to", "progress": "query_progress"}[action]
            target = None if not args or args[0] is None else self.clock.instant(args[0])
            return getattr(self.flow, method)(target)
        if action in ("cancel", "ack", "delivery"):
            method = {"cancel": "cancel", "ack": "acknowledge", "delivery": "query_delivery"}[action]
            return getattr(self.flow, method)(self.ident(args[0]))
        if action == "query":
            return self.flow.query_state()
        if action == "pending":
            return self.flow.pending_outcome()
        if action == "resume":
            snapshot = self.codec.loads(self.codec.dumps(self.flow.export_state()))
            self.flow = self.d.ScheduledCommands.from_state(snapshot, self.model)
            return self.flow.export_state()
        if action == "import":
            self.flow = self.d.ScheduledCommands.from_state(deepcopy(args[0]), self.model)
            return self.flow.export_state()
        raise AssertionError(action)

    def snapshot(self):
        return self.codec.dumps(self.flow.export_state())


class Pair:
    def __init__(self, test, profile=None, snapshot=None, **options):
        self.test, self.profile = test, profile or {}
        self.sides = [Engine(prefix, **options) for prefix in (REFERENCE, CANDIDATE)]
        observations = []
        for side in self.sides:
            with self.limits(side):
                observations.append(captured(side.create if snapshot is None else
                    lambda: side.operation("import", snapshot)))
        test.assertEqual(portable(observations[0]), portable(observations[1]))
        self.created = observations[0][0] == "ok"
        if self.created:
            self.compare_states()

    def limits(self, side, override=None):
        stack = ExitStack()
        for key, value in (self.profile if override is None else override).items():
            stack.enter_context(patch.object(side.codec, key, value))
        return stack

    def compare_states(self):
        self.test.assertEqual(self.sides[0].snapshot(), self.sides[1].snapshot())

    def step(self, action, *args, profile=None):
        observations = []
        for side in self.sides:
            before = side.snapshot()
            with self.limits(side, profile):
                observation = captured(lambda: side.operation(action, *args))
            # Inspect immutable results after restoring the codec profile, so
            # a later getter error is not confused with mutation failure.
            observations.append(portable(observation))
            if observation[0] == "error":
                self.test.assertEqual(side.snapshot(), before, (action, args, observation))
        self.test.assertEqual(observations[0], observations[1], (action, args, profile))
        self.compare_states()
        return observations[0]


def document_metrics(value):
    """Independent plain-tree accounting for exact boundary fixtures."""
    nodes = 0
    depth = 0
    items = 0
    string_bytes = 0
    stack = [(value, 0)]
    while stack:
        item, level = stack.pop()
        nodes += 1
        if type(item) is str:
            string_bytes = max(string_bytes, len(item.encode("utf-8")))
        elif type(item) in (dict, list):
            depth = max(depth, level + 1)
            items = max(items, len(item))
            children = list(item) + list(item.values()) if type(item) is dict else item
            stack.extend((child, level + 1) for child in children)
    return {"MAX_BYTES": len(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode("utf-8")),
            "MAX_NODES": nodes, "MAX_DEPTH": depth,
            "MAX_ITEMS": items, "MAX_STRING_BYTES": string_bytes}


def reserved(snapshot):
    value = deepcopy(snapshot)
    queue = value["queue"]
    for key in ("revision", "next_rank", "phase", "cursor_rank", "delivered_at_tick"):
        queue[key] = str(2**63 - 1)
    queue["now"]["ticks"] = str(2**63 - 1)
    for row in queue["records"]:
        row["status"] = "cancelled"
    return value


class DifferentialTests(unittest.TestCase):
    def test_reference_is_the_recorded_seven_file_snapshot(self):
        root = Path(__file__).parent / "reference_c01d"
        source = json.loads((root / "SOURCE.json").read_text())
        self.assertEqual(source["commit"], "639e2d6876c0185403ff593fb70b7eb85ec63223")
        self.assertEqual(len(source["files_sha256"]), 7)
        for name, digest in source["files_sha256"].items():
            with self.subTest(file=name):
                self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest)

    def test_phase_insertion_rejections_failures_and_checkpoint_cuts(self):
        trace = [
            ("schedule", "a", 5, 0, 0, {"delta": 2}),
            ("schedule", "b", 5, 2, 1, {"mode": "reject", "note": ["é", "水", "\\\"\n"]}),
            ("process", 100), ("process", 100), ("ack", "a"), ("ack", "a"),
            ("schedule", "c", 5, 1, 1, {"mode": "reject"}),
            ("process", 100), ("ack", "c"), ("process", 100), ("ack", "b"),
            ("schedule", "stale", 6, 0, 0, {"delta": 1}), ("progress", 100),
            ("process", 100), ("cancel", "stale"), ("cancel", "stale"),
            ("schedule", "error", 6, 0, 1, {"mode": "raise"}), ("process", 100),
            ("cancel", "error"),
            ("schedule", "invalid", 7, 0, 1, {"mode": "invalid"}), ("process", 100),
            ("cancel", "invalid"),
            ("schedule", "last", 8, 0, 1, {"delta": 3, "note": {"nested": [True, None, 2]}}),
            ("process", 100), ("ack", "last"), ("advance", 10**12), ("progress", None),
        ]
        for cuts in (False, True):
            pair = Pair(self)
            for index, operation in enumerate(trace):
                with self.subTest(cuts=cuts, step=index):
                    pair.step(*operation)
                    pair.step("query")
                    pair.step("progress", None)
                    if cuts:
                        pair.step("resume")

    def test_seeded_public_sequences(self):
        for seed in range(8):
            rng = random.Random(seed)
            pair = Pair(self, max_entries=14, max_receipts=9, instant_limit=3)
            names = []
            for step in range(48):
                state = pair.sides[0].flow.export_state()
                now = int(state["queue"]["now"]["ticks"])
                revision = int(state["owner"]["revision"])
                pending = state["pending_command_id"]
                kind = rng.randrange(9)
                if kind <= 2:
                    name = rng.choice(names) if names and kind == 2 else f"s{seed}-{step}"
                    names.append(name)
                    operation = ("schedule", name, max(0, now + rng.randrange(-1, 4)),
                        rng.randrange(3), max(0, revision + rng.choice((-1, 0, 0, 1))),
                        {"mode": rng.choice(("accept", "accept", "reject", "raise", "invalid")),
                         "delta": rng.choice((-2, 1, 2)), "note": ["é\\\"\n", step]})
                elif kind == 3:
                    operation = ("process", now + rng.randrange(4))
                elif kind == 4:
                    name = pending["value"] if pending else rng.choice(names or ["absent"])
                    operation = ("ack", name)
                elif kind == 5:
                    operation = ("cancel", rng.choice(names or ["absent"]))
                elif kind == 6:
                    operation = ("advance", now + rng.randrange(4))
                elif kind == 7:
                    operation = ("progress", now + rng.randrange(4))
                else:
                    operation = ("resume",)
                with self.subTest(seed=seed, step=step, action=operation[0]):
                    pair.step(*operation)

    def test_fixed_codec_profiles_preserve_admission_and_cancellation(self):
        profiles = [
            {"MAX_BYTES": 4096}, {"MAX_NODES": 512}, {"MAX_DEPTH": 9},
            {"MAX_ITEMS": 16}, {"MAX_STRING_BYTES": 64},
            {"MAX_BYTES": 4096, "MAX_NODES": 512},
            {"MAX_BYTES": 6000, "MAX_NODES": 1024, "MAX_DEPTH": 12,
             "MAX_ITEMS": 16, "MAX_STRING_BYTES": 64},
        ]
        for profile in profiles:
            with self.subTest(profile=profile):
                pair = Pair(self, profile)
                self.assertTrue(pair.created)
                names = []
                for index in range(12):
                    name = f"budget-{index}"
                    result = pair.step("schedule", name, 5, 0, 0,
                        {"delta": 1, "note": ["水\n\\", index]})
                    if result[0] == "error":
                        break
                    names.append(name)
                self.assertTrue(names)
                for name in names:
                    pair.step("cancel", name)
                pair.step("advance", 2**63 - 1)
                pair.step("resume")

    def test_exact_budget_boundaries_for_new_outcomes(self):
        for mode in ("accept", "reject"):
            probe = Pair(self)
            payload = {"mode": mode, "delta": 1, "note": {"data": ["é\n\\" * 24] * 15}}
            probe.step("schedule", "a", 5, 0, 0, payload)
            before = probe.sides[0].flow.export_state()
            probe.step("process", 5)
            after = probe.sides[0].flow.export_state()
            bounds = document_metrics(reserved(after))
            for limit, boundary in bounds.items():
                for delta in (-1, 0, 1):
                    profile = {limit: boundary + delta}
                    with self.subTest(mode=mode, limit=limit, delta=delta):
                        pair = Pair(self, profile, snapshot=before)
                        if pair.created:
                            result = pair.step("process", 5)
                            if result[0] == "ok":
                                pair.step("resume")
                                pair.step("ack", "a")
                            else:
                                pair.step("cancel", "a")
                            pair.step("advance", 2**63 - 1)

    def test_changed_profiles_restore_old_error_priority_and_noop_order(self):
        snapshots = []
        pair = Pair(self)
        pair.step("schedule", "a", 5, 0, 0, {"delta": 1, "note": "é" * 40})
        snapshots.append(pair.sides[0].flow.export_state())
        pair.step("process", 5)
        snapshots.append(pair.sides[0].flow.export_state())
        pair.step("ack", "a")
        pair.step("schedule", "b", 6, 0, 1, {"mode": "reject", "note": [1, 2]})
        snapshots.append(pair.sides[0].flow.export_state())
        pair.step("process", 6)
        snapshots.append(pair.sides[0].flow.export_state())
        profiles = [
            {"MAX_BYTES": 64}, {"MAX_BYTES": 2200}, {"MAX_NODES": 12},
            {"MAX_DEPTH": 3}, {"MAX_ITEMS": 4}, {"MAX_STRING_BYTES": 8},
            {"MAX_BYTES": 800, "MAX_NODES": 30},
            {"MAX_BYTES": 1200, "MAX_DEPTH": 4, "MAX_STRING_BYTES": 16},
            {"MAX_BYTES": 2_000_000},
        ]
        operations = [("progress", None), ("process", 6), ("ack", "a"),
            ("ack", "b"), ("cancel", "a"), ("cancel", "absent"), ("advance", 20),
            ("schedule", "new", 7, 0, 1, {"delta": 1}), ("resume",)]
        for state_index, snapshot in enumerate(snapshots):
            for profile in profiles:
                for operation in operations:
                    with self.subTest(state=state_index, profile=profile, action=operation[0]):
                        subject = Pair(self, snapshot=snapshot)
                        subject.step(*operation, profile=profile)

    def test_future_acknowledgement_budget_and_recovery(self):
        last = 2**63 - 1
        probe = Pair(self)
        probe.step("schedule", "far", last, last, 0, {"delta": 1})
        before = probe.sides[0].flow.export_state()
        probe.step("process", last)
        pending = probe.sides[0].flow.export_state()
        byte_limit = document_metrics(pending)["MAX_BYTES"]
        pair = Pair(self, snapshot=before)
        result = pair.step("process", last, profile={"MAX_BYTES": byte_limit})
        self.assertEqual(result[0:3], ["error", "ContractError", "json_size"])
        pair.step("import", pending, profile={"MAX_BYTES": byte_limit})
        pair.step("process", last)
        pair.step("resume")
        pair.step("ack", "far")
        pair.step("resume")

    def test_malformed_checkpoints_preserve_diagnostics_and_live_state(self):
        pair = Pair(self)
        for name, tick, revision, mode in (("a", 5, 0, "accept"), ("b", 6, 1, "reject")):
            pair.step("schedule", name, tick, 0, revision, {"mode": mode, "delta": 1})
            pair.step("process", tick)
            pair.step("ack", name)
        pair.step("schedule", "c", 8, 0, 1, {"delta": 1})
        original = pair.sides[0].flow.export_state()
        mutations = [
            (("version",), True), (("version",), 99), (("extra",), None),
            (("pending_command_id",), {"namespace": "diff", "value": "absent"}),
            (("queue", "revision"), "0"), (("queue", "records", 0, "status"), "pending"),
            (("owner", "revision"), "0"), (("owner", "receipts"), []),
            (("refusals",), []), (("refusals", 0, "owner_revision"), "0"),
            (("refusals", 0, "command_id", "value"), "absent"),
            (("queue", "records", 2, "item", "payload", "version"), True),
            (("queue", "records", 2, "item", "payload", "expected_revision"), "01"),
            (("queue", "records", 2, "item", "kind", "value"), "wrong-kind"),
            (("queue", "records", 2, "item", "target", "value"), "wrong-owner"),
            (("queue", "records", 2, "item", "origin", "cause", "value"), "wrong-origin"),
        ]
        corrupted = []
        for path, value in mutations:
            current = deepcopy(original)
            parent = current
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = value
            corrupted.append(current)
        # Conflicting malformed fields exercise the admission order, not only
        # the set of rejected inputs. In particular late invalid commands must
        # not overtake earlier cross-link diagnostics during cache rebuilding.
        for base in corrupted[:8]:
            current = deepcopy(base)
            current["queue"]["records"][2]["item"]["payload"]["version"] = True
            corrupted.append(current)
        duplicate = deepcopy(original)
        duplicate["refusals"].append(deepcopy(duplicate["refusals"][0]))
        corrupted.append(duplicate)
        for index, snapshot in enumerate(corrupted):
            with self.subTest(index=index):
                frozen = deepcopy(snapshot)
                result = pair.step("import", snapshot)
                self.assertEqual(result[0], "error")
                self.assertEqual(snapshot, frozen)


if __name__ == "__main__":
    unittest.main()
