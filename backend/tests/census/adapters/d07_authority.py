"""Reviewed endpoint policy plus an implementation-check profiler (D07).

The role census needs the action each HANDLER enforces, not one inferred from a
path or asked of can() by the test. While the admitted Space Manager control runs,
this records every authority question the view asks about that actor from
check_permissions onward (authentication and the surface gate stay outside):

* rbac.can(actor, action, space)               -> clause ALL {action}
* rbac.makerspaces_for_action(actor, action)   -> FILTER {action}: a scope that
  narrows rows (scope_by_action & co.); grouped under makerspaces_for_actions(...)
  it is one FILTER over any of those actions; under scope_by_visibility_or_action
  it only widens local visibility and is not recorded (its can() is the gate)
* rbac.is_space_manager_identity(actor, space) -> clause IDENTITY
* rbac.effective_actions(actor, space)         -> a set recording `in` (ALL),
  `&` (ANY), truthiness (STANDING); anything else (iteration, subset) is opaque.

Expected clauses come exclusively from REVIEWED_POLICY below, never the log.
The log verifies the handler still implements that independent policy. Missing
classifications remain named gaps, including standing-only/empty profiles.
"""
import sys
from contextlib import contextmanager

from tests.census.adapters import d07_kinds_r7 as kinds_r7  # round 7: standing_only / settings_authority / subject_dependent / self
from tests.census.adapters import d07_kinds_r13 as kinds_r13  # round 13: any_except (handout / machine-only exclusions)
from tests.census.adapters import d07_kinds_r14c as kinds_r14c  # round 14 lane C: delegated_machine, refusal_code
from tests.census.adapters import d07_kinds_r14d as kinds_r14d  # round 14 lane D: owned (personal subjects)
from tests.census.adapters import d07_kinds_r14b as kinds_r14b  # round 14 lane B: gated_reach (required action, then reach)
from tests.census.adapters import d07_kinds_r14a as kinds_r14a  # round 14 lane A: area_object (payments, procurement)
from tests.census.adapters import d07_kinds_r14e as kinds_r14e  # round 14 lane E: requester_only (card jobs)
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

ALL, ANY, IDENTITY, STANDING, FILTER = "all", "any", "identity", "standing", "filter"
ADMITTED, FILTERED, REFUSED = "admitted", "filtered", "refused"
HIDDEN = "hidden"  # decided 404 (round 6, decision 717): standing without the action is answered 404 by INVARIANTS

# Exact callback + verb, reviewed against the fixed role action matrix and
# INVARIANTS: Inventory Manager owns hardware, no other role implicitly does.
# New operations NEVER inherit an expectation from what their handler called.
REVIEWED_POLICY = {
    ("apps.admin_api.views_inventory_products.InventoryListCreateView", "GET"): ((ALL, ("view_inventory",)),),
    ("apps.admin_api.views_inventory_products.InventoryListCreateView", "POST"): ((ALL, ("edit_inventory",)),),
    ("apps.admin_api.views_inventory_products.InventoryDetailView", "GET"): ((FILTER, ("view_inventory",)),),
    ("apps.admin_api.views_inventory_products.InventoryDetailView", "PATCH"): ((FILTER, ("edit_inventory",)),),
    ("apps.admin_api.views_assets.InventoryAssetDetailView", "PATCH"): ((ALL, ("edit_inventory",)),),
}
from tests.census.role_contracts_census_D07 import ADDITIONAL_POLICY
assert not REVIEWED_POLICY.keys() & ADDITIONAL_POLICY.keys(), "Duplicate reviewed policy"
REVIEWED_POLICY.update(ADDITIONAL_POLICY)
from tests.census.adapters.d07_derived_policy import DERIVED_POLICY  # noqa: E402  (source-derived, round 5)
assert not REVIEWED_POLICY.keys() & DERIVED_POLICY.keys(), "A derived contract shadows a hand-reviewed one: " + repr(sorted(REVIEWED_POLICY.keys() & DERIVED_POLICY.keys()))


def route_key(op):
    """(callback path, verb, url name): a view mounted under several names may carry one contract per name (round 13)."""
    return (op.cls.__module__ + "." + op.cls.__qualname__, op.method, op.bare_name) if op.cls else None


def has_policy(key, op=None):
    """Hand-reviewed, per-route or source-derived contract for (callback path, verb) (a route key also needs `op`)."""
    from tests.census.role_contracts_r13_census_D07 import ROUTE_POLICY
    return key in REVIEWED_POLICY or key in DERIVED_POLICY or (op is not None and route_key(op) in ROUTE_POLICY)


def policy_for(op):
    from tests.census.role_contracts_r13_census_D07 import ROUTE_POLICY
    key = (op.cls.__module__ + "." + op.cls.__qualname__, op.method)
    if not has_policy(key, op):
        raise UnsupportedAdapter(f"D07_UNCLASSIFIED_ROLE_POLICY: {op.key}")
    if route_key(op) in ROUTE_POLICY:  # a per-route row wins over the class row; both are never present (merger guard)
        rows = ROUTE_POLICY[route_key(op)]
    else:
        rows = REVIEWED_POLICY[key] if key in REVIEWED_POLICY else DERIVED_POLICY[key]
    return frozenset((kind, frozenset(actions)) for kind, actions in rows)


GRANT, MACHINE = "grant", "machine"  # resource-grant gates and per-machine tiers (round 2 of the close; see d07_derive_gates)
DECIDED_404 = "decided_404"  # an action gate that docs/INVARIANTS.md decides to answer 404 (a cited row, see r6 merger)


def satisfied(clause, observed):
    """Whether the handler's recorded checks show `clause`.

    * `any`: a recorded passing `can()` (or ANY) over one of the listed actions - the real code short-circuits;
    * `grant` / `machine`: the base-action `can()` that the resource gate / machine tier makes for the control;
    * `decided_404`: the same recorded `can()` as `all` (the gate is real and runs; only its refusal code differs).
    """
    kind, actions = clause
    if kind in kinds_r7.R7_KINDS:
        return kinds_r7.satisfied(clause, observed)
    if kind in kinds_r13.R13_KINDS:
        return kinds_r13.satisfied(clause, observed)
    if kind in kinds_r14c.R14C_KINDS:
        return kinds_r14c.satisfied(clause, observed)
    if kind in kinds_r14d.R14D_KINDS:
        return kinds_r14d.satisfied(clause, observed)
    if kind in kinds_r14e.R14E_KINDS:
        return kinds_r14e.satisfied(clause, observed)
    if kind in kinds_r14a.R14A_KINDS:
        return kinds_r14a.satisfied(clause, observed)
    if kind in kinds_r14b.R14B_KINDS:
        return kinds_r14b.satisfied(clause, observed)
    if kind == ANY:
        return any(k in {ALL, ANY} and members & actions for k, members in observed)
    if kind in {GRANT, MACHINE, DECIDED_404}:
        return (ALL, actions) in observed
    return clause in observed


def verify_policy(clauses, log):
    assert clauses, "No reviewed endpoint policy"
    observed = gates(log)
    kinds_r7.verify_absence(clauses, log)
    missing = {clause for clause in clauses if not satisfied(clause, observed)}
    assert not missing, ("Handler omitted reviewed authority checks", missing)


class OpaqueAuthority(UnsupportedAdapter):
    """The handler used the actor's action set in a way no clause can describe."""


class RecordingActions(set):
    """effective_actions() for the recorded actor: logs what the caller asks."""

    def __init__(self, values, log):
        super().__init__(values)
        self._log = log

    def __contains__(self, action):
        result = super().__contains__(action)
        self._log.append((ALL, frozenset({action}), result))
        return result

    def _any(self, other):
        result = set(self).intersection(other)
        self._log.append((ANY, frozenset(other), bool(result)))
        return result

    __and__ = __rand__ = intersection = _any

    def __bool__(self):
        self._log.append((STANDING, frozenset(), len(self) > 0))
        return len(self) > 0

    def __iter__(self):
        self._log.append(("opaque", frozenset(), True))
        return set.__iter__(self)

    def __le__(self, other):
        self._log.append(("opaque", frozenset(), True))
        return set.__le__(self, other)

    def __ge__(self, other):
        self._log.append(("opaque", frozenset(), True))
        return set.__ge__(self, other)

    def __sub__(self, other):
        self._log.append(("opaque", frozenset(), True))
        return set.__sub__(self, other)


@contextmanager
def recorded_authority(actor, makerspace_id, *, standing_route=None):
    """Yield the clause log of `actor`'s authority checks during one request."""
    from unittest.mock import patch
    from rest_framework.views import APIView
    from apps.accounts import rbac
    from apps.accounts.surface_policy import _staff_admits

    log, frames, state = [], {}, {"on": False}
    codes = {rbac.can.__code__: "can", rbac.makerspaces_for_action.__code__: "scope",
             rbac.is_space_manager_identity.__code__: "identity", rbac.resolve_scope.__code__: "standing"}
    from apps.makerspaces import settings_authority
    codes[settings_authority.decide.__code__] = "settings"
    group_code, start, stop = rbac.makerspaces_for_actions.__code__, APIView.check_permissions.__code__, \
        APIView.dispatch.__code__
    visible_code = rbac.scope_by_visibility_or_action.__code__
    original = rbac.effective_actions

    def same(space):
        return space is not None and str(space) == str(makerspace_id)

    def effective(who, space):
        result = original(who, space)
        if state["on"] and getattr(who, "pk", None) == actor.pk and same(space):
            return RecordingActions(result, log)
        return result

    def profile(frame, event, arg):
        code = frame.f_code
        # 1290 sweep: discovery pickers use the live staff-surface admission before handler permission checks; backend/apps/accounts/surface_policy.py:178-212,276-281
        if standing_route is not None and code is _staff_admits.__code__ and event == "return" and arg is True:
            local = frame.f_locals
            match = getattr(local["request"], "resolver_match", None)
            if (getattr(match, "url_name", None) == standing_route
                    and getattr(local["user"], "pk", None) == actor.pk
                    and (not local["targets"] or makerspace_id in local["targets"])):
                log.append((STANDING, frozenset(), True))
        if event == "call":
            if code is start:
                state["on"] = True
            elif state["on"] and code in codes:
                frames[id(frame)] = (codes[code], frame.f_locals.copy(), frame.f_back)
        elif event == "return":
            if code is stop:
                state["on"] = False
            elif code in codes and id(frame) in frames:
                kind, local, caller = frames.pop(id(frame))
                who = local.get("actor")
                if getattr(who, "pk", None) != actor.pk:
                    return
                if kind == "standing":  # resolve_scope(actor): the space is within the actor's own scope
                    if arg is rbac.ALL or any(str(item) == str(makerspace_id) for item in arg or ()):
                        log.append((STANDING, frozenset(), True))
                    return
                if kind == "settings":  # settings_authority.decide(actor, makerspace, module, key)
                    if same(getattr(local.get("makerspace"), "pk", None)):
                        log.append((kinds_r7.SETTINGS_LOG, frozenset({local.get("module"), local.get("key")}),
                                    bool(getattr(arg, "allowed", False))))
                    return
                if kind == "identity":
                    if same(local.get("makerspace_id")):
                        log.append((IDENTITY, frozenset(), bool(arg)))
                    return
                if kind == "can":
                    if same(local.get("makerspace_id")):
                        log.append((ALL, frozenset({local["action"]}), bool(arg)))
                    return
                if caller is not None and caller.f_code is visible_code:
                    return  # Visibility (local scope UNION action scope); its can() is the gate.
                passed = arg is rbac.ALL or makerspace_id in (arg or ())
                grouped = caller is not None and caller.f_code is group_code
                log.append((FILTER, frozenset({local["action"]}), passed, id(caller) if grouped else None))

    def asked(name, original, kind):
        """Log that the handler ASKED a named exclusion question (round 13) without its opaque whole-set read."""
        def wrapper(who, space, *args, **kwargs):
            watched = state["on"] and getattr(who, "pk", None) == actor.pk and same(space)
            if watched:
                state["on"] = False  # the predicate reads the whole action set; that read is not a gate
            try:
                return original(who, space, *args, **kwargs)
            finally:
                if watched:
                    state["on"] = True
                    log.append((kind, frozenset(), True))
        return wrapper

    from apps.machines import role_scope
    previous = sys.getprofile()
    with patch.object(rbac, "effective_actions", effective),             patch.object(rbac, "is_handout_only", asked("handout", rbac.is_handout_only, kinds_r13.HANDOUT_LOG)),             patch.object(role_scope, "is_machine_only", asked("machine", role_scope.is_machine_only, kinds_r13.MACHINE_LOG)):
        sys.setprofile(profile)
        try:
            yield log
        finally:
            sys.setprofile(previous)


def gates(log):
    """The clauses that admitted the control: (kind, actions) tuples."""
    if any(entry[0] == "opaque" for entry in log):
        raise OpaqueAuthority("the handler iterates or compares the actor's whole action set")
    groups, result = {}, set()
    for entry in log:
        kind, actions, passed = entry[:3]
        group = entry[3] if len(entry) > 3 else None
        if group is not None:
            members, admitted = groups.get(group, (frozenset(), False))
            groups[group] = (members | actions, admitted or passed)
        elif passed:
            result.add((kind, actions))
    result.update((FILTER, members) for members, admitted in groups.values() if admitted)
    return frozenset(result)


def verdict(clauses, slug, held):
    """The action matrix's verdict for one role.

    REFUSED: no staff action at all (decision 494: members keep 403) or a failed
    gate (can / identity / an `in` or `&` on the action set). FILTERED: every gate
    holds but a row scope does not cover the home space. HIDDEN: a `decided_404` gate (cited from INVARIANTS) fails
    for a role that has standing; it is decided before any 403 clause. ADMITTED otherwise.
    """
    reach = kinds_r14b.verdict(clauses, slug, held)
    if reach is not None:  # round 14 lane B: a required action, then reach (404 for a role holding the action but not the reach)
        return reach
    object_verdict = kinds_r14a.verdict(clauses, slug, held)
    if object_verdict is not None:  # round 14 lane A: an area-scoped object (404 outside the area, 403 without the base)
        return object_verdict
    delegated = kinds_r14c.verdict(clauses, slug, held)
    if delegated is not None:  # round 14 lane C: an action OR the machine-only delegation
        return delegated
    owned = kinds_r14e.verdict(clauses, slug, held)
    if owned is not None:  # round 14e: a pure ownership row is decided here
        return owned
    owned = kinds_r14d.verdict(clauses, slug, held)
    if owned is not None:  # round 14 lane D kind: alone, or beside legacy clauses that decide a refusal first
        legacy14 = frozenset(c for c in clauses if c[0] not in kinds_r14d.R14D_KINDS)
        if not legacy14:
            return owned
        other14 = verdict(legacy14, slug, held)
        return other14 if other14 != ADMITTED else owned
    late = kinds_r13.verdict(clauses, slug, held)
    if late is not None:  # round 13 kind: alone, or beside legacy clauses that decide a refusal first
        legacy13 = frozenset(c for c in clauses if c[0] not in kinds_r13.R13_KINDS)
        if not legacy13:
            return late
        other13 = verdict(legacy13, slug, held)
        return other13 if other13 != ADMITTED else late
    early = kinds_r7.verdict(clauses, slug, held)
    if early is not None:  # round 7 kinds: a pure row is decided there; a mixed row combines both halves
        legacy = frozenset(c for c in clauses if c[0] not in kinds_r7.R7_KINDS)
        if not legacy:
            return early
        other = verdict(legacy, slug, held)
        return other if other != ADMITTED or early == ADMITTED else early
    if not clauses or all(kind == STANDING for kind, _actions in clauses):
        raise UnsupportedAdapter("D07_UNCLASSIFIED_ROLE_POLICY: no action/identity/scope contract")
    if not held:
        return REFUSED
    if any(kind == DECIDED_404 and not actions <= held for kind, actions in clauses):
        return HIDDEN
    filtered = False
    for kind, actions in clauses:
        if kind == IDENTITY and slug != "space_manager":
            return REFUSED
        if kind in {ALL, GRANT, MACHINE, DECIDED_404} and not actions <= held:
            return REFUSED
        if kind == ANY and not actions & held:
            return REFUSED
        if kind == FILTER and not actions & held:
            # 593(2): only an independently declared base gate licenses an
            # empty area list. A lone action-scoped lookup is no base grant.
            if not any(gate in {ALL, ANY, GRANT, MACHINE} for gate, _required in clauses):
                return REFUSED
            filtered = True
    return FILTERED if filtered else ADMITTED
