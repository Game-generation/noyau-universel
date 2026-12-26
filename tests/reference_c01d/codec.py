"""Bounded JSON data interchange for the exact discrete profile.

Accepted values are exactly dict (string keys), list, str, int, bool and None.
JSON numbers are integers in [-2**53 + 1, 2**53 - 1]; larger contract integers
are represented by canonical decimal strings in their owning wire schema.
Floats, duplicate object keys, malformed Unicode and arbitrary objects fail.

``dumps`` sorts keys by Unicode code point, uses UTF-8 characters and emits no
optional whitespace. This is the project's canonical JSON profile, not a claim
of conformance to a separate canonicalisation standard. Text is not normalised.
The limits below apply to reading and writing. Container depth counts the root
container as one; the node count includes object keys and repeated occurrences.
"""

from __future__ import annotations

import json

from .contracts import ContractError, JSON_SAFE_INT


MAX_BYTES = 1_048_576
MAX_DEPTH = 32
MAX_ITEMS = 16_384
MAX_STRING_BYTES = 65_536
MAX_NODES = 65_536


def _unicode_bytes(value: str, name: str) -> bytes:
    try:
        return value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ContractError("invalid_unicode", f"{name} contains malformed Unicode") from exc


def _validate(value: object) -> None:
    """Bound the data and its encoded size before serialising a whole tree."""
    wire_bytes = 0
    nodes = 0
    ancestors: set[int] = set()

    def reserve_bytes(count: int) -> None:
        nonlocal wire_bytes
        wire_bytes += count
        if wire_bytes > MAX_BYTES:
            raise ContractError("json_size", f"JSON exceeds {MAX_BYTES} encoded bytes")

    def visit(item: object, depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > MAX_NODES:
            raise ContractError("json_nodes", f"JSON exceeds {MAX_NODES} data nodes")
        item_type = type(item)
        if item is None:
            reserve_bytes(4)
        elif item_type is bool:
            reserve_bytes(4 if item else 5)
        elif item_type is int:
            if not -JSON_SAFE_INT <= item <= JSON_SAFE_INT:
                raise ContractError("json_integer_range", "JSON integer exceeds the interoperable range")
            reserve_bytes(len(str(item)))
        elif item_type is str:
            if len(item) > MAX_STRING_BYTES:
                raise ContractError("json_string", "JSON string exceeds the byte limit")
            encoded = _unicode_bytes(item, "JSON string")
            if len(encoded) > MAX_STRING_BYTES:
                raise ContractError("json_string", "JSON string exceeds the byte limit")
            # At most six bytes per already-bounded input byte, including escapes.
            reserve_bytes(len(json.dumps(item, ensure_ascii=False).encode("utf-8")))
        elif item_type is float:
            raise ContractError("json_number", "Floating-point JSON values are not in the exact profile")
        elif item_type is list or item_type is dict:
            if depth >= MAX_DEPTH:
                raise ContractError("json_depth", f"Container depth exceeds {MAX_DEPTH}")
            if len(item) > MAX_ITEMS:
                raise ContractError("json_items", f"A container exceeds {MAX_ITEMS} entries")
            marker = id(item)
            if marker in ancestors:
                raise ContractError("json_cycle", "JSON data must not contain a cycle")
            ancestors.add(marker)
            try:
                reserve_bytes(2 + max(0, len(item) - 1))
                if item_type is dict:
                    reserve_bytes(len(item))  # Colons separating keys and values.
                    for key, child in item.items():
                        if type(key) is not str:
                            raise ContractError("json_type", "JSON object keys must be strings")
                        visit(key, depth + 1)
                        visit(child, depth + 1)
                else:
                    for child in item:
                        visit(child, depth + 1)
            finally:
                ancestors.remove(marker)
        else:
            raise ContractError("json_type", "Only plain JSON data types are accepted")

    visit(value, 0)


def dumps(value: object) -> str:
    """Return canonical JSON after validation, without mutating the input."""
    _validate(value)
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _prescan_depth(text: str) -> None:
    """Bound nesting before calling the standard parser; syntax stays its job."""
    depth = 0
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
        elif character in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise ContractError("json_depth", f"Container depth exceeds {MAX_DEPTH}")
        elif character in "]}":
            if depth == 0:
                raise ContractError("invalid_json", "Unmatched JSON container ending")
            depth -= 1


def _parse_integer(text: str) -> int:
    if len(text) > 17:
        raise ContractError("json_integer_range", "JSON integer exceeds the interoperable range")
    result = int(text)
    if not -JSON_SAFE_INT <= result <= JSON_SAFE_INT:
        raise ContractError("json_integer_range", "JSON integer exceeds the interoperable range")
    return result


def _reject_number(text: str) -> None:
    raise ContractError("json_number", "Only finite integer JSON numbers are accepted")


def _object_from_pairs(pairs: list[tuple[str, object]]) -> dict:
    if len(pairs) > MAX_ITEMS:
        raise ContractError("json_items", f"An object exceeds {MAX_ITEMS} entries")
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("duplicate_key", "Duplicate JSON object key")
        result[key] = value
    return result


def loads(text: str) -> object:
    """Parse one bounded JSON document with stable contract diagnostics.

    Input byte length and container nesting are checked before ``json.loads``.
    No object hooks supplied by the caller or Python-specific tags are used.
    """
    if type(text) is not str:
        raise ContractError("json_type", "JSON input must be a text string")
    if len(text) > MAX_BYTES or len(_unicode_bytes(text, "JSON input")) > MAX_BYTES:
        raise ContractError("json_size", f"JSON exceeds {MAX_BYTES} input bytes")
    _prescan_depth(text)
    try:
        result = json.loads(
            text,
            parse_int=_parse_integer,
            parse_float=_reject_number,
            parse_constant=_reject_number,
            object_pairs_hook=_object_from_pairs,
        )
    except json.JSONDecodeError as exc:
        raise ContractError("invalid_json", "Malformed JSON document") from exc
    _validate(result)
    return result
