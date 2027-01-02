"""Codes are scoped to one event and consumed inside its registration transaction."""

from django.utils.translation import gettext
import hashlib
import hmac
import secrets

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.events.feature_gates import require_feature as require_feature
from apps.events.models import EventInvite
from apps.events.services import _audit, _locked_event
from apps.makerspaces.guards import require_module_locked


def code_digest(value, purpose):
    message = f"events:{purpose}:{str(value).strip().lower()}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


@transaction.atomic
def create_invite(event, *, actor, email="", max_uses=1, expires_at=None):
    event = _locked_event(event.pk)
    from . import event_authority
    from .event_permissions import MANAGE_INVITATIONS
    event_authority.require(actor, event, MANAGE_INVITATIONS)
    event.makerspace = require_module_locked(event.makerspace, "events")
    require_feature(event, "events.invites")
    if max_uses < 1 or (expires_at and expires_at <= timezone.now()):
        raise ValidationError(gettext("Use a positive limit and future expiry."))
    code = secrets.token_urlsafe(32)
    invite = EventInvite.objects.create(
        event=event, makerspace=event.makerspace, code_digest=code_digest(code, "invite"),
        email_digest=code_digest(email, "email") if email else "",
        max_uses=max_uses, expires_at=expires_at,
    )
    _audit(event, actor, "event.invite_created", invite)
    return invite, code


def _locked_context(event, member):
    from .programme_locks import current_locks, assert_lock_context
    from .organization_audience import require_organization_audience
    locks = current_locks(event.pk)
    assert_lock_context(locks)
    if member is not None and member.pk not in locks.account_ids:
        raise RuntimeError("Declare the invitation member before event locks.")
    require_organization_audience(event, member)
    require_feature(event, "events.invites")


def redeem_invite_locked(event, code, member, *, actor):
    _locked_context(event, member)
    invite = EventInvite.objects.select_for_update().filter(
        event=event, makerspace=event.makerspace, code_digest=code_digest(code or "", "invite"),
    ).first()
    if not invite or invite.revoked_at or invite.uses >= invite.max_uses or (
        invite.expires_at and invite.expires_at <= timezone.now()
    ) or (invite.email_digest and (not member or not member.email or not member.email_verified_at or not hmac.compare_digest(
        invite.email_digest, code_digest(member.email, "email")
    ))):
        raise NotFound({"detail": gettext("Invitation not found."), "code": "invitation_invalid"})
    invite.uses += 1
    invite.save(update_fields=["uses"])
    _audit(event, actor, "event.invite_consumed", invite, {"uses": invite.uses})
    return invite


def resolve_for_account_locked(event, member, *, actor):
    _locked_context(event, member)
    if not member or not member.email or not member.email_verified_at:
        return None
    now = timezone.now()
    invite = EventInvite.objects.select_for_update().filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now),
        event=event, makerspace=event.makerspace, email_digest=code_digest(member.email, "email"),
        revoked_at__isnull=True, uses__lt=F("max_uses"),
    ).order_by("pk").first()
    if invite:
        invite.uses += 1
        invite.save(update_fields=["uses"])
        _audit(event, actor, "event.invite_consumed", invite, {"uses": invite.uses})
    if invite is None:
        from .series_invites import allowlisted_locked
        invite = allowlisted_locked(event, member)
    return invite


def holds_invitation(event, member):
    """Whether this account's verified address has a live invitation. Reads only: nothing is used up."""
    from .series_invites import allowlisted_locked  # takes no lock itself; its other caller holds one
    if not member.email or not member.email_verified_at:
        return False
    return EventInvite.objects.filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()),
        event=event, makerspace=event.makerspace, email_digest=code_digest(member.email, "email"),
        revoked_at__isnull=True, uses__lt=F("max_uses"),
    ).exists() or allowlisted_locked(event, member) is not None


def redeem_invite(event, code, member, *, actor):
    from .services_write_boundary import write_boundary
    from apps.accounts.models import User
    from .organization_audience import require_organization_audience
    invite = EventInvite.objects.filter(event=event, code_digest=code_digest(code or "", "invite"),
                                        revoked_at__isnull=True).first()
    if (invite is None or invite.uses >= invite.max_uses
            or invite.expires_at and invite.expires_at <= timezone.now()
            or invite.email_digest and (not member or not member.email or not member.email_verified_at
                or not hmac.compare_digest(invite.email_digest, code_digest(member.email, "email")))):
        raise NotFound({"detail": gettext("Invitation not found."), "code": "invitation_invalid"})
    require_organization_audience(event, member)
    require_feature(event, "events.invites")
    with write_boundary(event, lock_only_tenants=(),
        pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
        actor=actor, account_ids=(member.pk,) if member else (), command="invites.redeem_invite",
        revalidate=lambda fresh: _admission(fresh, member, actor, code=code)):
        member = User.objects.get(pk=member.pk) if member else None
        return redeem_invite_locked(event, code, member, actor=actor)


def resolve_for_account(event, member, *, actor):
    from .services_write_boundary import write_boundary
    from apps.accounts.models import User
    from .organization_audience import require_organization_audience
    require_organization_audience(event, member)
    require_feature(event, "events.invites")
    with write_boundary(event, lock_only_tenants=(),
        pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
        actor=actor, account_ids=(member.pk,) if member else (), command="invites.resolve_for_account",
        revalidate=lambda fresh: _admission(fresh, member, actor)):
        member = User.objects.get(pk=member.pk) if member else None
        return resolve_for_account_locked(event, member, actor=actor)


@transaction.atomic
def revoke_invite(invite, *, actor):
    event = _locked_event(invite.event_id)
    from . import event_authority
    from .event_permissions import MANAGE_INVITATIONS
    event_authority.require(actor, event, MANAGE_INVITATIONS)
    event.makerspace = require_module_locked(event.makerspace, "events")
    require_feature(event, "events.invites")
    locked = EventInvite.objects.select_for_update().get(pk=invite.pk, event=event)
    if not locked.revoked_at:
        locked.revoked_at = timezone.now()
        locked.save(update_fields=["revoked_at"])
        _audit(event, actor, "event.invite_revoked", locked)
    return locked


def _admission(event, member, actor, *, code=None):
    from .services_preflight import fresh_actor
    from .organization_audience import require_organization_audience
    live = fresh_actor(member) if member is not None else None
    if actor is not None:
        fresh_actor(actor)
    require_organization_audience(event, live)
    if code is not None:
        invite = EventInvite.objects.filter(event=event, code_digest=code_digest(code or "", "invite"),
            revoked_at__isnull=True).first()
        if (invite is None or invite.uses >= invite.max_uses
                or invite.expires_at and invite.expires_at <= timezone.now()
                or invite.email_digest and (not live or not live.email or not live.email_verified_at
                    or not hmac.compare_digest(invite.email_digest, code_digest(live.email, "email")))):
            raise NotFound({"detail": gettext("Invitation not found."), "code": "invitation_invalid"})
