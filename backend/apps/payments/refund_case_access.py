"""Who may see a refund case: the staff who own its subject, plus finance read-only (R9).

The queue follows the same rule as `reconciliation_authority.payment_list_action`:
a case belongs to the domain that raised its charge, so an Event Manager sees event
cases and a Machine Manager sees cases for the jobs their role scope covers. Holders
of VIEW_FINANCE can read across domains, subject to their payer scope. Decisions
still need authority over the charge.
"""

from django.utils.translation import gettext
from django.db.models import Q
from rest_framework.exceptions import NotFound

from apps.accounts import rbac
from apps.payments.models import Payment, RefundCase
from apps.payments.reconciliation_authority import SUBJECT_ACTIONS
from apps.payments.unit_payer_scope import narrow_payments

FIELD = "payment__makerspace_id"


def _in_payer_scope(rows, actor, makerspace_id, action):
    payments = Payment.objects.filter(makerspace_id=makerspace_id)
    return rows.filter(payment_id__in=narrow_payments(payments, actor, makerspace_id, action).values("pk"))


def visible_cases(actor, makerspace_id):
    """Every case in one makerspace this actor may read; empty when none."""
    base = RefundCase.objects.filter(payment__makerspace_id=makerspace_id)
    if rbac.can(actor, rbac.Action.VIEW_FINANCE, makerspace_id):
        action = rbac.Action.VIEW_FINANCE
        rows = rbac.scope_by_action(actor, action, base, field=FIELD)
        return _in_payer_scope(rows, actor, makerspace_id, action)
    allowed = Q(pk__in=[])
    by_action = {}
    for subject_type, action in SUBJECT_ACTIONS.items():
        if action not in by_action:
            rows = rbac.scope_by_action(actor, action, base, field=FIELD) if rbac.can(actor, action, makerspace_id) else None
            by_action[action] = _in_payer_scope(rows, actor, makerspace_id, action) if rows is not None else None
        if by_action[action] is None:
            continue
        rows = by_action[action].filter(payment__subject_type=subject_type)
        if subject_type == Payment.SubjectType.MACHINE_SERVICE_REQUEST:
            rows = rows.filter(payment__subject_id__in=_covered_jobs(actor, makerspace_id))
        if subject_type == Payment.SubjectType.MACHINE_SESSION:
            rows = rows.filter(payment__subject_id__in=_covered_sessions(actor, makerspace_id))
        allowed |= Q(pk__in=rows.values("pk"))
    return base.filter(allowed)


def _covered_jobs(actor, makerspace_id):
    from apps.machines.models import MachineServiceRequest
    from apps.machines.role_scope import scoped_service_requests

    jobs = MachineServiceRequest.objects.filter(makerspace_id=makerspace_id)
    return scoped_service_requests(actor, jobs, {makerspace_id}).values("pk")


def _covered_sessions(actor, makerspace_id):
    """Lane L23: sessions on the machines this actor's role scope covers."""
    from apps.machines.models import MachineSession
    from apps.machines.role_scope import manage_scope_for, scope_q_for

    scope = scope_q_for(manage_scope_for(actor, makerspace_id), machine_id_paths=("machine_id",),
                        type_id_paths=("machine_type_id",))
    return MachineSession.objects.filter(scope, makerspace_id=makerspace_id).values("pk")


def may_read_queue(actor, makerspace_id):
    return rbac.can(actor, rbac.Action.VIEW_FINANCE, makerspace_id) or any(
        rbac.can(actor, action, makerspace_id) for action in set(SUBJECT_ACTIONS.values())
    )


def require_queue(actor, makerspace_id):
    """404 for a missing/unservable space or an actor with no standing in it; 403 for local staff without refund authority (593(1))."""
    from apps.admin_api.permissions import deny_local
    from apps.makerspaces.servability import servable_queryset

    if not servable_queryset().filter(pk=makerspace_id).exists():
        raise NotFound(gettext("Makerspace not found."))
    if not may_read_queue(actor, makerspace_id):
        deny_local(actor, makerspace_id)


def with_case_rows(queryset):
    """Everything `RefundCaseSerializer` reads, fetched for the page in bulk."""
    return queryset.select_related("payment__makerspace", "payment__member", "refund").prefetch_related(
        "payment__refunds__amended_by", "refund__amended_by", "capture_flags", "payment__capture_flags",
        "payment__disputes",
    )


def get_visible_case(actor, makerspace_id, case_id):
    case = with_case_rows(visible_cases(actor, makerspace_id)).filter(pk=case_id).first()
    if case is None:
        raise NotFound(gettext("Refund case not found."))
    return case
