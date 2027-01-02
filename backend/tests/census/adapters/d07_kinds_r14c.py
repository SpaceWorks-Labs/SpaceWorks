"""Round 14 lane C verdict kinds for the D07 role census (admin_api / accounts / audit / integrations).

* `("delegated_machine", (<action>,))` - a route admitted by one real action OR by the machine-only delegation: the
  Space Manager's own gate is the action (`rbac.can`), and a role that is ONLY a type-scoped machine manager
  (`role_scope.is_machine_only`: manage_machines, nothing wider) reaches the same handler through the delegated-recipient
  feature (`notifications.delegated_recipients`). `NotificationRecipientRulesView._access` is the one handler of this shape:
  `can(MANAGE_MAKERSPACE)` first, else `feature_enabled(...) and is_machine_only(...)` and a non-empty reach. Every other
  role is refused 403. The runtime proof is the same as `all`: the control must have PASSED the recorded action; the
  machine-only half is proved over HTTP by the matrix (the Machine Manager actor is the one scoped census actor,
  `kinds_r13.MACHINE_SCOPED_SLUGS`).
* `("staff_track", ())` - the route needs only an ACTIVE STAFF-TRACK membership in the space and acts on the caller's own rows
  (`ApiKeyRequestListCreateView`: `MakerspaceMembership.staff_tracks.filter(user, makerspace, status="active")`); no `rbac` question
  is asked, so nothing can be recorded. Every catalogue role that holds a staff action is a staff-track member and is admitted; a
  role with no staff action (the member) is refused at the route. The HTTP matrix is the proof.
* `("audit_reader", ())` - the audit log and the activity feed (`audit/area_scope.py`): the tenant gate is
  `makerspaces_for_actions(VIEW_AUDIT, *READER_ACTIONS)`; a role holding none of them is REFUSED (593(2): no base action),
  a Space Manager reads every area, and any other reader sees only the rows of the AREAS its actions open
  (`areas.AREA_ACTIONS`). A reader whose actions open no area (a technician: repair rows follow coverage the census world does
  not grant; a bare `view_audit`) holds the base action but reads an EXACTLY EMPTY page (rule 1069, filtered verdict). The oracle
  is computed from the role's held actions and the product's own area tables, so a new area or reader action turns it red.
* `("refusal_code", (<code>,))` - the route refuses an actor who has STANDING but not the authority with its own typed code
  instead of `permission_denied`. `StaffMfaResetView` raises `MfaResetNotAllowed` (403 `mfa_reset_not_allowed`) when
  `mfa_reset.rule_for` finds no rule; a role with no staff action at all is refused at the route (403 `permission_denied`)
  before the handler. The clause carries no authority of its own: it only decides the refusal code of an `identity` / `all`
  row. `refusal_override` is what the matrix reads.
"""
DELEGATED_MACHINE, REFUSAL_CODE, STAFF_TRACK, AUDIT_READER = "delegated_machine", "refusal_code", "staff_track", "audit_reader"
R14C_KINDS = frozenset({DELEGATED_MACHINE, REFUSAL_CODE, STAFF_TRACK, AUDIT_READER})


def satisfied(clause, observed):
    kind, actions = clause
    if kind in {REFUSAL_CODE, STAFF_TRACK}:
        return True  # the code is decided by the HTTP matrix; the authority clause beside it is the recorded proof
    if kind == AUDIT_READER:
        from apps.audit import areas
        readers = {str(getattr(a, "value", a)) for a in areas.READER_ACTIONS} | {"view_audit"}
        return any(k in {"all", "any", "filter"} and {str(m) for m in members} & readers for k, members in observed)
    return any(k in {"all", "any", "filter"} and members & set(actions) for k, members in observed)


def verdict(clauses, slug, held):
    """`admitted` / `refused` for a row holding a `delegated_machine` clause, or None when the row has none."""
    from tests.census.adapters.d07_kinds_r13 import machine_only
    if any(kind == STAFF_TRACK for kind, _actions in clauses):
        return "admitted" if held else "refused"
    if any(kind == AUDIT_READER for kind, _actions in clauses):
        return _audit_reader(held)
    mine = [actions for kind, actions in clauses if kind == DELEGATED_MACHINE]
    if not mine:
        return None
    if not held:
        return "refused"
    for actions in mine:
        if set(actions) & set(held) or machine_only(slug, held):
            return "admitted"
    return "refused"


def _audit_reader(held):
    from apps.audit import areas
    names = {str(getattr(action, "value", action)) for action in held}
    readers = {str(getattr(a, "value", a)) for a in areas.READER_ACTIONS} | {"view_audit"}
    if not names & readers:
        return "refused"
    if "manage_makerspace" in names:
        return "admitted"
    opened = any(names & {str(getattr(a, "value", a)) for a in needed} for needed in areas.AREA_ACTIONS.values())
    return "admitted" if opened else "filtered"


def refusal_override(clauses, decided, held):
    """The typed refusal `(status, code)` a standing role gets from a `refusal_code` row, else None (the default refusal)."""
    if decided != "refused" or not held:
        return None
    # 1290 sweep: honor the lookup's 404 and apply finance_required only after screening admission; backend/apps/admin_api/views_email_logs.py:107-116 and backend/apps/event_reimbursements/http.py:59-76
    for kind, actions in clauses:
        if kind == REFUSAL_CODE:
            conditions = {name[5:] for name in actions if name.startswith("when:")}
            if conditions <= held:
                code, = (name for name in actions if not name.startswith("when:"))
                status, separator, typed_code = code.partition(":")
                return (int(status), typed_code) if separator else (403, code)
    return None
