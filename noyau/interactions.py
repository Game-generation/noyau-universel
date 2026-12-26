"""Whole-object interactions with explicit capabilities and prepared effects.

This is a configurable game convention, not a universal material law. The
default rule compares an effort with a resistance in one named game scale.
Moving an actor, displacing a target, replacing it and penetrating it are
distinct capabilities. A pure plan prepares all occupation changes together;
its source snapshot must still be current when the host commits it.

Only linear translations are admitted. Displacement coordinates participants
over the same normalized interval; it does not calculate an impact impulse.
Replacement substitutes explicitly supplied shapes before that interval.
Penetration keeps both objects and authorizes only the evaluated pairs for
this operation. No damage, stock, mass, absorption or containment is inferred.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import math
from types import MappingProxyType

from .occupancy import OccupancyIndex, Occupant
from .motion import MotionReport, sweep_parts, sweep_pair, sweep_translation, translate


MAX_TARGETS = 256
MAX_REPLACEMENTS = 256
MAX_PARAMETERS = 64
MAX_RULES = 64
DEFAULT_SCALE = "game-effort/v1"
DEFAULT_RULE = "threshold/v1"


def _name(value, label):
    if type(value) is not str:
        raise TypeError(f"{label} must be a string")
    if not value or len(value) > 128 or value.strip() != value or not value.isprintable():
        raise ValueError(f"{label} requires 1..128 printable characters without outer spaces")
    return value


def _number(value, label, *, nonnegative=False):
    if type(value) not in (int, float):
        raise TypeError(f"{label} must be an int or float, not a boolean or numeric string")
    try:
        result = float(value)
    except OverflowError:
        raise ValueError(f"{label} must be finite") from None
    if not math.isfinite(result) or (nonnegative and result < 0):
        raise ValueError(f"{label} must be {'nonnegative and ' if nonnegative else ''}finite")
    return result


def _delta(value):
    if type(value) not in (tuple, list) or len(value) != 3:
        raise TypeError("delta requires three finite coordinates")
    return tuple(_number(part, "delta") for part in value)


def _limit(value, label, maximum, minimum=0):
    if type(value) is not int:
        raise TypeError(f"{label} must be an integer")
    if not minimum <= value <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}")
    return value


def _mapping(value, label, maximum):
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{label} must be a mapping")
    if len(value) > maximum:
        raise ValueError(f"{label} exceeds its limit of {maximum}")
    result = dict(value)
    for key in result:
        _name(key, label + " key")
    return result


def _exists(index, identity):
    try:
        index.get(identity)
    except KeyError:
        return False
    return True


@dataclass(frozen=True, slots=True)
class Capability:
    """Whether a target accepts one effect and its declared game resistance."""

    enabled: bool = False
    resistance: float = 0.0
    rule: str = DEFAULT_RULE

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise TypeError("enabled must be a boolean")
        object.__setattr__(self, "resistance", _number(self.resistance, "resistance", nonnegative=True))
        _name(self.rule, "rule")


@dataclass(frozen=True, slots=True)
class InteractionProfile:
    """Actor permissions and target responses are independent, per object.

    Optional parameters are named finite numbers. Their units and meaning
    belong to the chosen rule; the default rule does not use them.
    """

    can_move: bool = True
    can_displace: bool = False
    can_replace: bool = False
    can_penetrate: bool = False
    displace: Capability = Capability()
    replace: Capability = Capability()
    penetrate: Capability = Capability()
    parameters: tuple[tuple[str, float], ...] = ()

    def __post_init__(self):
        for name in ("can_move", "can_displace", "can_replace", "can_penetrate"):
            if type(getattr(self, name)) is not bool:
                raise TypeError(f"{name} must be a boolean")
        for name in ("displace", "replace", "penetrate"):
            if type(getattr(self, name)) is not Capability:
                raise TypeError(f"{name} must be a Capability")
        if type(self.parameters) not in (tuple, list) or len(self.parameters) > MAX_PARAMETERS:
            raise ValueError(f"parameters require at most {MAX_PARAMETERS} named numbers")
        values = {}
        for pair in self.parameters:
            if type(pair) not in (tuple, list) or len(pair) != 2:
                raise TypeError("each parameter requires a name and a finite number")
            name, number = _name(pair[0], "parameter name"), _number(pair[1], "parameter value")
            if name in values:
                raise ValueError("duplicate parameter name")
            values[name] = number
        object.__setattr__(self, "parameters", tuple(sorted(values.items())))


DEFAULT_PROFILE = InteractionProfile()


@dataclass(frozen=True, slots=True)
class RuleContext:
    actor: Occupant
    target: Occupant
    actor_profile: InteractionProfile
    target_profile: InteractionProfile
    mode: str
    effort: float
    resistance: float
    delta: tuple[float, float, float]
    effort_scale: str


@dataclass(frozen=True, slots=True)
class RuleDecision:
    allowed: bool
    reason: str

    def __post_init__(self):
        if type(self.allowed) is not bool:
            raise TypeError("allowed must be a boolean")
        _name(self.reason, "rule decision reason")


def threshold_rule(context):
    """Default game convention, identical for all accepted object kinds."""
    if type(context) is not RuleContext:
        raise TypeError("context must be a RuleContext")
    allowed = context.effort >= context.resistance
    return RuleDecision(allowed, "threshold_met" if allowed else "insufficient_effort")


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    actor_id: str
    target_id: str
    mode: str
    rule: str
    effort: float
    resistance: float
    effort_scale: str
    allowed: bool
    reason: str


@dataclass(frozen=True, slots=True)
class InteractionChange:
    """A proposed representation change, with its originating target identity."""

    before: Occupant | None
    after: Occupant | None
    role: str
    source_id: str


@dataclass(frozen=True, slots=True, init=False, eq=False)
class InteractionPlan:
    source: InteractionWorld
    result: InteractionWorld | None
    accepted: bool
    reason: str
    motion: MotionReport | None
    evaluations: tuple[RuleEvaluation, ...]
    changes: tuple[InteractionChange, ...]
    pair_tests: int
    _seal: object = field(repr=False)


def _plan(source, *, result=None, reason, motion=None, evaluations=(), changes=(), pair_tests=0):
    plan = object.__new__(InteractionPlan)
    values = {"source": source, "result": result, "accepted": result is not None,
              "reason": reason, "motion": motion, "evaluations": tuple(evaluations),
              "changes": tuple(changes), "pair_tests": pair_tests, "_seal": source._seal}
    for name, value in values.items():
        object.__setattr__(plan, name, value)
    return plan


@dataclass(frozen=True, slots=True, init=False, eq=False)
class InteractionWorld:
    """Immutable owner of an occupation snapshot and object interaction profiles.

    A host replaces its current world with ``world.commit(plan)``. Plans are
    local prepared values, not an untrusted wire format or a disk transaction.
    Rule providers are trusted synchronous pure callables: this module never
    evaluates source text and cannot sandbox arbitrary Python closures.
    """

    index: OccupancyIndex
    profiles: Mapping[str, InteractionProfile]
    effort_scale: str
    revision: int
    _seal: object = field(repr=False)

    def __init__(self, index, profiles=None, *, effort_scale=DEFAULT_SCALE):
        if type(index) is not OccupancyIndex:
            raise TypeError("index must be an OccupancyIndex")
        effort_scale = _name(effort_scale, "effort scale")
        copied = _mapping(profiles, "profiles", index.max_items)
        for identity, profile in copied.items():
            index.get(identity)
            if type(profile) is not InteractionProfile:
                raise TypeError("profiles must contain InteractionProfile values")
        for name, value in {"index": index, "profiles": MappingProxyType(copied),
                            "effort_scale": effort_scale, "revision": 0, "_seal": object()}.items():
            object.__setattr__(self, name, value)

    def profile(self, identity):
        self.index.get(identity)
        return self.profiles.get(identity, DEFAULT_PROFILE)

    def _snapshot(self, index, profiles):
        if index is self.index and profiles == self.profiles:
            return self
        result = object.__new__(InteractionWorld)
        for name, value in {"index": index, "profiles": MappingProxyType(dict(profiles)),
                            "effort_scale": self.effort_scale, "revision": self.revision + 1,
                            "_seal": object()}.items():
            object.__setattr__(result, name, value)
        return result

    def with_profile(self, identity, profile):
        if type(profile) is not InteractionProfile:
            raise TypeError("profile must be an InteractionProfile")
        if self.profile(identity) == profile:
            return self
        profiles = dict(self.profiles)
        profiles[identity] = profile
        return self._snapshot(self.index, profiles)

    def with_occupant(self, occupant, profile=None):
        if profile is not None and type(profile) is not InteractionProfile:
            raise TypeError("profile must be an InteractionProfile")
        index = self.index.with_occupant(occupant)
        profiles = dict(self.profiles)
        if profile is not None:
            profiles[occupant.id] = profile
        return self._snapshot(index, profiles)

    def without(self, identity):
        index = self.index.without(identity)
        profiles = dict(self.profiles)
        profiles.pop(identity, None)
        return self._snapshot(index, profiles)

    def commit(self, plan):
        """Return the prepared next world only for this exact source snapshot."""
        if type(plan) is not InteractionPlan:
            raise TypeError("plan must be an InteractionPlan")
        if getattr(plan, "_seal", None) is not self._seal or getattr(plan, "source", None) is not self:
            raise ValueError("stale_plan: plan was not prepared from this world snapshot")
        if not plan.accepted or type(plan.result) is not InteractionWorld:
            raise ValueError("refused_plan: a refused interaction has no state to commit")
        return plan.result

    def prepare_translation(self, actor_id, delta, *, mode="block", effort=1.0,
                            effort_scale=None, replacements=None, replacement_profiles=None,
                            displacements=None, rules=None, max_pair_tests=None, max_targets=64):
        """Resolve one bounded linear operation without publishing any effect.

        ``replacements`` maps every encountered replacement target to a nonempty
        tuple of explicitly supplied occupants. Retaining that target's ID is
        permitted; any other replacement ID must be fresh. New identities get
        the restrictive default profile unless explicitly supplied.

        ``displacements`` optionally overrides encountered targets' translations;
        absent overrides use the actor's delta. All resulting paths are checked
        together, with one shared pair-test budget and no implicit cascade.
        """
        actor = self.index.get(actor_id)
        delta = _delta(delta)
        destination = translate(actor, delta)
        if mode not in ("block", "displace", "replace", "penetrate") or type(mode) is not str:
            raise ValueError("mode must be block, displace, replace or penetrate")
        effort = _number(effort, "effort", nonnegative=True)
        scale = self.effort_scale if effort_scale is None else _name(effort_scale, "effort scale")
        if scale != self.effort_scale:
            raise ValueError("effort scale mismatch: convert explicitly before requesting an interaction")
        budget = self.index.max_pair_tests if max_pair_tests is None else _limit(
            max_pair_tests, "max_pair_tests", self.index.max_pair_tests)
        target_limit = _limit(max_targets, "max_targets", MAX_TARGETS)
        supplied = _mapping(replacements, "replacements", MAX_TARGETS)
        profile_overrides = _mapping(replacement_profiles, "replacement_profiles", MAX_REPLACEMENTS)
        offsets = _mapping(displacements, "displacements", MAX_TARGETS)
        providers = _mapping(rules, "rules", MAX_RULES)
        if DEFAULT_RULE in providers:
            raise ValueError("threshold/v1 is reserved; use a distinct rule identity for a custom formula")
        if any(not callable(provider) for provider in providers.values()):
            raise TypeError("rules must contain callable providers")
        if supplied and mode != "replace" or profile_overrides and mode != "replace":
            raise ValueError("replacement data requires replace mode")
        if offsets and mode != "displace":
            raise ValueError("displacements require displace mode")
        for identity, offset in offsets.items():
            offsets[identity] = _delta(offset)
        replacement_count = 0
        for identity, items in supplied.items():
            if type(items) not in (tuple, list) or not items:
                raise ValueError("each replacement requires a nonempty tuple or list of Occupants")
            replacement_count += len(items)
            if replacement_count > MAX_REPLACEMENTS:
                raise ValueError("replacement occupant limit exceeded")
            if any(type(item) is not Occupant for item in items):
                raise TypeError("replacements must contain Occupant values")
            supplied[identity] = tuple(items)
        if any(type(profile) is not InteractionProfile for profile in profile_overrides.values()):
            raise TypeError("replacement_profiles must contain InteractionProfile values")

        actor_profile = self.profile(actor_id)
        if not actor_profile.can_move:
            return _plan(self, reason="movement_disabled")
        if mode != "block" and not getattr(actor_profile, "can_" + mode):
            return _plan(self, reason="actor_capability_disabled")

        motion = sweep_translation(self.index, actor_id, delta, max_pair_tests=budget)
        used = motion.pair_tests
        evaluations = []

        def refuse(reason):
            return _plan(self, reason=reason, motion=motion, evaluations=evaluations, pair_tests=used)

        if not motion.complete:
            return refuse(motion.reason)
        targets = tuple(contact.id for contact in motion.contacts)
        if len(targets) > target_limit:
            return refuse("target_limit")
        target_set = set(targets)
        if set(supplied) - target_set or set(offsets) - target_set:
            raise ValueError("effect data names a target not encountered by the actor")
        if mode == "block" and targets:
            return refuse("blocked_contact")
        if mode != "penetrate" and any(contact.initial_overlap for contact in motion.contacts):
            return refuse("initial_overlap")
        if mode == "replace" and set(supplied) != target_set:
            return refuse("replacement_required")

        for identity in targets:
            target_profile = self.profile(identity)
            capability = getattr(target_profile, mode)
            if not capability.enabled:
                return refuse("target_capability_disabled")
            provider = threshold_rule if capability.rule == DEFAULT_RULE else providers.get(capability.rule)
            if provider is None:
                return refuse("missing_rule")
            context = RuleContext(actor, self.index.get(identity), actor_profile, target_profile,
                                  mode, effort, capability.resistance, delta, scale)
            decision = provider(context)
            if type(decision) is not RuleDecision:
                raise TypeError("a rule must return a RuleDecision")
            evaluations.append(RuleEvaluation(actor_id, identity, mode, capability.rule, effort,
                                               capability.resistance, scale, decision.allowed, decision.reason))
            if not decision.allowed:
                return refuse("rule_rejected")

        movers = {actor_id: (actor, delta, destination)}
        replacement_by_id = {}
        origins = {}
        profiles = dict(self.profiles)
        removed = set()
        if mode == "displace":
            for identity in targets:
                current = self.index.get(identity)
                offset = offsets.get(identity, delta)
                movers[identity] = (current, offset, translate(current, offset))
        elif mode == "replace":
            for identity in targets:
                removed.add(identity)
                profiles.pop(identity, None)
                for item in supplied[identity]:
                    if item.frame != self.index.frame:
                        raise ValueError("replacement frame mismatch")
                    if item.id in replacement_by_id or item.id != identity and _exists(self.index, item.id):
                        return refuse("replacement_identity_conflict")
                    replacement_by_id[item.id] = item
                    origins[item.id] = identity
                    profiles[item.id] = (self.profile(identity) if item.id == identity else DEFAULT_PROFILE)
            if set(profile_overrides) - set(replacement_by_id):
                raise ValueError("replacement_profiles names an object not supplied as a replacement")
            profiles.update(profile_overrides)

        # A penetrating operation has already checked its whole path and every
        # encountered pair. No permission is promoted to a category/global rule.
        if targets and mode in ("displace", "replace"):
            stationary = self.index
            for identity in sorted(set(movers) | removed):
                stationary = stationary.without(identity)
            try:
                for identity in sorted(replacement_by_id):
                    stationary = stationary.with_occupant(replacement_by_id[identity])
            except ValueError as error:
                if "unknown_region" in str(error):
                    return refuse("unknown_region")
                if "capacity" in str(error):
                    return refuse("capacity_exceeded")
                raise

            for identity in sorted(replacement_by_id):
                item = replacement_by_id[identity]
                report = stationary.query(item.parts, frame=item.frame, exclude_id=identity,
                                          max_pair_tests=budget - used)
                used += report.pair_tests
                if not report.complete:
                    return refuse(report.reason)
                if report.ids:
                    return refuse("replacement_overlap")

            for identity in sorted(movers):
                current, offset, _ = movers[identity]
                report = sweep_parts(stationary, current.parts, offset, frame=current.frame,
                                     max_pair_tests=budget - used)
                used += report.pair_tests
                if not report.complete:
                    return refuse(report.reason)
                if report.contacts:
                    return refuse("secondary_contact")

            identities = sorted(movers)
            for ordinal, identity in enumerate(identities):
                first, first_delta, _ = movers[identity]
                for other in identities[ordinal + 1:]:
                    second, second_delta, _ = movers[other]
                    report = sweep_pair(first, first_delta, second, second_delta,
                                        tolerance=self.index.tolerance, max_pair_tests=budget - used)
                    used += report.pair_tests
                    if not report.complete:
                        return refuse("budget_exhausted")
                    if report.contact is not None:
                        return refuse("secondary_contact")

        upserts = {identity: after for identity, (before, _, after) in movers.items() if before != after}
        upserts.update(replacement_by_id)
        changes = []
        for identity in sorted(movers):
            before, _, after = movers[identity]
            if before != after:
                changes.append(InteractionChange(before, after,
                               "move" if identity == actor_id else "displace", identity))
        for identity in sorted(removed):
            if identity not in replacement_by_id:
                changes.append(InteractionChange(self.index.get(identity), None, "replace", identity))
        for identity in sorted(replacement_by_id):
            old = self.index.get(identity) if identity in removed else None
            changes.append(InteractionChange(old, replacement_by_id[identity], "replace", origins[identity]))

        candidate = self.index
        try:
            # Remove every changed record before adding any. This validates
            # final capacities, not a temporary mixture of old and new shapes.
            for identity in sorted(set(upserts) | removed):
                if _exists(candidate, identity):
                    candidate = candidate.without(identity)
            for identity in sorted(upserts):
                candidate = candidate.with_occupant(upserts[identity])
        except ValueError as error:
            if "unknown_region" in str(error):
                return refuse("unknown_region")
            if "capacity" in str(error):
                return refuse("capacity_exceeded")
            raise
        permitted_pairs = ({frozenset((actor_id, target)) for target in targets}
                           if mode == "penetrate" else set())
        # A continuous sweep uses the exact values represented by its input
        # floats. The stored endpoints are rounded floats, and C02c's overlap
        # arithmetic may classify a tolerance boundary differently. Validate
        # the actual published shapes as well, within the SAME total budget.
        for identity in sorted(upserts):
            item = candidate.get(identity)
            report = candidate.query(item.parts, frame=item.frame, exclude_id=identity,
                                     max_pair_tests=budget - used)
            used += report.pair_tests
            if not report.complete:
                return refuse(report.reason)
            if any(frozenset((identity, other)) not in permitted_pairs for other in report.ids):
                return refuse("final_overlap")
        result = self._snapshot(candidate, profiles)
        return _plan(self, result=result, reason="allowed", motion=motion,
                     evaluations=evaluations, changes=changes, pair_tests=used)
