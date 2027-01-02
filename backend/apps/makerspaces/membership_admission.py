"""The admission state machine in front of the shared activation chokepoint.

Lock order: makerspace, request, membership/role, payment. Legacy tenants continue
through the shipped flow until settings are explicitly configured.
"""

from django.utils.translation import gettext
from apps.core.lock_order import lock_makerspace
from apps.accounts.account_kind_guards import require_member_account
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.accounts.account_obligations import lock_obligation_owner
from apps.audit import services as audit
from apps.makerspaces import role_services
from apps.makerspaces.member_unit_scope import require_request_in_scope, require_space_wide, user_in_scope
from apps.makerspaces.membership_admission_forms import encode_answers
from apps.makerspaces.membership_admission_settings import (
    AdmissionError, application_schema_for, ensure_join_allowed, settings_for, vouching_on,
)
from apps.makerspaces.membership_gating import is_staff_invitation, require_module_for_request
from apps.makerspaces.membership_helpers import _eligible_user, _member_role, _outcome, normalized_email, staff_revoked
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest

OPEN_STATES = ("requested", "invited", "awaiting_vouches", "awaiting_payment", "changes_requested",
               "accepted_awaiting_form", "held")


def transition(actor, row, state, *, event=None):
    previous = row.state
    row.state = state
    row.save(update_fields=["state", "updated_at"])
    audit.record(actor, event or f"membership.{state}", makerspace=row.makerspace, target=row,
                 meta={"from_state": previous, "to_state": state})


def _prepare(row, user, policy, raw_answers, plan=None, join_fields=None, collect=True, profile_only=False,
             files=True, photo_size=None):
    require_member_account(user)
    row.user = user
    row.admission_managed = True
    row.application_schema = application_schema_for(row.makerspace, policy)
    row.selected_plan = plan if plan is not None else policy.default_plan
    from apps.makerspaces import membership_answer_audit, membership_join_fields
    previous = row.application_answers
    # An invitation claim (collect=False) never asks for the join-form extras: the invitation fixed the plan.
    # Decision 975: a request-first request is profile-only -- the form is asked after staff accept it.
    row.application_answers = membership_join_fields.encode(
        None if profile_only else row.application_schema, None if profile_only else raw_answers,
        membership_join_fields.clean(row.makerspace, row.selected_plan, join_fields, size=photo_size) if collect else None,
        request=row, files=files)  # decision 989: the applicant's own file uploads bind here
    row.form_completed_at = None if profile_only else timezone.now()
    row.expires_at = timezone.now() + timedelta(days=policy.request_expiry_days)
    row.rejoining = MakerspaceMembership.objects.filter(makerspace=row.makerspace, user=user).exists()
    row.save()
    membership_answer_audit.record_change(user, row, previous, row.application_answers, via="application")


def request_membership(user, makerspace, application_answers=None, *, plan_id=None, invite_code=None,
                       unit_code=None, join_fields=None, grouping_values=None):
    require_member_account(user)
    from apps.makerspaces.membership_join_fields import photo_size
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    size = photo_size(makerspace.pk, join_fields)
    with transaction.atomic():
        assert_write_allowed(makerspace.pk)
        makerspace = lock_makerspace(makerspace.pk, role="write")
        user = lock_obligation_owner(user)
        policy = ensure_join_allowed(makerspace, check_plan=False)  # the chosen plan is read below
        from apps.makerspaces.membership_admission_plans import plan_states_join_rule, resolve_join
        if not policy.configured and not plan_states_join_rule(makerspace, policy, plan_id, invite_code):
            from apps.makerspaces.membership_legacy import legacy_request_membership
            return legacy_request_membership(user, makerspace)
        from apps.makerspaces.guards import require_module
        require_module(makerspace, "membership")
        if not _eligible_user(user) or user.access_status != "active":
            raise ValidationError({"detail": gettext("An unrestricted account with a verified email is required.")})
        if MakerspaceMembership.objects.filter(makerspace=makerspace, user=user, status="active").exists():
            raise ValidationError({"detail": gettext("You are already an active member.")})
        plan, policy = resolve_join(makerspace, user, policy, plan_id, invite_code)
        from apps.makerspaces import membership_join_order as join_order
        order = join_order.effective_order(makerspace, policy)
        profile_only = order == "request_first" and join_order.has_questions(application_schema_for(makerspace, policy))
        from apps.makerspaces.membership_join_units import record_request_unit, resolve_join_unit
        unit = resolve_join_unit(makerspace, user, plan, unit_code, invite_code)  # parity O-B1; None while units are off
        from apps.groupings.assign import clean_join_values
        chosen_groupings = clean_join_values(makerspace, grouping_values)  # decision 960; None while groupings are off
        chosen_groupings = join_order.apply_link_groupings(makerspace, chosen_groupings,
                                                           join_order.link_for(makerspace, invite_code))  # decision 975
        from apps.makerspaces.membership_address_release import release_moved_address
        release_moved_address(user, makerspace, normalized_email(user.email), user)
        try:
            with transaction.atomic():
                row = MembershipRequest.objects.create(
                    makerspace=makerspace, user=user, invite_email=normalized_email(user.email),
                    kind="request", state="requested", requested_by=user, assigned_role=_member_role(makerspace),
                    via_invite=bool(invite_code),
                )
        except IntegrityError as exc:
            raise AdmissionError("membership_request_exists", gettext("An open membership request already exists.")) from exc
        _prepare(row, user, policy, application_answers, plan, join_fields, profile_only=profile_only,
                 photo_size=size)
        record_request_unit(row, unit)
        from apps.groupings.assign import record_request_values
        record_request_values(row, chosen_groupings)  # decision 960
        rejoin_after_revocation = staff_revoked(makerspace, user.pk)
        audit.record(user, "membership.requested", makerspace=makerspace, target=row,
                     meta={"rejoin_after_revocation": True} if rejoin_after_revocation else None)
        from apps.makerspaces.membership_notifications import notify_membership_request_pending
        notify_membership_request_pending(row)
        if vouching_on(makerspace, policy):
            transition(user, row, "awaiting_vouches")
        elif not rejoin_after_revocation:
            handled, result = join_order.after_submit(row, policy, order)  # decision 975: order + auto-approval
            if handled:
                if isinstance(result, MakerspaceMembership):
                    return _outcome(outcome="joined", membership=result)
                row.refresh_from_db()
            elif policy.join_mode == "open":
                row.approved_at = timezone.now()
                row.approved_by = user
                row.save(update_fields=["approved_at", "approved_by"])
                result = advance(user, row, policy)
                if isinstance(result, MakerspaceMembership):
                    return _outcome(outcome="joined", membership=result)
        return _outcome(outcome="requested", request=row)


def _is_member_outside(staff, row, user):
    """Has `user` been a member here, outside the unit `staff` is limited to? (decision 2252)"""
    return (user is not None
            and MakerspaceMembership.objects.filter(makerspace_id=row.makerspace_id, user=user).exists()
            and not user_in_scope(staff, row.makerspace_id, user.pk, rbac.Action.MANAGE_MEMBERS))


def _require_inviter_reach(row, user):
    if _is_member_outside(row.invited_by, row, user):
        raise AdmissionError("membership_invitation_unclaimable", gettext(
            "You are or were a member of another unit here. Ask someone who manages the whole makerspace."))


def claim_invitation(user, request_id, application_answers=None):
    require_member_account(user)
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    original = MembershipRequest.objects.get(pk=request_id)
    with transaction.atomic():
        assert_write_allowed(original.makerspace_id)
        makerspace = lock_makerspace(original.makerspace_id, role="write")
        row = MembershipRequest.objects.select_for_update().get(pk=request_id, makerspace=makerspace)
        user = lock_obligation_owner(user)
        require_module_for_request(makerspace, row)
        policy = ensure_join_allowed(makerspace, plan=row.selected_plan)
        if not is_staff_invitation(row):
            _require_inviter_reach(row, user)
        from apps.makerspaces.membership_import_accept import accept_import, pending_import_for
        imported = pending_import_for(row)
        if imported is not None:
            # An imported member (C-13): proof is the verified email, nothing else links.
            if row.state != "invited" or normalized_email(user.email) != row.invite_email or not _eligible_user(user):
                raise PermissionDenied()
            return accept_import(user, makerspace, row, imported)
        if is_staff_invitation(row) or not policy.configured:
            from apps.makerspaces.membership_legacy import legacy_claim_invitation
            return legacy_claim_invitation(user, request_id)
        if row.kind != "invite" or row.state != "invited" or row.user_id not in (None, user.pk):
            raise AdmissionError("membership_invitation_unclaimable", gettext("Invitation is not claimable."))
        if normalized_email(user.email) != row.invite_email:
            raise PermissionDenied()
        from apps.makerspaces.membership_plan_policy import plan_policy
        policy = plan_policy(makerspace, row.selected_plan or policy.default_plan, policy)
        if user.access_status != "active":  # no reason given to the person
            raise ValidationError({"detail": gettext("Your account cannot join this makerspace. Ask the space.")})
        if not _eligible_user(user):
            raise ValidationError({"detail": gettext("An unrestricted account with a verified email is required.")})
        from apps.makerspaces import membership_join_order as join_order
        order = join_order.effective_order(makerspace, policy)
        _prepare(row, user, policy, application_answers, row.selected_plan, collect=False,
                 profile_only=order == "request_first" and join_order.has_questions(
                     application_schema_for(makerspace, policy)))
        row.via_invite = True
        row.save(update_fields=["via_invite"])
        audit.record(user, "membership.invitation_claimed", makerspace=makerspace, target=row)
        from apps.makerspaces.membership_notifications import notify_membership_request_pending
        notify_membership_request_pending(row)
        if vouching_on(makerspace, policy):
            transition(user, row, "awaiting_vouches")
        else:
            transition(user, row, "requested")
            if staff_revoked(makerspace, user.pk):
                return row
            handled, result = join_order.after_submit(row, policy, order)  # decision 975
            if handled:
                row.refresh_from_db()
                return result if isinstance(result, MakerspaceMembership) else row
            if policy.join_mode == "open":
                row.approved_at = timezone.now()
                row.approved_by = user
                row.save(update_fields=["approved_at", "approved_by"])
                return advance(user, row, policy)
        return row


def approve_request(actor, request, assigned_role, plan=None):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    with transaction.atomic():
        assert_write_allowed(request.makerspace_id)
        makerspace = lock_makerspace(request.makerspace_id, role="write")
        row = MembershipRequest.objects.select_for_update().get(pk=request.pk, makerspace=makerspace)
        if not rbac.can(actor, rbac.Action.MANAGE_MEMBERS, makerspace.pk):
            raise PermissionDenied()
        require_request_in_scope(actor, row, rbac.Action.MANAGE_MEMBERS)
        if row.state != "invited" and _is_member_outside(actor, row, row.user):
            require_space_wide(actor, makerspace.pk, rbac.Action.MANAGE_MEMBERS)
        row.user = lock_obligation_owner(row.user)
        require_module_for_request(makerspace, row, outcome_role=assigned_role)
        policy = settings_for(makerspace)
        if is_staff_invitation(row) or (not policy.configured and not row.admission_managed):
            from apps.makerspaces.membership_legacy import legacy_approve_request
            return legacy_approve_request(actor, row, assigned_role, plan)
        ensure_join_allowed(makerspace, plan=plan or row.selected_plan)  # the plan staff picked, else the applicant's
        # `requested` here: its owner accepted it as an import, or before the joining rules were saved.
        if row.kind == "invite" and not row.admission_managed and row.state != "requested":
            raise AdmissionError("membership_invitation_unclaimed", gettext("The applicant must claim this invitation first."))
        if not row.admission_managed:
            # Pre-configuration applications retain the policy under which they were
            # submitted. An upgrade or later edit must not impose an unanswered form.
            from apps.makerspaces.membership_legacy import legacy_approve_request
            return legacy_approve_request(actor, row, assigned_role, plan)
        if row.state not in ("requested", "invited", "awaiting_vouches") or row.approved_at:
            raise AdmissionError("membership_request_terminal", gettext("This membership request is no longer approvable."))
        if not row.user or not row.user.is_active or row.user.access_status != "active":
            raise ValidationError({"detail": gettext("The applicant needs an unrestricted active account.")})
        existing = MakerspaceMembership.objects.filter(makerspace=makerspace, user=row.user).first()
        role_services.can_assign_role(actor, makerspace, assigned_role, target_membership=existing)
        if assigned_role.granted_actions:
            raise ValidationError({"role_id": gettext("Community admission must use a role without staff actions.")})
        if plan is not None:
            row.selected_plan = plan
        elif not row.admission_managed:
            row.selected_plan = policy.default_plan
        if row.selected_plan and (row.selected_plan.makerspace_id != makerspace.pk or not row.selected_plan.is_active):
            raise ValidationError({"plan_id": gettext("Choose an active plan in this makerspace.")})
        from apps.makerspaces.membership_plan_policy import plan_policy
        policy = plan_policy(makerspace, row.selected_plan, policy)
        from apps.makerspaces import membership_join_order as join_order
        if (join_order.effective_order(makerspace, policy) == "request_first" and join_order.in_profile_stage(row)
                and row.state != "invited"):
            # Decision 975: request-first -- this decision ACCEPTS the person; the form comes next, then approval.
            return join_order.accept_for_form(actor, row, policy, assigned_role)
        if vouching_on(makerspace, policy):
            from apps.makerspaces.membership_vouching import require_vouches
            require_vouches(row, policy)
        row.assigned_role = assigned_role
        row.approved_at = timezone.now()
        row.approved_by = actor
        row.admission_managed = True
        row.save()
        audit.record(actor, "membership.application_approved", makerspace=makerspace, target=row)
        return advance(actor, row, policy)


def advance(actor, row, policy, *, check_expiry=True):
    """Re-evaluate gates under the makerspace/request locks; never grant staff actions. A voucher or the desk
    gets here for somebody else, so what is personal about the applicant stays neutral for them (decision 2408)."""
    from apps.hardware_requests.lending_privacy import refusals_about
    from apps.makerspaces.membership_applicant_reasons import reader_of_applicant
    from apps.makerspaces.membership_plan_policy import plan_policy
    policy = plan_policy(row.makerspace, row.selected_plan, policy)
    with refusals_about(reader_of_applicant(actor, row, outside=_is_member_outside), row.makerspace_id, row.user):
        row.user = lock_obligation_owner(row.user)
        if check_expiry and row.expires_at and row.expires_at <= timezone.now():
            raise AdmissionError("membership_request_expired", gettext("This membership application has expired."))
        if vouching_on(row.makerspace, policy):
            from apps.makerspaces.membership_vouching import require_vouches
            require_vouches(row, policy)
        if not row.approved_at:
            return row
        from apps.makerspaces.membership_admission_payments import charge_admission, activate_admission
        payment = charge_admission(row, actor, policy)
        from apps.makerspaces.membership_join_order import effective_order
        # Decision 975: DIRECT means "payment received" is a condition of activation, whatever the plan's timing.
        pay_first = policy.payment_timing == "before_activation" or effective_order(row.makerspace, policy) == "direct"
        if payment and (pay_first or row.state == "awaiting_payment") and payment.status == "pending":
            if row.state != "awaiting_payment":
                transition(actor, row, "awaiting_payment")
                from apps.makerspaces.membership_admission_notifications import notify_admission
                notify_admission(row, "awaiting_payment")
            return row
        if payment and payment.status == "canceled":
            raise AdmissionError("membership_payment_canceled", gettext("The admission charge was canceled."))
        return activate_admission(actor, row)
