"""Differential checks of private fragment budgets against the public codec."""

from dataclasses import FrozenInstanceError
import random
import unittest
from unittest.mock import patch

from noyau import codec
from noyau._wire import Node, array_node, freeze, limits, object_node
from noyau.contracts import ContractError, JSON_SAFE_INT


def diagnostic(action):
    try:
        action()
    except ContractError as error:
        return error.code
    return "ok"


class WireBudgetTests(unittest.TestCase):
    def assert_matches(self, value, node=None):
        expected = diagnostic(lambda: codec.dumps(value))
        actual = diagnostic(lambda: (freeze(value) if node is None else node).check())
        self.assertEqual(actual, expected)
        return actual

    def test_exact_metrics_include_keys_punctuation_and_container_depth(self):
        cases = (
            (None, (4, 1, 0, 0, 0)),
            (True, (4, 1, 0, 0, 0)),
            (False, (5, 1, 0, 0, 0)),
            (-17, (3, 1, 0, 0, 0)),
            ("\0", (8, 1, 0, 0, 1)),
            ("💧", (6, 1, 0, 0, 4)),
            ([], (2, 1, 1, 0, 0)),
            ({}, (2, 1, 1, 0, 0)),
            ({"é": "x"}, (10, 3, 1, 1, 2)),
            ([[1], [1]], (9, 5, 2, 2, 0)),
        )
        for value, expected in cases:
            with self.subTest(value=value):
                node = freeze(value)
                self.assertEqual((node.bytes, node.nodes, node.depth,
                                  node.max_items, node.max_string_bytes), expected)
                self.assertEqual(node.bytes, len(codec.dumps(value).encode("utf-8")))
                self.assertEqual(node.to_plain(), value)
                node.check()

    def test_freeze_isolates_nested_inputs_and_each_materialisation(self):
        value = {"z": [1, {"é": [False]}], "a": []}
        node = freeze(value)
        expected = {"z": [1, {"é": [False]}], "a": []}
        value["z"][1]["é"].append(True)
        value["a"].append(2)
        value["extra"] = 3
        first = node.to_plain()
        self.assertEqual(first, expected)
        self.assertEqual(list(first), ["z", "a"])
        first["z"][1]["é"].clear()
        first.clear()
        self.assertEqual(node.to_plain(), expected)
        with self.assertRaises(FrozenInstanceError):
            node.bytes = 0

    def test_wrappers_copy_pair_sequences_and_share_only_immutable_children(self):
        child = freeze([1])
        pairs = [["z", child], ["a", child]]
        node = object_node(pairs)
        pairs[0][0] = "changed"
        pairs.clear()
        self.assertEqual(node.to_plain(), {"z": [1], "a": [1]})
        self.assertEqual(list(node.to_plain()), ["z", "a"])
        materialised = node.to_plain()
        materialised["z"].append(2)
        self.assertEqual(materialised["a"], [1])
        self.assertEqual(node.to_plain()["z"], [1])
        array = array_node((child, child))
        self.assertEqual(array.nodes, 5)  # Occurrences, not unique objects.
        with patch.object(codec, "MAX_NODES", 4):
            self.assertEqual(self.assert_matches([[1], [1]], array), "json_nodes")
        with patch.object(codec, "MAX_NODES", 5):
            array.check()

    def test_successful_check_neither_encodes_nor_materialises_old_subtrees(self):
        old = freeze({"result": ["é", 42, False]})
        root = object_node((("old", array_node([old] * 100)), ("revision", freeze("101"))))
        with (patch.object(Node, "to_plain", side_effect=AssertionError("No materialisation")),
              patch.object(codec, "dumps", side_effect=AssertionError("No encoding")),
              patch.object(codec, "loads", side_effect=AssertionError("No parsing"))):
            root.check()

    def test_each_budget_accepts_its_exact_boundary_and_rejects_below_it(self):
        value = {"z": ["é\n\"\\", 1, {"inside": False}], "a": None}
        node = freeze(value)
        limits = {
            "MAX_BYTES": node.bytes,
            "MAX_NODES": node.nodes,
            "MAX_DEPTH": node.depth,
            "MAX_ITEMS": node.max_items,
            "MAX_STRING_BYTES": node.max_string_bytes,
        }
        for name, boundary in limits.items():
            for difference in (-1, 0, 1):
                with self.subTest(limit=name, difference=difference):
                    with patch.object(codec, name, boundary + difference):
                        code = self.assert_matches(value, node)
                        self.assertEqual(code == "ok", difference >= 0)

    def test_capture_does_not_apply_a_subtree_budget_before_assembly(self):
        with patch.multiple(codec, MAX_STRING_BYTES=3, MAX_DEPTH=1):
            # Both children can be captured. The complete candidate's order
            # must select the error, not the order of factory calls below.
            long_string = freeze("lengthy")
            deep = array_node([array_node([])])
            root = object_node((("z", deep), ("a", long_string)))
            self.assertEqual(diagnostic(root.check), "json_depth")
            reverse = object_node((("a", long_string), ("z", deep)))
            self.assertEqual(diagnostic(reverse.check), "json_string")

    def test_competing_limits_keep_original_key_order_in_fallback(self):
        first = {"z": [[]], "a": "long"}
        second = {"a": "long", "z": [[]]}
        left, right = freeze(first), freeze(second)
        self.assertEqual(codec.dumps(first), codec.dumps(second))
        self.assertEqual((left.bytes, left.nodes, left.depth),
                         (right.bytes, right.nodes, right.depth))
        with patch.multiple(codec, MAX_DEPTH=1, MAX_STRING_BYTES=2):
            self.assertEqual(self.assert_matches(first, left), "json_depth")
            self.assertEqual(self.assert_matches(second, right), "json_string")
        self.assertEqual(list(left.to_plain()), ["z", "a"])
        self.assertEqual(list(right.to_plain()), ["a", "z"])

    def test_utf8_string_budget_differs_from_escaped_document_budget(self):
        value = "\0\n\"\\é💧"
        node = freeze(value)
        self.assertEqual(node.max_string_bytes, len(value.encode("utf-8")))
        self.assertEqual(node.bytes, len(codec.dumps(value).encode("utf-8")))
        self.assertGreater(node.bytes, node.max_string_bytes)
        with patch.object(codec, "MAX_STRING_BYTES", node.max_string_bytes):
            node.check()
        with patch.object(codec, "MAX_BYTES", node.bytes - 1):
            self.assertEqual(self.assert_matches(value, node), "json_size")
        with patch.object(codec, "MAX_STRING_BYTES", node.max_string_bytes - 1):
            self.assertEqual(self.assert_matches(value, node), "json_string")

    def test_budget_changes_are_read_at_check_time(self):
        value = {"a": [1, 2, 3]}
        node = freeze(value)
        with patch.object(codec, "MAX_NODES", node.nodes - 1):
            self.assertEqual(limits(), (codec.MAX_BYTES, codec.MAX_DEPTH,
                                       codec.MAX_ITEMS, codec.MAX_STRING_BYTES,
                                       node.nodes - 1))
            self.assertEqual(self.assert_matches(value, node), "json_nodes")
        with patch.object(codec, "MAX_NODES", node.nodes):
            node.check()
        node.check()

    def test_default_depth_and_string_limits(self):
        value = None
        for _ in range(codec.MAX_DEPTH):
            value = [value]
        node = freeze(value)
        node.check()
        self.assertEqual(diagnostic(array_node([node]).check), "json_depth")
        exact = "💧" * (codec.MAX_STRING_BYTES // 4)
        self.assert_matches(exact)
        self.assertEqual(self.assert_matches(exact + "a"), "json_string")
        # Escaped text can use more wire bytes while respecting raw UTF-8 size.
        escaped = "\n" * codec.MAX_STRING_BYTES
        self.assertEqual(self.assert_matches(escaped), "ok")

    def test_default_item_and_node_limits_count_every_repeated_occurrence(self):
        atom = freeze(0)
        items = array_node([atom] * codec.MAX_ITEMS)
        items.check()
        self.assertEqual(diagnostic(array_node([atom] * (codec.MAX_ITEMS + 1)).check), "json_items")
        piece = array_node([atom] * (codec.MAX_ITEMS - 1))
        last = array_node([atom] * (codec.MAX_ITEMS - 2))
        exact = array_node([piece, piece, piece, last])
        self.assertEqual(exact.nodes, codec.MAX_NODES)
        exact.check()
        exceeded = array_node([piece] * 4)
        self.assertEqual(exceeded.nodes, codec.MAX_NODES + 1)
        self.assertEqual(diagnostic(exceeded.check), "json_nodes")

    def test_default_document_budget_uses_exact_aggregate_bytes(self):
        chunk = freeze("x" * codec.MAX_STRING_BYTES)
        value = array_node([chunk] * 16)
        self.assertGreater(value.bytes, codec.MAX_BYTES)
        self.assertLess(value.nodes, codec.MAX_NODES)
        self.assertEqual(diagnostic(value.check), "json_size")

    def test_invalid_plain_values_cannot_become_accepted_fragments(self):
        class Integer(int):
            pass

        class Text(str):
            pass

        values = (1.0, float("nan"), float("inf"), JSON_SAFE_INT + 1,
                  -(JSON_SAFE_INT + 1), Integer(1), Text("x"), (1,), object(),
                  {1: "value"}, {Text("x"): "value"}, "\ud800", {"x": "\udfff"})
        for index, value in enumerate(values):
            with self.subTest(case=index):
                self.assertNotEqual(self.assert_matches(value), "ok")
        with patch.object(codec, "MAX_STRING_BYTES", 2):
            self.assertEqual(self.assert_matches("long\ud800"), "json_string")

    def test_cycles_and_excessive_depth_keep_codec_diagnostics(self):
        direct = []
        direct.append(direct)
        indirect = {"child": []}
        indirect["child"].append(indirect)
        for value in (direct, indirect):
            self.assertEqual(self.assert_matches(value), "json_cycle")
        with patch.object(codec, "MAX_DEPTH", 1):
            self.assertEqual(self.assert_matches(indirect), "json_depth")
        deep = None
        for _ in range(1500):
            deep = [deep]
        self.assertEqual(self.assert_matches(deep), "json_depth")
        fragment = freeze(None)
        for _ in range(1500):
            fragment = array_node((fragment,))
        # A wrapper chain can be deeper than Python's call stack. The fallback
        # must still report the codec's shallow depth bound, not RecursionError.
        self.assertEqual(diagnostic(fragment.check), "json_depth")

    def test_invalid_wrapper_children_and_duplicate_keys_are_explicit(self):
        self.assertEqual(diagnostic(lambda: array_node([1])), "json_type")
        self.assertEqual(diagnostic(lambda: object_node([(1, freeze(1))])), "json_type")
        self.assertEqual(diagnostic(lambda: object_node([("a", 1)])), "json_type")
        self.assertEqual(diagnostic(lambda: object_node([("a", freeze(1)), ("a", freeze(2))])),
                         "duplicate_key")

    def test_deterministic_small_trees_match_all_combined_budget_decisions(self):
        rng = random.Random(0xC01E)
        atoms = [None, False, True, 0, -31, JSON_SAFE_INT, "", "é", "💧\n", '"\\\0']

        def tree(depth):
            kind = rng.randrange(3) if depth else 0
            if kind == 0:
                return rng.choice(atoms)
            if kind == 1:
                return [tree(depth - 1) for _ in range(rng.randrange(5))]
            keys = rng.sample(["z", "a", "é", "x\n", "💧"], rng.randrange(5))
            return {key: tree(depth - 1) for key in keys}

        for index in range(120):
            value = tree(4)
            node = freeze(value)
            self.assertEqual(node.bytes, len(codec.dumps(value).encode("utf-8")))
            for profile in range(3):
                limits = {
                    "MAX_BYTES": rng.choice([0, 5, 20, 100, 1000]),
                    "MAX_NODES": rng.choice([1, 5, 12, 100]),
                    "MAX_DEPTH": rng.choice([0, 1, 3, 8]),
                    "MAX_ITEMS": rng.choice([0, 1, 3, 8]),
                    "MAX_STRING_BYTES": rng.choice([0, 1, 3, 8]),
                }
                with self.subTest(tree=index, profile=profile, limits=limits):
                    with patch.multiple(codec, **limits):
                        self.assert_matches(value, node)


if __name__ == "__main__":
    unittest.main()
