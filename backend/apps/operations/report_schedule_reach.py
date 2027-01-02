"""Whose reach a scheduled report carries, and who may see or receive it.

A schedule's file is built with its CREATOR's authority (``report_schedule_services``), and
many builders narrow rows by that actor: machine reports by machine type, audit reports by
area (#219e), repairs by subject and coverage, loan-context reports by event/booking grant,
finance by domain. Holding the report's ``required_action`` is therefore not enough to read
someone else's file. Two rules follow (API role-scoping audit, release 0.12.0):

* A schedule is listed, edited, deleted and run only by its creator or the space's Space
  Manager (MANAGE_MAKERSPACE; the superadmin through rbac).
* A local recipient of an actor-narrowed report gets the file only when their own reach
  covers the creator's: the creator, the Space Manager, or (for action/type-narrowed keys)
  someone holding every effective action the creator holds here with machine-type reach at
  least as wide. Grant- and coverage-narrowed keys go to the creator and Space Manager only.
"""

import hashlib
import json

from django.db.models import Q

from apps.accounts import rbac

_ACTION_NARROWED = frozenset({
    "consumable-usage", "consumable-pools", "procurement-performance", "overdue-loans", "longest-loans",
    "qr-scan-actors", "certification-coverage", "member-retention", "membership-revenue", "membership-growth",
    "payments-ageing", "revenue-over-time", "cash-book", "payment-reconciliation", "refunds",
    "booking-top-members", "presence-top-visitors", "printer-service",
})


def _key_sets():
    from .report_definitions_audit import AUDIT_VIEWER_REPORT_KEYS
    from .report_definitions_finance_l5 import L5_ACTOR_REPORT_KEYS
    from .report_definitions_loan_context import LOAN_CONTEXT_REPORT_KEYS
    from .report_definitions_machines import MACHINE_REPORT_KEYS
    from .report_definitions_repairs import REPAIRS_REPORT_KEYS
    strict = AUDIT_VIEWER_REPORT_KEYS | {"audit-top-actors"} | LOAN_CONTEXT_REPORT_KEYS | REPAIRS_REPORT_KEYS
    return strict, _ACTION_NARROWED | MACHINE_REPORT_KEYS | L5_ACTOR_REPORT_KEYS


def manageable(user, queryset):
    """Schedules ``user`` created, plus every schedule of a space they manage."""
    managed = rbac.makerspaces_for_action(user, rbac.Action.MANAGE_MAKERSPACE)
    if managed is rbac.ALL:
        return queryset
    return queryset.filter(Q(created_by_id=user.pk) | Q(makerspace_id__in=managed or []))


def manager_reaches(user, schedule, definition):
    """Decision 2228: who may see, fetch or run again a schedule they manage.

    Its creator, anyone with no unit limit, or a limited reader whose own reach covers the file's.
    """
    from apps.makerspaces.member_unit_scope import allowed_user_ids

    if schedule.created_by_id == user.pk:
        return True
    action = definition.required_action if definition else rbac.Action.MANAGE_MAKERSPACE
    if allowed_user_ids(user, schedule.makerspace_id, action) is None:
        return True
    return definition is not None and recipient_reaches(user, schedule, definition)


def member_reach(user, makerspace_id, action):
    """Which members `user` sees here for `action`: "all", or a digest of their unit and grouping limits."""
    from apps.groupings.scope import rules_for
    from apps.makerspaces.member_unit_scope import unit_paths_for

    units, groups = unit_paths_for(user, makerspace_id, action), rules_for(user, makerspace_id, action)
    if units is None and groups is None:
        return "all"
    return hashlib.sha256(json.dumps([units, groups], sort_keys=True).encode()).hexdigest()


def _role_reach(user, makerspace_id):
    """Every way a role narrows report rows: actions (they open the audit areas), machine types, coverage.

    A limit of a shape this does not know raises, so the file is refused rather than served.
    """
    from django.apps import apps

    from apps.machines import role_scope

    machines = []
    for scope in (role_scope.manage_scope_for(user, makerspace_id), role_scope.link_scope_for(user, makerspace_id)):
        if scope is role_scope.EXEMPT:
            machines.append("all")
        elif isinstance(scope, tuple) and all(isinstance(part, (set, frozenset, list, tuple)) for part in scope):
            machines.append([sorted(part) for part in scope])
        else:
            raise ValueError("unknown machine reach")
    coverage = []
    if apps.is_installed("apps.maintenance"):
        from apps.maintenance.repairs.authority import contact_for
        from apps.maintenance.repairs.models_contacts import TechnicianCoverage

        contact = contact_for(user, makerspace_id)
        for row in contact.coverage.all() if contact is not None else ():
            if row.kind not in TechnicianCoverage.Kind.values:
                raise ValueError("unknown coverage kind")
            coverage.append([row.kind, row.machine_type_id or row.room_id or 0])
    return [sorted(rbac.effective_actions(user, makerspace_id)), machines, sorted(coverage)]


def file_reach(user, makerspace_id, definition):
    """What a delivery records, and what a reader must still have: "" is unknown and matches nothing."""
    members = member_reach(user, makerspace_id, definition.required_action)
    strict, narrowed = _key_sets()
    if definition.key not in strict | narrowed:
        return members
    try:
        parts = [members, _role_reach(user, makerspace_id)]
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()
    except (TypeError, ValueError):
        return ""


def reach_matches(user, delivery, definition):
    """A limited reader gets only a file built with the reach they have now.

    A file with no recorded reach (built before it was recorded) is withheld from them and can be built again.
    A Space Manager with no unit or grouping limit reads every file of the space.
    """
    action = definition.required_action if definition else rbac.Action.MANAGE_MAKERSPACE
    space_id = delivery.schedule.makerspace_id
    if member_reach(user, space_id, action) == "all":
        strict, narrowed = _key_sets()
        if definition is None or definition.key not in strict | narrowed:
            return True
        if rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, space_id):
            return True
    if definition is None:
        return delivery.reach == member_reach(user, space_id, action)
    own = file_reach(user, space_id, definition)
    return bool(own) and delivery.reach == own


def _machine_reach_covers(user, creator, makerspace_id):
    from apps.machines import role_scope
    wide, narrow = role_scope.manage_scope_for(user, makerspace_id), role_scope.manage_scope_for(creator, makerspace_id)
    if wide is role_scope.EXEMPT:
        return True
    if narrow is role_scope.EXEMPT:
        return False
    return all(set(n) <= set(w) for w, n in zip(wide, narrow))


def _coverage_covers(user, creator, makerspace_id):
    """A Technician creator's coverage (machine types, rooms, inventory) must be covered by the recipient's.

    Action sets alone cannot tell two Technicians apart (open item B4): their reach is the in-house
    contact's coverage rows, compared here exactly like machine-type reach for a manager.
    """
    from apps.maintenance.repairs.authority import contact_for

    def signature(person):
        contact = contact_for(person, makerspace_id)
        return set() if contact is None else {
            (row.kind, row.machine_type_id or row.room_id or 0) for row in contact.coverage.all()}
    return signature(creator) <= signature(user)


def recipient_reaches(user, schedule, definition):
    """Whether a local staff recipient may receive this schedule's file."""
    strict, narrowed = _key_sets()
    creator, space_id = schedule.created_by, schedule.makerspace_id
    from apps.operations.report_unit_scope import NARROWED_KINDS, OPEN_KINDS

    if definition.scope_kind not in OPEN_KINDS:  # decision 2204: a whole-space file, never to a limited reader
        from apps.makerspaces.member_unit_scope import allowed_user_ids

        if allowed_user_ids(user, space_id, definition.required_action) is not None:
            return False
    if definition.scope_kind in NARROWED_KINDS:
        from apps.makerspaces.member_unit_scope import allowed_user_ids

        if creator is None:
            return False
        own = allowed_user_ids(user, space_id, definition.required_action)
        if own is not None:
            source = allowed_user_ids(creator, space_id, definition.required_action)
            if source is None or not source <= own:
                return False
    if definition.key not in strict | narrowed:
        return True
    if (creator is not None and user.pk == creator.pk) or rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, space_id):
        return True
    if creator is None or definition.key in strict:
        return False
    if not rbac.effective_actions(creator, space_id) <= rbac.effective_actions(user, space_id):
        return False
    if rbac.can(creator, rbac.Action.MANAGE_MACHINES, space_id) and not _machine_reach_covers(
            user, creator, space_id):
        return False
    return _coverage_covers(user, creator, space_id)
