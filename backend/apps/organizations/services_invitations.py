from django.utils.translation import gettext
import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import enter_pii_fence
from apps.organizations import governance
from apps.organizations import invitation_delivery as _delivery
from apps.organizations.access import is_superadmin, lock_governance_membership
from apps.organizations.exceptions import (
    InvitationExpired,
    InvitationGrantChanged,
    InvitationRedeemed,
    InvitationRevoked,
    MembershipSuspended,
    OrganizationConflict,
)
from apps.organizations.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
)


DEFAULT_EXPIRY_DAYS = 7
MAX_EXPIRY_DAYS = 30


def require_approved_for_grants(organization):
    if not organization.is_active or organization.review_status != Organization.ReviewStatus.APPROVED:
        raise OrganizationConflict(gettext("This organization is not approved yet."),
                                   code="organization_not_approved")


def _clean_actions(values, allowed, field):
    if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
        raise ValidationError({field: gettext("Use a list of action values.")})
    unknown = set(values) - set(allowed)
    if unknown:
        raise ValidationError({field: gettext('Unknown action value: {value}.').format(value=sorted(unknown)[0])})
    return sorted(set(values))


def _digest(token):
    value = str(token or "").strip()
    if not 20 <= len(value) <= 200:
        raise Http404()
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _authority_actions(actor, membership):
    if is_superadmin(actor):
        return set(governance.GOVERNANCE_ACTIONS), set(rbac.ORGANIZATION_GRANTABLE_ACTIONS)
    return (
        governance.actions_for_membership(membership),
        rbac.actions_for_organization_membership(membership),
    )


@transaction.atomic
def create_invitation(
    organization,
    *,
    actor,
    governance_actions,
    granted_actions,
    expires_in_days=DEFAULT_EXPIRY_DAYS,
    invitee_email="",
    operation_key="",
):
    proposed_governance = _clean_actions(
        governance_actions, governance.GOVERNANCE_ACTIONS, "governance_actions"
    )
    proposed_grants = _clean_actions(
        granted_actions, rbac.ORGANIZATION_GRANTABLE_ACTIONS, "granted_actions"
    )
    if not 1 <= expires_in_days <= MAX_EXPIRY_DAYS:
        raise ValidationError(
            {"expires_in_days": gettext('Use a value from 1 to {MAX_EXPIRY_DAYS}.').format(MAX_EXPIRY_DAYS=MAX_EXPIRY_DAYS)}
        )

    locked_org = Organization.objects.select_for_update().get(pk=organization.pk)
    membership = lock_governance_membership(
        actor, locked_org, governance.MANAGE_ORGANIZATION_MEMBERS
    )
    require_approved_for_grants(locked_org)
    held_governance, held_grants = _authority_actions(actor, membership)
    if not set(proposed_governance).issubset(held_governance):
        raise PermissionDenied(gettext("You cannot grant organization authority you do not hold."))
    if not set(proposed_grants).issubset(held_grants):
        raise PermissionDenied(gettext("You cannot grant makerspace actions you do not hold."))

    email_digest = _delivery.email_digest(invitee_email)
    if len(operation_key) > 64:
        raise ValidationError({"code": "idempotency_key_invalid", "detail": gettext("The operation ID is too long.")})
    meta = {}
    if operation_key:
        digest = salted_hmac("organization.invitation_operation", operation_key, algorithm="sha256").hexdigest()
        values = (proposed_governance, proposed_grants, expires_in_days, email_digest)
        fingerprint = salted_hmac("organization.invitation_payload", repr(values), algorithm="sha256").hexdigest()
        receipt = AuditLog.objects.filter(actor=actor, action="organization.invitation_created",
            meta__organization_id=locked_org.pk, meta__operation=digest).first()
        if receipt is not None:
            if receipt.meta["fingerprint"] != fingerprint:
                raise OrganizationConflict(gettext("This operation ID was already used."), code="idempotency_conflict")
            previous = locked_org.invitations.filter(pk=receipt.target_id).first()
            if previous is None:
                raise Http404()
            return previous, ""
        meta.update(operation=digest, fingerprint=fingerprint)
    raw_token = secrets.token_urlsafe(32)
    invitation = OrganizationInvitation.objects.create(
        organization=locked_org,
        token_digest=_digest(raw_token),
        governance_actions=proposed_governance,
        granted_actions=proposed_grants,
        expires_at=timezone.now() + timedelta(days=expires_in_days),
        created_by=actor,
        invitee_email_digest=email_digest,
    )
    audit.record(
        actor,
        "organization.invitation_created",
        target=invitation,
        meta={
            **meta,
            "organization_id": locked_org.pk,
            "governance_actions": proposed_governance,
            "granted_actions": proposed_grants,
            "expires_at": invitation.expires_at.isoformat(),
        },
    )
    if invitee_email:
        transaction.on_commit(lambda: _delivery.send(invitation, invitee_email, raw_token, actor))
    return invitation, raw_token


@transaction.atomic
def revoke_invitation(invitation, *, actor):
    organization = Organization.objects.select_for_update().get(pk=invitation.organization_id)
    locked = OrganizationInvitation.objects.select_for_update().get(pk=invitation.pk)
    lock_governance_membership(
        actor, organization, governance.MANAGE_ORGANIZATION_MEMBERS
    )
    if locked.redeemed_at is not None:
        raise InvitationRedeemed()
    if locked.revoked_at is None:
        locked.revoked_at = timezone.now()
        locked.save(update_fields=["revoked_at", "updated_at"])
        audit.record(
            actor,
            "organization.invitation_revoked",
            target=locked,
            meta={"organization_id": organization.pk},
        )
    return locked


@transaction.atomic
def redeem_invitation(token, *, actor):
    enter_pii_fence(())  # The membership's authority mail writes e-mail rows; their fence comes before the account locks.
    digest = _digest(token)
    candidate = OrganizationInvitation.objects.filter(token_digest=digest).first()
    if candidate is None:
        raise Http404()
    organization = Organization.objects.select_for_update().filter(pk=candidate.organization_id).first()
    if organization is None:
        raise Http404()
    invitation = OrganizationInvitation.objects.select_for_update().filter(token_digest=digest).first()
    if invitation is None:
        raise Http404()
    users = {
        user.pk: user for user in User.objects.select_for_update()
        .filter(pk__in={actor.pk, invitation.created_by_id} - {None}).order_by("pk")
    }
    locked_actor = users.get(actor.pk)
    if (
        not governance.member_account(locked_actor)
        or locked_actor.access_status != User.AccessStatus.ACTIVE
        or locked_actor.must_change_password
    ):
        raise PermissionDenied()
    from apps.accounts.native_session import is_native_session
    if is_native_session(actor):
        raise PermissionDenied(gettext("Use a member browser session for organization authority."))
    # An addressed invitation belongs to its verified recipient (same rule as resource grants);
    # an unaddressed link stays open. The setting is an explicit deployment opt-out.
    if (invitation.invitee_email_digest
            and not getattr(settings, "ORGANIZATION_INVITATION_ALLOW_ANY_RECIPIENT", False)):
        if locked_actor.email_verified_at is None or not hmac.compare_digest(
            invitation.invitee_email_digest, _delivery.email_digest(locked_actor.email),
        ):
            raise PermissionDenied(gettext("A matching verified email is required."))
    if invitation.redeemed_at is not None:
        raise InvitationRedeemed()
    if invitation.revoked_at is not None:
        raise InvitationRevoked()
    if invitation.expires_at <= timezone.now():
        raise InvitationExpired()
    require_approved_for_grants(organization)

    memberships = list(
        OrganizationMembership.objects.select_for_update()
        .filter(
            organization=organization,
            user_id__in={invitation.created_by_id, locked_actor.pk} - {None},
        )
        .order_by("pk")
    )
    by_user = {membership.user_id: membership for membership in memberships}
    creator_membership = by_user.get(invitation.created_by_id)
    creator = users.get(invitation.created_by_id)
    if (
        creator is None
        or not creator.is_active
        or creator.access_status != User.AccessStatus.ACTIVE
        or creator.must_change_password
    ):
        raise InvitationGrantChanged()
    held_governance, held_grants = _authority_actions(creator, creator_membership)
    if (governance.MANAGE_ORGANIZATION_MEMBERS not in held_governance
            or not set(invitation.governance_actions).issubset(held_governance)):
        raise InvitationGrantChanged()
    if not set(invitation.granted_actions).issubset(held_grants):
        raise InvitationGrantChanged()

    membership = by_user.get(locked_actor.pk)
    if membership is not None and membership.status == OrganizationMembership.Status.SUSPENDED:
        raise MembershipSuspended()
    before_governance = membership.governance_actions if membership else []
    before_grants = membership.granted_actions if membership else []
    if membership is None:
        membership = OrganizationMembership.objects.create(
            organization=organization,
            user=locked_actor,
            governance_actions=invitation.governance_actions,
            granted_actions=invitation.granted_actions,
            created_by=creator,
        )
    else:
        membership.governance_actions = sorted(
            set(membership.governance_actions or []) | set(invitation.governance_actions)
        )
        membership.granted_actions = sorted(
            set(membership.granted_actions or []) | set(invitation.granted_actions)
        )
        membership.save(
            update_fields=["governance_actions", "granted_actions", "updated_at"]
        )

    invitation.redeemed_at = timezone.now()
    invitation.redeemed_by = locked_actor
    invitation.save(update_fields=["redeemed_at", "redeemed_by", "updated_at"])
    audit.record(
        locked_actor,
        "organization.invitation_redeemed",
        target=invitation,
        meta={
            "organization_id": organization.pk,
            "membership_id": membership.pk,
            "before": {"governance_actions": before_governance, "granted_actions": before_grants},
            "after": {"governance_actions": membership.governance_actions, "granted_actions": membership.granted_actions},
        },
    )
    return membership
