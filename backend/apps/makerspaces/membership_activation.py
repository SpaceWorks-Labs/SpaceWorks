"""The one row-locked path that turns a person into an active member."""

from django.utils.translation import gettext
from apps.core.lock_order import lock_makerspace
from apps.accounts.account_kind_guards import require_member_account

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.accounts.account_obligations import lock_obligation_owner
from apps.makerspaces import limits
from apps.makerspaces.membership_helpers import was_revoked_by_staff
from apps.makerspaces.models import (
    MakerspaceMembership,
    MakerspaceRole,
    MembershipRequest,
)


def _activate_membership(actor, makerspace, user, role, *, request=None, source, skip_dues=False, plan=None):
    """Activate or reactivate exactly one membership in the mandated lock order."""
    require_member_account(user)
    if role.slug != "member":
        raise ValidationError({"role_id": gettext("Community membership requires the Member role.")})
    with transaction.atomic():
        from apps.tenant_migration.gate_runtime import assert_write_allowed
        assert_write_allowed(makerspace.pk)
        makerspace = lock_makerspace(makerspace.pk, role="write")
        from apps.makerspaces.membership_admission_settings import ensure_join_allowed
        from apps.makerspaces.membership_plan_promise import promise_holds
        ensure_join_allowed(makerspace, plan=plan or (request.selected_plan if request else None),
                            check_plan=not (request is not None and promise_holds(request)))
        # Decision 223 (k): a minor needs a standing guardian consent (inert unless membership.minors is on).
        from apps.makerspaces.minors_guard import require_minor_clearance
        require_minor_clearance(user, makerspace, "membership")
        driving_request = None
        if request is not None:
            driving_request = MembershipRequest.objects.select_for_update().get(pk=request.pk)
        # Invitation/request rows precede User in the account lifecycle lock order.
        user = lock_obligation_owner(user)
        # Every way in ends here, so a restricted or suspended account is refused here. The person
        # themselves is not told why; staff are.
        if user.access_status != "active":
            from apps.hardware_requests.lending_privacy import about_person
            text = gettext("The applicant needs an unrestricted active account.")
            if actor is not None and actor.pk == user.pk:
                text = gettext("Your account cannot join this makerspace. Ask the space.")
            raise about_person(ValidationError({"detail": text}), "account_inactive")
        if driving_request is not None:
            if driving_request.makerspace_id != makerspace.pk:
                raise ValidationError({"detail": gettext("Membership request is for another makerspace.")})
            if driving_request.state not in (
                MembershipRequest.State.REQUESTED,
                MembershipRequest.State.INVITED,
                MembershipRequest.State.AWAITING_VOUCHES,
                MembershipRequest.State.AWAITING_PAYMENT,
            ):
                raise ValidationError({"detail": gettext("This membership request is no longer open.")})
            if driving_request.user_id not in (None, user.pk):
                raise ValidationError({"detail": gettext("Membership request belongs to another account.")})
            if driving_request.user_id is None:
                driving_request.user = user
                driving_request.save(update_fields=["user", "updated_at"])
        membership = MakerspaceMembership.objects.select_for_update().filter(
            makerspace=makerspace, user=user
        ).first() if source != "claim" else None
        rejoin_after_revocation = source in ("referral", "import") and was_revoked_by_staff(membership)
        if source == "claim" or rejoin_after_revocation:
            # A legacy claim consumes the invitation exactly as the configured-admission claim does: the row becomes
            # the member's request, so it can no longer be offered or claimed twice and staff can tell it from an
            # unclaimed invitation. `legacy_approve_request` accepts `requested` as it accepts `invited`.
            previous = driving_request.state
            if previous == MembershipRequest.State.INVITED:
                driving_request.state = MembershipRequest.State.REQUESTED
                driving_request.save(update_fields=["state", "updated_at"])
            audit.record(actor, "membership.invitation_claimed", makerspace=makerspace, target=driving_request,
                         meta={"from_state": previous, "to_state": driving_request.state,
                               **({"rejoin_after_revocation": True} if rejoin_after_revocation else {})})
            return driving_request

        role = MakerspaceRole.objects.select_for_update().get(pk=role.pk)
        if role.makerspace_id != makerspace.pk:
            raise ValidationError({"role_id": gettext("Role must belong to this makerspace.")})

        adding = membership is None or membership.status != "active"
        direct_request = None
        if adding and request is None and not role.granted_actions:
            from apps.makerspaces.membership_admission_direct import prepare_direct_admission
            direct_request = prepare_direct_admission(actor, makerspace, user, role)
        if adding:
            limits.check_quota(makerspace, "members", adding=1)

        now = timezone.now()
        if membership is None:
            membership = MakerspaceMembership.objects.create(
                makerspace=makerspace,
                user=user,
                status="active",
                activated_at=now,
                activated_by=actor,
            )
        elif adding:
            membership.status = "active"
            membership.activated_at = now
            membership.activated_by = actor
            membership.revoked_at = None
            membership.revoked_by = None
            membership.revocation_reason = ""
            # A fresh admission is a new membership lifecycle. The previous
            # departure must not silently disable every term staff attach later.
            membership.renewal_cancelled_at = None
            # A revoked row may predate the delegation-clearing revoke path.
            # Reactivation must never restore referral or verifier authority.
            membership.can_refer = False
            membership.can_verify = False
            membership.save()

        if not role.granted_actions:
            # Community admissions get the fixed member number (X12); a staff role does
            # not consume one. A later term opening numbers anyone who holds a term.
            from apps.makerspaces.membership_number import assign as assign_number
            assign_number(membership, source=source)
            from apps.makerspaces.membership_join_units import apply_request_unit
            apply_request_unit(membership, driving_request, actor)  # parity O-B1: the unit the request chose
            from apps.groupings.assign import apply_request_values
            apply_request_values(membership, driving_request, actor)  # decision 960: the grouping values it chose
            from apps.makerspaces.membership_join_fields import apply_on_activation
            apply_on_activation(membership, driving_request, actor)  # parity O-B2: phone, state, photo
            # Decision 305: the per-space reference token page/event-revision editors list, so a new
            # member is selectable immediately (join approval, invitation, walk-in upgrade, reactivation).
            from apps.makerspaces.account_profile import ensure_legacy_pointer
            ensure_legacy_pointer(membership)

        role_changes = {}
        if adding or source == "approval":
            from apps.makerspaces.role_membership_writes import replace_membership_roles
            role_changes = replace_membership_roles(
                membership=membership, roles=[role], actor=actor,
                reason=source, fresh_lifecycle=True,
            )

        # An e-mail claims only a row no account owns yet, and only when this person confirmed the address: one
        # typed at the desk must not use up its owner's invitation. A row linked to another account stays theirs
        # even if the address has since moved.
        theirs = Q(user=user)
        email = (user.email or "").strip().lower()
        if email and user.email_verified_at and not user.is_walk_in:
            theirs |= Q(user__isnull=True, invite_email=email)
        open_requests = list(MembershipRequest.objects.select_for_update().filter(
            makerspace=makerspace,
            state__in=["requested", "invited", "awaiting_vouches", "awaiting_payment", "changes_requested",
                      "accepted_awaiting_form", "held"],
        ).filter(theirs))
        for item in open_requests:
            item.state = MembershipRequest.State.ACTIVE
            item.decided_by = actor
            item.decided_at = now
            fields = ["state", "decided_by", "decided_at", "updated_at"]
            if item.pk == getattr(driving_request, "pk", None):
                item.assigned_role = role
                fields.insert(0, "assigned_role")
            item.save(update_fields=fields)
            audit.record(actor, "membership.request_activated", makerspace=makerspace,
                         target=item, meta={"membership_id": membership.pk})

        if adding or source == "approval" or open_requests:
            action = "membership.approved" if source == "approval" else "membership.joined"
            meta = {"role_id": role.id, "source": source, **role_changes}
            if driving_request is not None:
                meta["request_id"] = driving_request.pk
            audit.record(actor, action, makerspace=makerspace, target=membership, meta=meta)
            if source == "approval":
                audit.record(actor, "membership.role_changed", makerspace=makerspace,
                             target=membership, meta={"role_id": role.id})
                from apps.makerspaces.membership_notifications_research import notify_membership_decision
                notify_membership_decision(membership, "approved")
        if adding and not role.granted_actions:
            # Decision 223: a guest who joins has their passes closed as `converted`.
            from apps.makerspaces.guest_pass_lifecycle import mark_converted
            mark_converted(membership, actor)
        if adding:
            from apps.makerspaces.membership_notifications import (
                notify_member_joined,
                send_member_welcome,
            )
            # Approval already emitted the owner's welcome through the decision
            # adapter above, including its compatibility email fallback.
            if source != "approval":
                send_member_welcome(membership, source=source)
            notify_member_joined(membership)
            from apps.makerspaces.membership_payments import (
                create_for_active_membership,
            )

            if direct_request is not None:
                from apps.makerspaces.membership_admission_direct import finish_direct_admission
                finish_direct_admission(actor, direct_request, membership)
            elif not skip_dues:
                create_for_active_membership(membership, actor)
        if adding:
            # Release 2 L3: auto-issue the member card after commit, when the space asks for it.
            # Its own transaction: a card failure never undoes or blocks the activation.
            transaction.on_commit(lambda pk=membership.pk: _auto_issue_card(pk), robust=True)
        return membership


def _auto_issue_card(membership_id):
    import logging
    try:
        from apps.makerspaces.member_card_services import auto_issue
        auto_issue(membership_id)
    except Exception:
        logging.getLogger(__name__).warning("member_card_auto_issue_failed", extra={"membership_id": membership_id})
