"""Private immutable snapshot fragments with composable JSON budgets.

This module is an execution detail, not another public data format. Public
inputs still pass through ``codec`` and their owning contracts. A fragment
captures plain JSON data without retaining mutable aliases; existing fragments
can then be shared while a new snapshot wrapper is built.

Capture measures document limits without enforcing them prematurely. ``check``
uses exact aggregate contributions on the successful path. If any limit may
be exceeded, the original codec checks a fresh materialisation, preserving its
traversal order and diagnostic precedence when several limits are exceeded.
No old subtree is encoded or materialised on the successful check path.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Iterable

from . import codec
from .contracts import ContractError, JSON_SAFE_INT


def limits() -> tuple[int, int, int, int, int]:
    """Current codec budget profile, for invalidating private validation caches."""
    return (codec.MAX_BYTES, codec.MAX_DEPTH, codec.MAX_ITEMS,
            codec.MAX_STRING_BYTES, codec.MAX_NODES)


@dataclass(frozen=True, slots=True)
class Node:
    """Immutable internal value; construct through this module's factories.

    ``bytes`` counts canonical UTF-8 bytes, including punctuation and escapes.
    ``nodes`` includes object keys and each occurrence of a shared fragment.
    ``depth`` counts only containers, with a root container at depth one.
    The private data contains scalars or tuples of already immutable nodes.
    """

    _kind: str
    _data: object
    bytes: int
    nodes: int
    depth: int
    max_items: int
    max_string_bytes: int

    def check(self) -> None:
        """Check against the codec's current limits, preserving its errors."""
        if (self.bytes <= codec.MAX_BYTES
                and self.nodes <= codec.MAX_NODES
                and self.depth <= codec.MAX_DEPTH
                and self.max_items <= codec.MAX_ITEMS
                and self.max_string_bytes <= codec.MAX_STRING_BYTES):
            return
        # A fixed ordering of metric checks would change which error wins.
        # Materialisation keeps insertion order; codec.loads would instead
        # pre-check input bytes and canonical key order would lose this order.
        codec.dumps(self.to_plain())

    def to_plain(self) -> object:
        """Return a fresh JSON tree, retaining the original key order."""
        if self._kind == "scalar":
            return self._data
        result = [] if self._kind == "array" else {}
        pending = [(self, result)]
        while pending:
            node, output = pending.pop()
            children = (enumerate(node._data) if node._kind == "array"
                        else node._data)
            for key, child in children:
                if child._kind == "scalar":
                    value = child._data
                else:
                    value = [] if child._kind == "array" else {}
                    pending.append((child, value))
                if node._kind == "array":
                    output.append(value)
                else:
                    output[key] = value
        return result


def _string_size(value: str) -> tuple[int, int]:
    try:
        raw_size = len(value.encode("utf-8", errors="strict"))
    except UnicodeEncodeError as error:
        raise ContractError("invalid_unicode", "JSON string contains malformed Unicode") from error
    encoded_size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    return encoded_size, raw_size


def _scalar(value: object) -> Node:
    value_type = type(value)
    string_bytes = 0
    if value is None:
        size = 4
    elif value_type is bool:
        size = 4 if value else 5
    elif value_type is int:
        if not -JSON_SAFE_INT <= value <= JSON_SAFE_INT:
            raise ContractError("json_integer_range", "JSON integer exceeds the interoperable range")
        size = len(str(value))
    elif value_type is str:
        size, string_bytes = _string_size(value)
    elif value_type is float:
        raise ContractError("json_number", "Floating-point JSON values are not in the exact profile")
    else:
        raise ContractError("json_type", "Only plain JSON data types are accepted")
    return Node("scalar", value, size, 1, 0, 0, string_bytes)


def array_node(children: Iterable[Node]) -> Node:
    """Build an immutable array wrapper; sharing does not deduplicate counts."""
    entries = tuple(children)
    if any(type(child) is not Node for child in entries):
        raise ContractError("json_type", "Internal array fragments require exact Node values")
    return Node(
        "array", entries,
        2 + max(0, len(entries) - 1) + sum(child.bytes for child in entries),
        1 + sum(child.nodes for child in entries),
        1 + max((child.depth for child in entries), default=0),
        max(len(entries), max((child.max_items for child in entries), default=0)),
        max((child.max_string_bytes for child in entries), default=0),
    )


def object_node(pairs: Iterable[tuple[str, Node]]) -> Node:
    """Build an ordered object wrapper without checking document limits yet."""
    entries = tuple((key, child) for key, child in pairs)
    seen: set[str] = set()
    key_bytes = 0
    string_bytes = 0
    for key, child in entries:
        if type(key) is not str or type(child) is not Node:
            raise ContractError("json_type", "Internal object fragments require string keys and exact Nodes")
        if key in seen:
            raise ContractError("duplicate_key", "Duplicate internal snapshot key")
        seen.add(key)
        encoded, raw = _string_size(key)
        key_bytes += encoded
        string_bytes = max(string_bytes, raw, child.max_string_bytes)
    return Node(
        "object", entries,
        2 + max(0, len(entries) - 1) + len(entries) + key_bytes
        + sum(child.bytes for _, child in entries),
        1 + len(entries) + sum(child.nodes for _, child in entries),
        1 + max((child.depth for _, child in entries), default=0),
        max(len(entries), max((child.max_items for _, child in entries), default=0)),
        string_bytes,
    )


def freeze(value: object) -> Node:
    """Copy a plain JSON tree into immutable fragments, before a global check.

    Oversized but intrinsically valid subtrees can be measured and assembled;
    only the complete candidate's ``check`` enforces document budgets. Invalid
    JSON values and cycles never become fragments. On such malformed inputs,
    defer the final diagnostic to the codec on the original complete input so
    an earlier budget failure retains its documented priority.
    """
    ancestors: set[int] = set()

    def capture(item: object) -> Node:
        item_type = type(item)
        if item_type is not dict and item_type is not list:
            return _scalar(item)
        marker = id(item)
        if marker in ancestors:
            raise ContractError("json_cycle", "JSON data must not contain a cycle")
        ancestors.add(marker)
        try:
            if item_type is list:
                return array_node(capture(child) for child in item)
            entries = []
            for key, child in item.items():
                if type(key) is not str:
                    raise ContractError("json_type", "JSON object keys must be strings")
                entries.append((key, capture(child)))
            return object_node(entries)
        finally:
            ancestors.remove(marker)

    try:
        return capture(value)
    except (ContractError, RecursionError):
        # The complete input is still unchanged. The public codec remains the
        # authority for malformed data and for competing validation failures.
        codec.dumps(value)
        raise
