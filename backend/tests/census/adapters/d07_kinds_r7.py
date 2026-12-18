"""Round 7 verdict kinds for the D07 role census (decision 724; each runtime-checked like `all`/`any` rows).

* `standing_only`  - the view gates on standing alone; any role with standing in the space passes. Verified at runtime:
  the handler must record a standing check (`rbac.resolve_scope` for the actor, or truthiness of the actor's action set),
  and the matrix runs the REAL request for every catalogue role, so a hidden action gate turns a role red (a can() that only
  SHAPES the response, e.g. per-area counters, is allowed: it never refuses).
* `settings_authority` - clause actions `(module,)` or `(module, key)`: the write is guarded by
  `makerspaces.settings_authority.decide` (via `assert_setting_write`). Verified: the Space Manager control must reach
  `decide` for that module/key and be allowed. Verdict mirrors `decide` for a census world with NO grants and NO locks:
  manage_makerspace passes; finance/security keys, a missing module-manager action, or a missing fixed exception answer
  403 `setting_not_delegated` (verdict NOT_DELEGATED); a role with no staff action at all keeps 403 permission_denied.
* `subject_dependent` - clause actions `(relation, *actions)`: the outcome is keyed by how the actor relates to the
  subject row (owner / staff / org_member / other). The census fixture can only set `staff` (every catalogue role is a
  staff member of the home space and owns nothing); any other relation raises a named gap instead of guessing.
  With relation `staff` it behaves as `all` over the actions (each a recorded `can()`).
* `self`          - accounts self-service: the actor acts on their own account, so every role (even one with no staff
  action) is admitted and the handler must record no action gate; addressing another account is a 404 (guard test).
"""
STANDING_ONLY, SETTINGS, SUBJECT, SELF = "standing_only", "settings_authority", "subject_dependent", "self"
NOT_DELEGATED = "not_delegated"
CENSUS_RELATION = "staff"
R7_KINDS = frozenset({STANDING_ONLY, SETTINGS, SUBJECT, SELF})
ACTION_GATES = frozenset({"all", "any", "filter", "identity"})
SETTINGS_LOG, STANDING_LOG = "settings", "standing"


def satisfied(clause, observed):
    kind, actions = clause
    if kind == STANDING_ONLY:
        return (STANDING_LOG, frozenset()) in observed or ("standing", frozenset()) in observed
    if kind == SETTINGS:  # "*" as the module: the module comes from the request (a group / domain path), the key is fixed
        wanted = {a for a in actions if a != "*"}
        return any(k == SETTINGS_LOG and wanted <= set(members) for k, members in observed)
    if kind == SUBJECT:
        relation, required = actions[0], actions[1:]
        return relation == CENSUS_RELATION and all(("all", frozenset({a})) in observed for a in required)
    return True  # SELF: only the absence of an action gate (verify_absence) proves it


def verify_absence(clauses, log):
    """A self row must not hide an action gate behind a clause that names none (standing_only may shape, never refuse)."""
    for kind, _actions in clauses:
        if kind == SELF:
            gates = [entry for entry in log if entry[0] in ACTION_GATES]
            assert not gates, (f"a {kind} row but the handler asked an action question", gates)


def verdict(clauses, slug, held):
    """The verdict for the round-7 clauses of one row, or None when the row has none (the caller continues)."""
    r7 = [(kind, actions) for kind, actions in clauses if kind in R7_KINDS]
    if not r7:
        return None
    if all(kind == SELF for kind, _ in r7) and len(r7) == len(clauses):
        return "admitted"
    if not held:
        return "refused"
    verdict_ = "admitted"
    for kind, actions in r7:
        if kind == SUBJECT:
            if actions[0] != CENSUS_RELATION:
                from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
                raise UnsupportedAdapter(f"D07_SUBJECT_RELATION_NOT_SETTABLE: {actions[0]}")
            if not set(actions[1:]) <= held:
                return "refused"
        if kind == SETTINGS and not _setting_allowed(actions, held):
            verdict_ = NOT_DELEGATED
    return verdict_


def _module_and_key(actions):
    """`(module, key)` from a clause's action set. `policy_for` freezes every row's actions, so the authored order
    is gone: the key is the dotted name that extends the module, else the one that is not a settings domain."""
    if not isinstance(actions, (set, frozenset)):
        return actions[0], (actions[1] if len(actions) > 1 else "")
    names = sorted(actions)
    if len(names) == 1:
        return names[0], ""
    first, second = names[0], names[-1]
    if second.startswith(first + "."):
        return first, second
    if first.startswith(second + "."):
        return second, first
    from apps.makerspaces.domain_settings import DOMAINS
    return (first, second) if first in DOMAINS or second not in DOMAINS else (second, first)


def _setting_allowed(actions, held):
    """`settings_authority.decide` for a census world without grants or locks, from the action set alone."""
    from apps.accounts.rbac_actions import Action
    from apps.makerspaces.security_settings_registry import is_security_feature
    from apps.makerspaces.settings_authority_registry import FIXED_EXCEPTIONS, MODULE_MANAGER_ACTIONS, is_finance_setting
    module, key = _module_and_key(actions)
    if Action.MANAGE_MAKERSPACE in held:
        return True
    if (key and is_security_feature(key)) or is_finance_setting(module, key):
        return False
    manager = MODULE_MANAGER_ACTIONS.get(module)
    if manager is None or manager not in held:
        return False
    return any(e.module == module and key in e.keys and e.action in held for e in FIXED_EXCEPTIONS)
