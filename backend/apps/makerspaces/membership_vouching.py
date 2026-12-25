"""Tenure and concurrent pending limits, with immutable voucher accountability."""
from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.membership_admission import OPEN_STATES, advance, transition
from apps.makerspaces.membership_admission_settings import AdmissionError, ensure_join_allowed, vouching_on
from apps.makerspaces.membership_helpers import staff_revoked
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest, MembershipVouch
from apps.makerspaces.vouch_codes import normalise_vouch_code


def valid_vouches(row, policy, *, now=None):
    now = now or timezone.now()
    eligible = MakerspaceMembership.objects.filter(
        makerspace=row.makerspace, status="active", user__is_active=True, user__access_status="active",
        activated_at__lte=now - timedelta(days=policy.voucher_min_tenure_days),
    ).values_list("user_id", flat=True)
    # For legacy rows with no activated_at, creation is the historical tenure start.
    legacy = MakerspaceMembership.objects.filter(
        makerspace=row.makerspace, status="active", user__is_active=True, user__access_status="active",
        activated_at__isnull=True, created_at__lte=now - timedelta(days=policy.voucher_min_tenure_days),
    ).values_list("user_id", flat=True)
    return row.vouches.filter(expires_at__gt=now, voucher_id__in=eligible.union(legacy))


def require_vouches(row, policy):
    if valid_vouches(row, policy).count() < policy.vouches_required:
        raise AdmissionError("membership_vouches_required", gettext("This applicant still needs eligible vouches."))


def open_request_for_code(actor, space, raw):
    """The open application carrying this code in this space. A number is refused: ids are guessable."""
    code = normalise_vouch_code(raw)
    if not code:
        raise ValidationError({"detail": gettext("Enter the 8-character code the applicant gave you.")})
    row = rbac.scope_by_makerspace(actor, MembershipRequest.objects.select_related("user")).filter(
        makerspace=space, vouch_code=code, state__in=("requested", "awaiting_vouches", "awaiting_payment"),
    ).first()
    if row is None:
        raise NotFound({"detail": gettext("No open application with that code."), "code": "vouch_code_unknown"})
    return row


def applicant_summary(actor, row):
    """Who the code belongs to, shown to an active member before they vouch."""
    if not feature_enabled(row.makerspace, "membership.vouching") or row.user is None or not MakerspaceMembership.objects.filter(
            makerspace=row.makerspace, user=actor, status="active").exists():
        raise PermissionDenied()
    return {"display_name": row.user.display_name or row.user.username, "applied_at": row.created_at}


def vouch_for_request(actor, row):
    with transaction.atomic():
        from apps.core.lock_order import lock_makerspace
        lock_makerspace(row.makerspace_id, role="write")
        makerspace = require_module_locked(row.makerspace_id, "membership")
        policy = ensure_join_allowed(makerspace, check_plan=False)
        row = MembershipRequest.objects.select_for_update().get(pk=row.pk, makerspace=makerspace)
        ensure_join_allowed(makerspace, plan=row.selected_plan)
        if not feature_enabled(makerspace, "membership.vouching"):
            # #183B: the switch off leaves no vouch surface (404); a space that is simply
            # not in vouch mode keeps its typed 400 below.
            from apps.makerspaces.guards import feature_off
            raise feature_off("membership.vouching", "Vouching is turned off for this makerspace.")
        # The plan's own joining rule decides whether vouches count; the space's applies where the plan has none.
        from apps.makerspaces.membership_plan_policy import plan_policy
        policy = plan_policy(makerspace, row.selected_plan, policy)
        if not vouching_on(makerspace, policy):
            raise AdmissionError("membership_vouching_disabled", gettext("Vouching is disabled for this makerspace."))
        if row.state not in ("awaiting_vouches", "requested", "awaiting_payment") or not row.user_id or row.user_id == actor.pk:
            raise AdmissionError("membership_vouch_unavailable", gettext("This application cannot receive a vouch."))
        now = timezone.now()
        if row.expires_at and row.expires_at <= now:
            raise AdmissionError("membership_request_expired", gettext("This membership application has expired."))
        membership = rbac.scope_by_makerspace(actor, MakerspaceMembership.objects.select_for_update()).filter(
            makerspace=makerspace, user=actor, status="active", user__is_active=True, user__access_status="active",
        ).first()
        if membership is None:
            raise PermissionDenied()
        since = membership.activated_at or membership.created_at
        if since > now - timedelta(days=policy.voucher_min_tenure_days):
            raise AdmissionError("membership_voucher_tenure", gettext("You have not reached the minimum voucher tenure."))
        pending = MembershipVouch.objects.filter(
            makerspace=makerspace, voucher=actor, expires_at__gt=now,
            request__state__in=OPEN_STATES, request__expires_at__gt=now,
        ).count()
        if pending >= policy.voucher_pending_limit:
            raise AdmissionError("membership_voucher_limit", gettext("You have reached the pending-applicant vouch limit."))
        if row.vouches.filter(voucher=actor).exists():
            raise AdmissionError("membership_vouch_exists", gettext("You have already vouched for this application."))
        vouch = MembershipVouch.objects.create(
            makerspace=makerspace, request=row, voucher=actor,
            expires_at=now + timedelta(days=policy.vouch_expiry_days),
        )
        audit.record(actor, "membership.vouched", makerspace=makerspace, target=row,
                     meta={"vouch_id": vouch.pk, "voucher_id": actor.pk})
        from .notifications_p2_vouches import notify_vouch
        notify_vouch(vouch)
        if valid_vouches(row, policy, now=now).count() >= policy.vouches_required:
            # An application from before the joining rules, or of a restricted account, can never be admitted
            # by a charge: staff decide it (their approval takes it the older way).
            admittable = row.admission_managed and row.user.access_status == "active"
            if row.state == "awaiting_payment" and not row.admission_managed:
                return row
            if row.state == "awaiting_payment":
                advance(actor, row, policy)
                return row
            transition(actor, row, "requested", event="membership.vouches_satisfied")
            if admittable and policy.vouch_replaces_approval and not row.approved_at and not staff_revoked(makerspace, row.user_id):
                from apps.makerspaces import membership_join_order as join_order
                if (join_order.effective_order(makerspace, policy) == "request_first"
                        and join_order.in_profile_stage(row)):
                    # Request-first: the vouches accept the person; the form is still owed before admission.
                    return join_order.accept_for_form(actor, row, policy)
                row.approved_at = now
                # This is the approving person, not the applicant or a device.
                row.approved_by = actor
                row.save(update_fields=["approved_at", "approved_by"])
                return advance(actor, row, policy)
        return row


def flag_vouchers(actor, membership):
    """Accountability is evidence only; it never restricts a voucher's account."""
    ids = list(MembershipVouch.objects.filter(
        makerspace=membership.makerspace, request__user=membership.user, request__state="active",
    ).values_list("voucher_id", flat=True).distinct())
    if ids:
        audit.record(actor, "membership.vouchers_flagged", makerspace=membership.makerspace,
                     target=membership, meta={"voucher_ids": ids, "cause": "membership_revoked"})
