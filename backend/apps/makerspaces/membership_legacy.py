"""Audited, locked lifecycle changes for makerspace memberships."""

from django.utils.translation import gettext
from apps.core.lock_order import lock_makerspace
from apps.accounts.staff_identity import account_q
from apps.accounts.account_kind_guards import require_member_account

from django.db import IntegrityError, transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.platform_authority import is_platform_superadmin
from apps.audit import services as audit
from apps.makerspaces import role_services
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import is_narrowed, user_in_scope
from apps.makerspaces.membership_address_release import release_moved_address, withdraw_moved_invitation
from apps.makerspaces.membership_plan_policy import plan_policy
from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.membership_revocation import (  # noqa: F401 - re-export barrel
    revoke_membership,
    revoke_request,
)
from apps.makerspaces.membership_verification import (
    set_can_refer,
    set_can_verify,
    unverify_member,
    verify_member,
)
from apps.makerspaces.models import (
    Makerspace,
    MakerspaceMembership,
    MakerspaceRole,
    MembershipRequest,
)


from apps.makerspaces.membership_helpers import (
    MembershipOutcome, normalized_email, _eligible_user, _approvable_user,
    _is_community_invitation, _member_role, _outcome, staff_revoked,
)

def legacy_request_membership(user, makerspace):
    require_member_account(user)
    if not _eligible_user(user):
        raise ValidationError({"detail": gettext("An active account with a verified email is required.")})
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")
        if makerspace.membership_policy == Makerspace.MembershipPolicy.INVITE_ONLY:
            raise ValidationError({"detail": gettext("This makerspace is invite-only.")})
        rejoin_after_revocation = staff_revoked(makerspace, user.pk)
        if makerspace.membership_policy == Makerspace.MembershipPolicy.OPEN and not rejoin_after_revocation:
            membership = _activate_membership(
                user, makerspace, user, _member_role(makerspace), source="open"
            )
            return _outcome(outcome="joined", membership=membership)
        if MakerspaceMembership.objects.select_for_update().filter(
            makerspace=makerspace, user=user, status="active"
        ).exists():
            raise ValidationError({"detail": gettext("You are already an active member.")})
        release_moved_address(user, makerspace, normalized_email(user.email), user)
        try:
            request = MembershipRequest.objects.create(
                makerspace=makerspace, user=user, invite_email=normalized_email(user.email),
                kind=MembershipRequest.Kind.REQUEST, state=MembershipRequest.State.REQUESTED,
                requested_by=user,
            )
        except IntegrityError as exc:
            raise ValidationError({"detail": gettext("An open membership request already exists.")}, code="conflict") from exc
        audit.record(user, "membership.requested", makerspace=makerspace, target=request,
                     meta={"rejoin_after_revocation": True} if rejoin_after_revocation else None)
        from apps.makerspaces.membership_notifications import notify_membership_request_pending
        notify_membership_request_pending(request)
        return _outcome(outcome="requested", request=request)


def invite_membership(actor, makerspace, invite_email, assigned_role):
    if assigned_role.slug != "member":
        raise ValidationError({"role_id": gettext("Grant staff roles through the staff roles screen.")})
    email = normalized_email(invite_email)
    if not email:
        raise ValidationError({"invite_email": gettext("An email address is required.")})
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")
        from apps.makerspaces.membership_admission_settings import ensure_join_allowed
        ensure_join_allowed(makerspace)
        role = MakerspaceRole.objects.select_for_update().get(pk=assigned_role.pk)
        if role.makerspace_id != makerspace.pk:
            raise ValidationError({"role_id": gettext("Role must belong to this makerspace.")})
        role_services.can_assign_role(actor, makerspace, role)
        from apps.makerspaces.membership_join_units import place_added_member, unit_for_added_member
        unit = unit_for_added_member(actor, makerspace, rbac.Action.MANAGE_MEMBERS)
        if _is_community_invitation(role):
            require_module(makerspace, "membership")
        user = User.objects.filter(account_q(), email__iexact=email).first()
        # The rule `refer_membership` already had. Approving an invitation for someone who is
        # already a member would silently rewrite their role; that is `change_role`'s job.
        # Staff limited to a unit are not told about a member outside it: that invitation cannot be claimed.
        if user and MakerspaceMembership.objects.filter(
            makerspace=makerspace, user=user, status="active"
        ).exists() and user_in_scope(actor, makerspace.pk, user.pk, rbac.Action.MANAGE_MEMBERS):
            raise ValidationError({"detail": gettext("This person is already an active member.")})
        withdraw_moved_invitation(actor, makerspace, email, user)
        release_moved_address(actor, makerspace, email, user)
        limited = is_narrowed(actor, makerspace.pk, rbac.Action.MANAGE_MEMBERS)
        try:
            request = MembershipRequest.objects.create(
                makerspace=makerspace, user=user, invite_email=email,
                kind=MembershipRequest.Kind.INVITE, state=MembershipRequest.State.INVITED,
                invited_by=actor, assigned_role=role,
            )
        except IntegrityError as exc:
            if limited:  # it may be another unit's invitation
                raise ValidationError({"detail": gettext(
                    "This person cannot be added here. Ask someone who manages the whole makerspace.")}) from exc
            raise ValidationError({"detail": gettext("An open invitation already exists.")}, code="conflict") from exc
        place_added_member(actor, request, unit)
        audit.record(actor, "membership.invited", makerspace=makerspace, target=request,
                     meta={"role_id": role.id, "invite_email": email})
        from .notifications_p2_members import notify_invitation
        notify_invitation(request)
    return request


def refer_membership(actor, makerspace, invite_email):
    email = normalized_email(invite_email)
    if not email:
        raise ValidationError({"invite_email": gettext("An email address is required.")})
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")
        from apps.makerspaces.membership_admission_settings import ensure_join_allowed
        policy = ensure_join_allowed(makerspace)
        actor_membership = MakerspaceMembership.objects.select_for_update().filter(
            makerspace=makerspace, user=actor, status="active"
        ).first()
        # Additive: the module gate sits alongside the existing readiness checks and
        # does not replace them.
        require_module(makerspace, "membership")
        if not makerspace.referrals_enabled or not actor_membership or not actor_membership.can_refer:
            raise PermissionDenied()
        target = User.objects.filter(account_q(), email__iexact=email).first()
        if target and MakerspaceMembership.objects.filter(
            makerspace=makerspace, user=target, status="active"
        ).exists():
            raise ValidationError({"detail": gettext("This person is already an active member.")})
        role = _member_role(makerspace)
        withdraw_moved_invitation(actor, makerspace, email, target)
        release_moved_address(actor, makerspace, email, target)
        try:
            request = MembershipRequest.objects.create(
                makerspace=makerspace, user=target, invite_email=email,
                kind=MembershipRequest.Kind.INVITE, state=MembershipRequest.State.INVITED,
                invited_by=actor, assigned_role=role,
                auto_activate_on_claim=not policy.configured or plan_policy(
                    makerspace, policy.default_plan, policy).join_mode == "open",  # the plan's joining rule
            )
        except IntegrityError as exc:
            raise ValidationError({"detail": gettext("An open invitation already exists.")}, code="conflict") from exc
        audit.record(actor, "membership.referred", makerspace=makerspace, target=request,
                     meta={"role_id": role.id})
        from .notifications_p2_members import notify_invitation
        notify_invitation(request)
    return request


def legacy_claim_invitation(user, request_id):
    require_member_account(user)
    request = MembershipRequest.objects.select_related("makerspace").filter(pk=request_id).first()
    if request is None:
        raise ValidationError({"detail": gettext("Invitation not found.")})
    if request.kind != MembershipRequest.Kind.INVITE or request.state != MembershipRequest.State.INVITED:
        raise ValidationError({"detail": gettext("Invitation is not claimable.")})
    if not user.email or request.invite_email != normalized_email(user.email):
        raise PermissionDenied()
    from apps.makerspaces.membership_gating import require_module_for_request

    # A community invitation or a referral is the module's own path (A7); a staff
    # invitation keeps working with the module off.
    require_module_for_request(request.makerspace, request)
    if request.auto_activate_on_claim:
        if not _eligible_user(user):
            raise ValidationError({"detail": gettext("An active account with a verified email is required.")})
        return _activate_membership(user, request.makerspace, user, _member_role(request.makerspace),
                                    request=request, source="referral")
    return _activate_membership(user, request.makerspace, user, request.assigned_role,
                                request=request, source="claim")


def legacy_approve_request(actor, request, assigned_role, plan=None):
    """Activate the membership; with a `plan`, open its first term in the SAME transaction.

    One transaction, so a refused term (an inactive or foreign plan) also refuses the
    approval instead of leaving an active member the 400 told staff was not created.
    """
    with transaction.atomic():
        membership = _approve_request(actor, request, assigned_role, plan)
        if plan is not None:
            from apps.makerspaces.membership_plan_services import create_term
            from apps.makerspaces.membership_term_charges import raise_term_start

            raise_term_start(actor, create_term(actor, membership, plan))  # #184
    return membership


def _approve_request(actor, request, assigned_role, plan=None):
    if assigned_role.slug != "member":
        raise ValidationError({"role_id": gettext("Grant staff roles through the staff roles screen.")})
    request = MembershipRequest.objects.select_related("makerspace", "user").get(pk=request.pk)
    with transaction.atomic():
        makerspace = lock_makerspace(request.makerspace_id, role="write")
        request = MembershipRequest.objects.select_for_update().get(pk=request.pk)
        if (request.assigned_role_id and request.assigned_role.granted_actions
                and not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk)):
            raise PermissionDenied(gettext("Managing staff invitations requires makerspace administration."))
        if request.state not in (MembershipRequest.State.REQUESTED, MembershipRequest.State.INVITED):
            raise ValidationError({"detail": gettext("This membership request is no longer open.")})
        # Decision 2255: an account joins only when its owner accepts. Asked before anything about the
        # invited account, so the answer never tells staff whether one exists. The platform admin may
        # still admit an account whose address could not be confirmed (an instance without e-mail).
        if request.state == MembershipRequest.State.INVITED and not (
                is_platform_superadmin(actor) and _approvable_user(request.user) and not request.user.email_verified_at):
            from apps.makerspaces.membership_admission_settings import AdmissionError

            raise AdmissionError("invitation_not_accepted", gettext("The invitee must accept the invitation first."))
        if not _approvable_user(request.user):
            raise ValidationError({"detail": gettext("The invited member needs an active account.")})
        if request.user.access_status != "active":  # as the approval under saved joining rules asks
            raise ValidationError({"detail": gettext("The applicant needs an unrestricted active account.")})
        if assigned_role.makerspace_id != makerspace.pk:
            raise ValidationError({"role_id": gettext("Role must belong to this makerspace.")})
        existing = MakerspaceMembership.objects.select_for_update().filter(
            makerspace=makerspace, user=request.user
        ).first()
        role_services.can_assign_role(actor, makerspace, assigned_role, target_membership=existing)
        from apps.makerspaces.membership_import_accept import finish_import, pending_import_for
        imported = pending_import_for(request)  # a returning person whose import waits for this decision
        membership = _activate_membership(actor, makerspace, request.user, assigned_role, request=request,
                                          source="approval", plan=plan, skip_dues=imported is not None)
        return membership if imported is None else finish_import(actor, membership, imported, open_term=plan is None)

