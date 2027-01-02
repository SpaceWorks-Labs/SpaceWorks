"""Policy-bound extensions, exposed through the request workflow barrel."""

from django.utils.translation import gettext

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.accounts.rbac_borrowers import scope_by_borrower, scope_personal_borrowing
from apps.accounts.models import User
from apps.audit import services as audit
from apps.hardware_requests.due_policy import effective_due
from apps.hardware_requests.lending_privacy import LendingRulesNotMet, shown_code
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, PublicToolLoan
from apps.inventory import availability
from apps.makerspaces.guards import module_off, require_feature_locked, require_module
from apps.makerspaces.loan_policy import renewal_cap
from apps.makerspaces.local_time import add_local_days
from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from apps.makerspaces.platform import module_enabled
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.makerspaces.constants import MEMBER_ACCOUNTS_MODULE


def _refuse(code, detail):
    raise ValidationError({"code": code, "detail": detail})


def self_renewal_allowed(makerspace, policy):
    """Members self-renew under the membership module, or, for account-only borrowers
    (member accounts on, membership off), only when the Space Manager enabled it (dec 221a)."""
    return module_enabled(makerspace, "membership") or (
        module_enabled(makerspace, MEMBER_ACCOUNTS_MODULE) and policy.account_self_renewal)


def require_self_renewal_allowed(makerspace, policy):
    """Mutation gate: the surface stays absent (module-off 404) unless one path admits it."""
    if not self_renewal_allowed(makerspace, policy):
        raise module_off("membership")


def scope_member_renewal(actor, makerspace):
    rows = HardwareRequest.objects.all()
    if module_enabled(makerspace, "membership"):
        return rbac.scope_by_makerspace(actor, rows).filter(requester=actor, makerspace=makerspace)
    # The history scope includes merged identities for reading. A renewal still requires exact ownership.
    return scope_personal_borrowing(actor, rows, makerspace=makerspace).filter(requester=actor)


def check_renewal(loan, policy, *, actor=None, staff=False):
    """Read-only eligibility, reused by the member UI and the locked mutation."""
    if loan.status not in ACTIVE_LOAN_STATUSES or loan.return_due_at is None:
        _refuse("loan_not_active", gettext("Only an issued loan with a due date can be renewed."))
    if policy.loan_renewal_mode != MakerspaceLoanPolicy.RenewalMode.AUTO:
        _refuse("renewals_off", gettext("Automatic loan renewals are disabled."))
    actor = actor or loan.requester
    if not staff and not self_renewal_allowed(loan.makerspace, policy):
        _refuse("self_renewal_off", gettext("Self-service renewal is not enabled here. Please ask staff."))
    membership_enabled = module_enabled(loan.makerspace, "membership")

    def scoped(queryset, field="makerspace_id"):
        if staff:
            return rbac.scope_by_action(actor, rbac.Action.ACCEPT_REQUEST, queryset, field=field)
        if not membership_enabled and actor.pk == loan.requester_id:
            # The owned loan supplies the tenant for item rules and the waiting-borrower check.
            return queryset.filter(**{field: loan.makerspace_id})
        return rbac.scope_by_makerspace(actor, queryset, makerspace_field=field)

    def refuse_person(code, detail):
        # Staff who may not manage members hear only that a rule is not met.
        if staff and shown_code(actor, loan.makerspace_id, code, loan.requester_id) != code:
            raise LendingRulesNotMet()
        _refuse(code, detail)

    borrower = loan.requester
    if not borrower.is_active or borrower.access_status != User.AccessStatus.ACTIVE:
        refuse_person("borrower_restricted", gettext("The borrower is inactive or restricted."))
    memberships = scoped(MakerspaceMembership.objects.all()).filter(
        makerspace_id=loan.makerspace_id, user=borrower,
    )
    membership = memberships.first()
    if membership is not None and membership.status != "active":
        refuse_person("membership_inactive", gettext("The borrower membership is inactive."))
    if membership_enabled:
        if membership is None:
            refuse_person("membership_required", gettext("An active borrower membership is required."))
        terms = scoped(MembershipTerm.objects.all(), field="membership__makerspace_id").filter(membership=membership)
        if terms.exists() and not terms.filter(status="active", starts_at__lte=timezone.now(), ends_at__gt=timezone.now()).exists():
            refuse_person("membership_lapsed", gettext("Renew your membership before extending this loan."))
    items = scoped(HardwareRequestItem.objects.select_related("product__category"),
                   field="request__makerspace_id").filter(request=loan)
    products = [item.product for item in availability.outstanding_request_items(items)]
    if loan.renewal_count >= renewal_cap(policy, products):
        _refuse("renewal_limit", gettext("This loan has reached its renewal limit."))
    waiting = scoped(HardwareRequest.objects.all()).filter(
        Q(status=HardwareRequest.Status.PENDING_APPROVAL)
        | Q(status=HardwareRequest.Status.ACCEPTED, items__accepted_quantity__gt=0),
        makerspace_id=loan.makerspace_id,
        items__product_id__in=[product.pk for product in products],
    ).exclude(requester=borrower)
    from apps.hardware_requests.waitlist import someone_waiting
    if waiting.exists() or someone_waiting(loan.makerspace, (product.pk for product in products)):
        _refuse("request_waiting", gettext("Another borrower is waiting for an item in this loan."))


def renew_loan(actor, request, *, staff=False, operation=""):
    if not (actor and actor.is_authenticated and actor.is_active
            and actor.access_status == User.AccessStatus.ACTIVE
            and not actor.is_tenant_dump_stub
            and not getattr(actor, "must_change_password", False)):
        raise PermissionDenied(gettext("An active, unrestricted actor is required to renew a loan."))
    with transaction.atomic():
        # Settings updates use the same tenant lock, so disabling renewals wins cleanly.
        makerspace = require_feature_locked(request.makerspace_id, "loans.renewals")
        require_module(makerspace, "request_workflow")
        if staff:
            scoped = rbac.scope_by_action(actor, rbac.Action.ACCEPT_REQUEST, HardwareRequest.objects.all())
        else:
            require_self_renewal_allowed(makerspace, MakerspaceLoanPolicy.for_makerspace(makerspace))
            scoped = scope_member_renewal(actor, makerspace)
        loan = scoped.select_for_update().filter(pk=request.pk, makerspace=makerspace).first()
        if loan is not None and staff:
            # A direct or self-checkout loan needs that source's action, not ACCEPT_REQUEST alone.
            from .loan_context_access import authorized_request_queryset
            if not authorized_request_queryset(actor, makerspace).filter(pk=loan.pk).exists():
                loan = None
        if loan is None:
            raise PermissionDenied(gettext("This loan is outside your renewal scope."))
        loan.makerspace = makerspace
        if operation:
            from apps.audit.models import AuditLog

            prior = AuditLog.objects.filter(actor=actor, makerspace=makerspace, action="request.renewed",
                                            target_id=str(loan.pk), meta__renewal_operation=operation).first()
            if prior is not None:
                from django.utils.dateparse import parse_datetime

                loan.return_due_at = parse_datetime(prior.meta["return_due_at"])
                loan.renewal_count = prior.meta["renewal_count"]
                return loan
        policy = MakerspaceLoanPolicy.for_makerspace(makerspace)
        check_renewal(loan, policy, actor=actor, staff=staff)
        old_due = loan.return_due_at
        # persona-fx-lending F14: extend from the later of the old due date and now, so an overdue loan is never
        # renewed into the past. The overdue stretch is not forgiven: `renewal_late_days` adds it to the late fee.
        try:
            base = max(old_due, timezone.now())
            loan.return_due_at = effective_due(makerspace, add_local_days(makerspace, base, policy.loan_renewal_days))
            # An on-site guest pass never lets a renewal outlive the pass (decision 223).
            from apps.hardware_requests.guest_lending import cap_due
            loan.return_due_at = cap_due(makerspace, loan.requester, loan.return_due_at)
        except OverflowError:
            _refuse("due_date_out_of_range", gettext("The renewed due date exceeds the supported range."))
        loan.renewal_count += 1
        loan.return_reminder_sent_at = None
        loan.save(update_fields=["return_due_at", "renewal_count", "return_reminder_sent_at", "updated_at"])
        linked = PublicToolLoan.objects.all()
        if staff:
            linked = rbac.scope_by_action(actor, rbac.Action.ACCEPT_REQUEST, linked)
        else:
            linked = scope_by_borrower(actor, linked, makerspace=makerspace)
        linked.filter(makerspace=makerspace, request=loan, status=PublicToolLoan.Status.CHECKED_OUT).update(due_at=loan.return_due_at)
        audit.record(actor, "request.renewed", makerspace=makerspace, target=loan, meta={
            "old_return_due_at": old_due.isoformat(), "return_due_at": loan.return_due_at.isoformat(),
            "renewal_count": loan.renewal_count, "staff": staff,
            **({"renewal_operation": operation} if operation else {}),
        })
        from apps.hardware_requests.notifications_loans import notify_renewed  # decision 221(f)
        notify_renewed(loan, by_staff=staff)
        return loan
