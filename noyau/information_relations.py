"""Optional, explicit relational interpretation of a received notice.

This module couples the C03b inbox to C03a's static relation values. It neither
transmits notices nor owns a separate relation state. The inbox owner publishes
its received notice, the proposed relation index and the effect result together.
Importing ``noyau.information`` or ``noyau.relations`` does not import this adapter.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from .commands import Accept, Reject
from .contracts import ContractError, StableId, checked_id, checked_int
from .information import Notice, ReceptionRule
from .relations import RelationIndex, RelationValue, ScalarScale
from .values import _exact_fraction, _fraction_to_wire


MODEL = "relation-delta/v1"


def relation_delta_rule(
    id: StableId,
    version: int,
    *,
    assertion_kind: StableId,
    context: StableId,
    link_id: StableId,
    scale: ScalarScale,
    delta: Fraction | int,
) -> ReceptionRule:
    """Build a rule adding an exact delta to one existing known dimension.

    ``assertion_kind`` and ``context`` select notices by their assertion fields.
    ``link_id`` selects the relation explicitly: sender, recipient and subject
    never infer its participants, direction or context. The supplied scale must
    equal the dimension's complete definition, including version and bounds.

    The rule accepts ``RelationIndex.to_wire()`` as its data. It refuses missing
    links, undeclared/unknown values, mismatched scales and out-of-range results.
    Nothing is created, initialised, clamped or reciprocated implicitly. A valid
    zero delta is an accepted unchanged effect. Content is not interpreted as a
    truth claim, a numeric increment, a permission or an instruction.

    Direct calls to ``receive`` are pure proposals, not idempotent publication.
    The inbox/command owner retains delivery identities and publishes results.
    Its JSON boundary reconstructs the source index; a changed index reuses the
    unchanged values only within that proposal and still rebuilds its indices.
    """
    checked_id(id, "rule.id")
    checked_int(version, "rule.version", 1)
    for name, value in (("assertion_kind", assertion_kind), ("context", context),
                        ("link_id", link_id)):
        checked_id(value, name)
    if type(scale) is not ScalarScale:
        raise ContractError("invalid_scale", "The delta rule requires an exact ScalarScale")
    delta = _exact_fraction(delta, "delta")
    parameters = {
        "operation": MODEL,
        "assertion_kind": assertion_kind.to_wire(),
        "context": context.to_wire(),
        "link_id": link_id.to_wire(),
        "scale": scale.to_wire(),
        "delta": _fraction_to_wire(delta),
    }

    def validate_data(data: object) -> None:
        RelationIndex.from_wire(data)

    def receive(data: object, notice: Notice) -> Accept | Reject:
        if type(notice) is not Notice:
            raise ContractError("invalid_notice", "The delta rule requires an exact Notice")
        index = RelationIndex.from_wire(data)
        trace = {
            "notice_id": notice.id.to_wire(),
            "assertion_id": notice.assertion.id.to_wire(),
            "received_at": notice.receive_at.to_wire(),
            "link_id": link_id.to_wire(),
            "dimension_id": scale.id.to_wire(),
        }
        if (notice.assertion.kind != assertion_kind
                or notice.assertion.context != context):
            return Reject("unmatched_notice", trace)
        link = index.get(link_id)
        if link is None:
            return Reject("missing_link", trace)
        dimension = link.dimension(scale.id)
        if dimension is None:
            return Reject("undeclared_dimension", trace)
        if dimension.scale != scale:
            return Reject("scale_mismatch", {
                **trace, "expected_scale": scale.to_wire(),
                "actual_scale": dimension.scale.to_wire(),
            })
        if dimension.value is None:
            return Reject("unknown_dimension", trace)
        before = dimension.value
        after = before + delta
        if not scale.minimum <= after <= scale.maximum:
            return Reject("value_out_of_range", trace)
        try:
            after = _exact_fraction(after, "result")
        except ContractError as error:
            if error.code != "integer_range":
                raise
            # An exact intermediate may be outside the portable 64-bit
            # rational profile even while inside the declared scalar bounds.
            return Reject("unrepresentable_value", trace)
        result = {
            "schema": "noyau.relation_delta_result",
            "version": 1,
            "operation": MODEL,
            "rule_id": id.to_wire(),
            "rule_version": str(version),
            **trace,
            "scale_version": str(scale.version),
            "delta": _fraction_to_wire(delta),
            "before": _fraction_to_wire(before),
            "after": _fraction_to_wire(after),
            "changed": after != before,
        }
        if after == before:
            return Accept(data, result)
        value = RelationValue(scale, after)
        updated_link = replace(link, dimensions=tuple(
            value if item.scale.id == scale.id else item for item in link.dimensions
        ))
        updated_index = RelationIndex(index.id, tuple(
            updated_link if item.id == link_id else item for item in index.links
        ), max_links=index.max_links)
        return Accept(updated_index.to_wire(), result)

    return ReceptionRule(id, version, receive, validate_data, parameters=parameters)
