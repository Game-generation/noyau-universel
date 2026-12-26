import unittest

from noyau import codec
from noyau.contracts import ContractError, JSON_SAFE_INT


class CodecTests(unittest.TestCase):
    def assert_code(self, code, function, *args):
        with self.assertRaises(ContractError) as caught:
            function(*args)
        self.assertEqual(caught.exception.code, code)

    def test_canonical_output_and_round_trip_without_input_mutation(self):
        source = {"z": [True, None, -5], "é": "é😀", "a": {"second": 2, "first": 1}}
        before = list(source)
        wire = codec.dumps(source)
        self.assertEqual(wire, '{"a":{"first":1,"second":2},"z":[true,null,-5],"é":"é😀"}')
        self.assertEqual(codec.loads(wire), source)
        self.assertEqual(list(source), before)
        self.assertEqual(codec.dumps(dict(reversed(list(source.items())))), wire)
        loaded = codec.loads(wire)
        loaded["z"].append("new")
        self.assertEqual(source["z"], [True, None, -5])

    def test_integer_limits_and_explicit_large_integer_strings(self):
        for value in (-JSON_SAFE_INT, JSON_SAFE_INT, 0):
            self.assertEqual(codec.loads(codec.dumps(value)), value)
        for value in (-JSON_SAFE_INT - 1, JSON_SAFE_INT + 1):
            self.assert_code("json_integer_range", codec.dumps, value)
            self.assert_code("json_integer_range", codec.loads, str(value))
        self.assert_code("json_integer_range", codec.loads, "9" * 5000)
        self.assertEqual(codec.loads(codec.dumps(str(2**63 - 1))), str(2**63 - 1))

    def test_floats_and_nonfinite_numbers_are_rejected(self):
        for value in (1.0, float("nan"), float("inf"), -float("inf")):
            self.assert_code("json_number", codec.dumps, value)
        for text in ("1.0", "1e0", "NaN", "Infinity", "-Infinity", "[0.5]"):
            self.assert_code("json_number", codec.loads, text)

    def test_duplicate_keys_including_escaped_spelling(self):
        for text in ('{"a":1,"a":2}', '{"x":{"a":1,"\\u0061":2}}'):
            self.assert_code("duplicate_key", codec.loads, text)

    def test_depth_checked_on_both_boundaries_and_string_syntax_ignored(self):
        valid = "[" * codec.MAX_DEPTH + "0" + "]" * codec.MAX_DEPTH
        self.assertEqual(codec.dumps(codec.loads(valid)), valid)
        excessive = "[" * 2000 + "0" + "]" * 2000
        self.assert_code("json_depth", codec.loads, excessive)
        tree = 0
        for _ in range(codec.MAX_DEPTH + 1):
            tree = [tree]
        self.assert_code("json_depth", codec.dumps, tree)
        text = '["[\\\"' + "[" * 100 + '"]'
        self.assertEqual(codec.loads(text)[0], '["' + "[" * 100)

    def test_unicode_is_validated_after_decoding_and_before_encoding(self):
        self.assertEqual(codec.loads('"\\ud83d\\ude00"'), "😀")
        for value in ("\ud800", "\udfff", "x\ud800y"):
            self.assert_code("invalid_unicode", codec.dumps, value)
            self.assert_code("invalid_unicode", codec.loads, '"' + value + '"')
        self.assert_code("invalid_unicode", codec.loads, '"\\ud800"')
        self.assert_code("invalid_unicode", codec.loads, '{"\\udfff":0}')

    def test_container_string_node_and_byte_limits(self):
        excessive_items = [None] * (codec.MAX_ITEMS + 1)
        self.assert_code("json_items", codec.dumps, excessive_items)
        self.assert_code("json_items", codec.loads, "[" + ",".join("0" for _ in excessive_items) + "]")
        accepted = "é" * (codec.MAX_STRING_BYTES // 2)
        self.assertEqual(codec.loads(codec.dumps(accepted)), accepted)
        excessive_string = accepted + "é"
        self.assert_code("json_string", codec.dumps, excessive_string)
        self.assert_code("json_string", codec.loads, '"' + excessive_string + '"')
        many_nodes = [[None] * codec.MAX_ITEMS for _ in range(4)]
        self.assert_code("json_nodes", codec.dumps, many_nodes)
        text = "[" + ",".join("[" + ",".join("null" for _ in sub) + "]" for sub in many_nodes) + "]"
        self.assert_code("json_nodes", codec.loads, text)
        self.assert_code("json_size", codec.loads, " " * (codec.MAX_BYTES + 1))
        self.assert_code("json_size", codec.dumps, ["x" * codec.MAX_STRING_BYTES] * 17)

    def test_encoded_escapes_count_toward_total_output_limit(self):
        # A small logical tree can grow sixfold when its control characters are encoded.
        string = "\x00" * codec.MAX_STRING_BYTES
        self.assert_code("json_size", codec.dumps, [string, string, string])

    def test_plain_data_only_and_cycles_rejected(self):
        class IntegerSubclass(int):
            pass

        for value in ((1, 2), {1: "value"}, object(), IntegerSubclass(1)):
            self.assert_code("json_type", codec.dumps, value)
        self.assert_code("json_type", codec.loads, b"null")
        cyclic = []
        cyclic.append(cyclic)
        self.assert_code("json_cycle", codec.dumps, cyclic)
        shared = [1]
        self.assertEqual(codec.loads(codec.dumps([shared, shared])), [[1], [1]])

    def test_malformed_documents_have_stable_diagnostics(self):
        for text in ("", "{", "[}", "null false", '"unterminated', "]", '{"a":1,}'):
            self.assert_code("invalid_json", codec.loads, text)


if __name__ == "__main__":
    unittest.main()
