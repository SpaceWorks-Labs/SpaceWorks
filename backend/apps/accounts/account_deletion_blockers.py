"""The shared preview/locked account-deletion predicates; no module enablement gates.

A person holding staff roles may delete their account (one account per person); the
last-manager rule reads STAFF-track rows, where makerspace authority lives.
"""

from collections import Counter
from django.apps import apps
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.rbac_roles import additional_roles_prefetch
from apps.backup.capture_managers import every_row
from apps.makerspaces.models import MakerspaceMembership
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services_console import OrganizationConflict
from apps.organizations.services_governance import assert_governor_remains
from apps.payments.models import Payment
from apps.bookings.constants import LIVE_BOOKING_STATUSES
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.payments.constants import PAID_PAYMENT_STATUSES


def blocker(code, *, makerspace_id=None, organization_id=None, count=1, detail):
    from django.conf import settings
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.website_directory import public_url
    space = Makerspace.objects.filter(pk=makerspace_id).first() if makerspace_id else None
    return {"code": code, "makerspace_id": makerspace_id, "organization_id": organization_id,
            "makerspace_slug": space.slug if space else None,
            "makerspace_name": space.name if space else None,
            "makerspace_member_url": public_url(space, "member", "").rstrip("/") if space else None,
            "organization_url": f"{settings.PUBLIC_APP_BASE_URL.rstrip('/')}/admin/organizations" if organization_id else None,
            "count": count, "detail": gettext(detail), "makerspace_closed": False,
            "makerspace_paused": False}


_DETAILS = {
    "unpaid_charges": gettext_noop("Settle all outstanding charges."),
    "refund_in_progress": gettext_noop("Wait for pending refunds to finish."),
    "refund_under_review": gettext_noop("Wait for staff to decide your refund."),
    "active_loans": gettext_noop("Return all borrowed hardware."),
    "active_loans_without_account": gettext_noop(
        "Equipment was borrowed with your e-mail address without signing in. "
        "Return it, or ask the staff of this space to record the return or the loss."),
    "open_requests": gettext_noop("Close open hardware requests."),
    "problem_report_open": gettext_noop("Ask staff to resolve open problem reports."),
    "upcoming_bookings": gettext_noop("Cancel or finish upcoming bookings."),
    "upcoming_registrations": gettext_noop("Cancel or finish upcoming event registrations."),
    "open_service_jobs": gettext_noop("Finish and collect outstanding machine service jobs."),
    "deposit_held": gettext_noop("Ask staff to return held loan deposits."),
}


_LAST_MANAGER = {
    "any": gettext_noop(
        "You are the last manager of this space. Ask the platform administrator to make someone else Space Manager, "
        "then delete your account."),
    "whole": gettext_noop(
        "Only managers with a limit would be left, and they cannot change the settings of this space. Remove the limit "
        "of one of them, or ask the platform administrator to make someone else Space Manager, then delete your account."),
}


def _counts(label, ids, filters, tenant="makerspace_id", owner="member", ownership=None, leave_out=()):
    """Counter of (makerspace id, account id) over one kind of open row."""
    try:
        model = apps.get_model(label)
    except LookupError:
        return Counter()
    # ``ids`` are the person's alias ids: obligations kept on a merged shell still block.
    rows = every_row(model).filter(ownership if ownership is not None else Q(**{f"{owner}__in": ids}), **filters)
    rows = rows.exclude(pk__in=leave_out) if leave_out else rows
    owner = Coalesce("member_id", "requester_id") if ownership is not None else F(owner)
    counts = rows.order_by().annotate(owed_by=owner).values(tenant, "owed_by").annotate(count=Count("pk"))
    return Counter({(row[0], row[1]): row[2] for row in counts.values_list(tenant, "owed_by", "count")})


def open_obligations(ids, now):
    """What these accounts still have open: Counter of (code, makerspace id, account id)."""
    from apps.makerspaces.membership_left_charges import owed_no_more
    from apps.payments.reconciliation import with_refunds
    # A charge for a membership that is over can be paid nowhere, so it keeps nobody here either.
    dead = {"unpaid_charges": owed_no_more(ids)}
    predicates = (
        ("unpaid_charges", "payments.Payment", {"status": "pending"}, "makerspace_id", "member"),
        ("refund_in_progress", "payments.Refund", {"status": "pending"}, "payment__makerspace_id", "payment__member"),
        ("refund_under_review", "payments.RefundCase", {"status__in": ("open", "approval_failed")},
         "payment__makerspace_id", "payment__member"),
        ("active_loans", "hardware_requests.HardwareRequest", {"status__in": ACTIVE_LOAN_STATUSES},
         "makerspace_id", "requester"),
        ("active_loans", "hardware_requests.PublicToolLoan", {"status": "checked_out"}, "makerspace_id", "requester"),
        ("open_requests", "hardware_requests.HardwareRequest", {"status__in": ("draft", "pending_approval", "accepted")},
         "makerspace_id", "requester"),
        ("problem_report_open", "hardware_requests.PublicProblemReport", {"resolved_at__isnull": True},
         "makerspace_id", "requester"),
        ("upcoming_bookings", "bookings.Booking", {"status__in": LIVE_BOOKING_STATUSES, "ends_at__gt": now},
         "space__makerspace_id", "member"),
        ("upcoming_registrations", "events.EventRegistration",
         {"status__in": ("pending_approval", "registered", "waitlisted"),
          "event__status__in": ("draft", "published"), "event__ends_at__gt": now}, "event__makerspace_id", "member"),
    )
    totals = Counter()
    for code, label, filters, tenant, owner in predicates:
        for (tenant_id, owner_id), count in _counts(label, ids, filters, tenant, owner,
                                                       leave_out=dead.get(code, ())).items():
            totals[code, tenant_id, owner_id] += count
    jobs = _counts("machines.MachineServiceRequest", ids,
                   {"status__in": ("pending", "accepted", "in_progress", "completed")},
                   ownership=Q(member__in=ids) | Q(member__isnull=True, requester__in=ids))
    for (tenant_id, owner_id), count in jobs.items():
        totals["open_service_jobs", tenant_id, owner_id] += count
    paid_deposits = Payment.objects.filter(
        member__in=ids, subject_type=Payment.SubjectType.LOAN_DEPOSIT, status__in=PAID_PAYMENT_STATUSES,
    ).order_by().values("pk", "makerspace_id", "member_id", "amount")
    held_deposits = with_refunds(paid_deposits).prefetch_related(None).filter(refunded_amount__lt=F("amount"))
    for tenant_id, owner_id in held_deposits.values_list("makerspace_id", "member_id").iterator():
        totals["deposit_held", tenant_id, owner_id] += 1
    return totals


def obligations_in_space(users, makerspace_id, *, now=None):
    """`{user id: [{code, count}]}` at ONE space: the same rule for a per-space erasure (decision 2263b).

    One set of queries however many people a staff page lists. The code order is stable.
    """
    from apps.accounts.staff_identity import actor_ids_for
    people = {alias: user.pk for user in users for alias in actor_ids_for(user)}
    totals = {user.pk: Counter() for user in users}
    if people:
        for (code, tenant_id, owner_id), count in open_obligations(sorted(people), now or timezone.now()).items():
            if tenant_id == makerspace_id:
                totals[people[owner_id]][code] += count
    return {pk: [{"code": code, "count": rows[code]} for code in _DETAILS if rows[code]] for pk, rows in totals.items()}


def collect(user, *, now=None, gated=(), organizations=None):
    """Caller holds all domain locks for Stage A, or an atomic preview transaction."""
    from apps.accounts.address_records import unfinished_loans
    from apps.accounts.staff_identity import actor_ids_for
    now = now or timezone.now()
    result, totals = [], Counter()
    for (code, tenant_id, _owner), count in open_obligations(sorted(actor_ids_for(user)), now).items():
        totals[code, tenant_id] += count
    for tenant_id, count in unfinished_loans(user).items():  # taken without signing in (2334, 2350)
        totals["active_loans_without_account", tenant_id] += count
    for (code, tenant_id), count in totals.items():
        result.append(blocker(code, makerspace_id=tenant_id, count=count, detail=_DETAILS[code]))
    if user.access_status != User.AccessStatus.ACTIVE:
        result.append(blocker("access_restricted",
                              detail=gettext_noop("Ask staff to resolve the account restriction.")))
    result.extend(_manager_blockers(user))
    result.extend(_governor_blockers(user, organizations))
    waiting = gettext_noop("This makerspace is temporarily unavailable for account changes. "
                           "If this lasts longer than a day, ask the operator of this platform.")
    result.extend(blocker("makerspace_gated", makerspace_id=pk, detail=waiting) for pk in sorted(gated))
    if user.is_superuser or user.role == User.Role.SUPERADMIN:
        result.append(blocker("superadmin",
                              detail=gettext_noop("Superadmin accounts cannot request account deletion.")))
    from apps.accounts.account_deletion_closed import name_the_operator
    return sorted(name_the_operator(result),
                  key=lambda row: (row["code"], row["makerspace_id"] or 0, row["organization_id"] or 0))


def _manager_blockers(user):
    # Makerspace authority is held on staff-track rows only; community rows never confer it.
    from apps.makerspaces.whole_space_managers import missing_after
    memberships = MakerspaceMembership.staff_tracks.filter(user=user, status="active").select_related("assigned_role")
    for membership in memberships.prefetch_related(additional_roles_prefetch()):
        if rbac.Action.MANAGE_MAKERSPACE not in rbac.actions_for_membership(membership):
            continue
        missing = missing_after(membership)
        if missing:
            yield blocker("last_manager", makerspace_id=membership.makerspace_id, detail=_LAST_MANAGER[missing])


def _governor_blockers(user, organizations):
    if organizations is None:
        ids = OrganizationMembership.objects.filter(user=user).values("organization_id")
        organizations = Organization.objects.filter(pk__in=ids).order_by("pk")
    for organization in organizations:
        target = OrganizationMembership.objects.filter(organization=organization, user=user).first()
        if target is None:
            continue
        try:
            assert_governor_remains(organization, replaced_id=target.pk, status="suspended")
        except OrganizationConflict:
            yield blocker("last_org_governor", organization_id=organization.pk,
                          detail=gettext_noop("Assign another organization governor before deleting your account."))
