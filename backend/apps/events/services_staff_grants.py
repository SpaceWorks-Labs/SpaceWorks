"""Events owns target policy; always-present infrastructure owns the lifecycle."""

from django.utils.translation import gettext
import hmac
import logging

from rest_framework.exceptions import PermissionDenied

from apps.core.lock_order import lock_domain_parent
from apps.makerspaces import resource_grants_services as lifecycle
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.servability import is_servable

from . import event_authority, unit_scope
from .event_permissions import PERMISSIONS
from .models import EventStaffGrant, EventStaffGrantInvite
from .staff_grant_locks import lock_authority
from .contributions.authority import subset_validator
from .contributions.grant_sources import held_by_hand, manual_changed, revoke_speaker_sources, separate_check_in

logger = logging.getLogger(__name__)


def _target(row):
    return row.event if row.event_id else row.series


def _locked_target(target):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(target.makerspace_id)
    if event_authority._is_series(target):
        locked = lock_domain_parent((target.makerspace_id,), type(target).objects.all(), role="write").get(pk=target.pk)
    else:
        from .services_core import lock_event_parent
        locked = lock_event_parent(target).get()
    locked.makerspace = require_module_locked(locked.makerspace_id, "events")
    if not is_servable(locked.makerspace):
        raise PermissionDenied()
    return locked


def _scope(target):
    return {"makerspace_id": target.makerspace_id,
            "series" if event_authority._is_series(target) else "event": target}


def _can_within_limit(actor, target, permission):
    """`event_authority.can`, asked about the invite's tracks when a limit is in play (221i).

    A track-limited co-organizer holds no unscoped authority, so the lifecycle's revalidation
    of a delegated permission must ask about the very tracks the invitation covers.
    """
    from . import staff_grant_limits as limits
    limit = limits.current_limit()
    if limit and limit[0]:
        return all(event_authority.can(actor, target, permission, track_id=t) for t in limit[0])
    return event_authority.can(actor, target, permission)


ADAPTER = lifecycle.GrantAdapter(
    grant_model=EventStaffGrant, invite_model=EventStaffGrantInvite,
    permissions=PERMISSIONS, namespace="events", audit_prefix="event.staff_grant",
    target=_target, lock_target=_locked_target, scope=_scope,
    can_manage=event_authority.can_manage_grants, can=_can_within_limit,
    active=event_authority._active,
    lock_authority=lock_authority,
    label_field="role_label",
    subset_validator=subset_validator,
    grant_written=manual_changed,
    limit_action=unit_scope.ACTION, held=held_by_hand,
)


def _preflight(target, actor, permissions, operation, row=None):
    """The lifecycle repeats these checks after acquiring authority locks."""
    from .services_preflight import fresh_actor
    from apps.makerspaces.guards import require_module
    actor = fresh_actor(actor)
    target = type(target).objects.select_related("makerspace").get(pk=target.pk)
    if row is not None:
        from django.shortcuts import get_object_or_404
        row = get_object_or_404(type(row), pk=row.pk, **_scope(target))
    lifecycle._require_subset(ADAPTER, actor, target, permissions, operation=operation,
                              row=row, authority_locked=True)
    require_module(target.makerspace, "events")


def create_invite(target, *, actor, permissions, email="", send_email=False, role_label="",
                  track_ids=(), valid_from=None, valid_until=None):
    from .services_write_boundary import write_boundary
    from . import staff_grant_limits as limits
    tracks, start, end = limits.resolve(actor=actor, event=target, permissions=permissions,
                                        track_ids=track_ids, valid_from=valid_from, valid_until=valid_until)
    with limits.limit_in_play(tracks, start, end):
        _preflight(target, actor, permissions, "create_invite")
    def revalidate(fresh):
        from .services_preflight import fresh_actor
        live = fresh_actor(actor)
        current = limits.resolve(actor=live, event=fresh, permissions=permissions,
            track_ids=track_ids, valid_from=valid_from, valid_until=valid_until)
        with limits.limit_in_play(*current):
            _preflight(fresh, live, permissions, "create_invite")
    with write_boundary(target, lock_only_tenants=(),
        pii_tenants=(target.makerspace_id,), write_tenants=(target.makerspace_id,),
        actor=actor, command="services_staff_grants.create_invite", revalidate=revalidate):
        # Decision 221(i): a limited co-organizer's invite inherits (or narrows) their own limit.
        tracks, start, end = limits.resolve(actor=actor, event=target, permissions=permissions,
                                            track_ids=track_ids, valid_from=valid_from, valid_until=valid_until)
        with limits.limit_in_play(tracks, start, end):
            row, token = lifecycle.create_invite(
                ADAPTER, target, actor=actor, permissions=permissions, email=email,
                send=_send_invite if send_email else None, label=role_label)
        if tracks or start or end:
            row.track_ids, row.valid_from, row.valid_until = tracks, start, end
            row.save(update_fields=["track_ids", "valid_from", "valid_until"])
        return row, token


def _clear_manual_permissions(grant, *, actor, role_label=None):
    """Edit-to-empty (628(1), 651): the shared lifecycle only accepts a nonempty set, so removing the
    manual source is done here, under the caller's write boundary, exactly as the lifecycle edits do."""
    target = ADAPTER.lock_target(_target(grant))
    actor = lock_authority(actor, target)
    row = EventStaffGrant.objects.select_for_update().get(pk=grant.pk)
    if row.revoked_at:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({"detail": gettext("This staff grant has been revoked.")})
    lifecycle._require_subset(ADAPTER, actor, target, (), operation="update_permissions", row=row,
                              authority_locked=True)
    if role_label is not None:
        row.role_label = role_label
        row.save(update_fields=["role_label"])
    manual_changed(grant=row, permissions=(), actor=actor, operation="update_permissions")
    lifecycle._audit(ADAPTER, actor, "updated", row)
    return row


def update_permissions(grant, *, actor, permissions, role_label=None, check_in_separately=None):
    from .services_write_boundary import write_boundary
    _preflight(_target(grant), actor, permissions, "update_permissions", grant)
    with write_boundary(_target(grant), lock_only_tenants=(),
        pii_tenants=(grant.makerspace_id,), write_tenants=(grant.makerspace_id,),
        actor=actor, account_ids=(grant.user_id,), command="services_staff_grants.update_permissions",
        revalidate=lambda fresh: _preflight(fresh, actor, permissions, "update_permissions", grant)):
        held = bool(EventStaffGrant.objects.filter(pk=grant.pk).values_list("permissions", flat=True).first())
        if permissions:
            with separate_check_in(check_in_separately):
                row = lifecycle.update_permissions(
                    ADAPTER, grant, actor=actor, permissions=permissions, label=role_label)
        else:
            row = _clear_manual_permissions(grant, actor=actor, role_label=role_label)
        if held and not row.permissions:
            # Editing the last permission away loses authority exactly like a revoke (628(1), 605(a)); it fires
            # once, because a later edit or revoke of the now-empty grant finds nothing held.
            from .staff_grant_notice import queue_revocation
            queue_revocation(actor, row, _target(row))
        return row


def revoke_grant(grant, *, actor):
    from .services_write_boundary import write_boundary
    from apps.audit.services import record
    _preflight(_target(grant), actor, (), "revoke_grant", grant)
    with write_boundary(_target(grant), lock_only_tenants=(),
        pii_tenants=(grant.makerspace_id,), write_tenants=(grant.makerspace_id,),
        actor=actor, account_ids=(grant.user_id,), command="services_staff_grants.revoke_grant",
        revalidate=lambda fresh: _preflight(fresh, actor, (), "revoke_grant", grant)):
        target = ADAPTER.lock_target(_target(grant))
        actor = lock_authority(actor, target)
        row = EventStaffGrant.objects.select_for_update().get(pk=grant.pk)
        lifecycle._require_subset(ADAPTER, actor, target, (), operation="revoke_grant", row=row, authority_locked=True)
        from .contributions.models_roles import EventGrantEntitlement
        manual = EventGrantEntitlement.objects.select_for_update().filter(
            grant=row, source_kind__in=("manual", "speaker"))
        if not manual.filter(revoked_at__isnull=True).exists():
            if manual.filter(source_kind="manual").exists():
                return row  # an exact replay of a finished manual revocation: no second write, audit or notice
            live = EventGrantEntitlement.objects.select_for_update().filter(grant=row, revoked_at__isnull=True)
            if live.exists():
                # Nothing manual to revoke while another source keeps the access: say so, never audit a no-op.
                from rest_framework.exceptions import ValidationError
                raise ValidationError({"detail": gettext("This access comes from a role or shift, not a manual grant.")})
            if not row.permissions:
                return row  # already empty: a replay, so no second audit row or authority-loss mail
        # Withdrawing the grant withdraws the speaker's door access too, and the credit stops asking for it.
        from .models import EventSpeaker
        EventSpeaker.objects.filter(event_id=row.event_id, user_id=row.user_id,
                                    grants_check_in=True).update(grants_check_in=False)
        revoke_speaker_sources(actor=actor, grant=row)
        manual_changed(grant=row, permissions=(), actor=actor, operation="revoke_grant")
        record(actor, "event.staff_grant_manual_revoked", makerspace=row.makerspace, target=row)
        # Decision 628 / 605(a): the mandatory notice says staff authority was LOST, so it is queued only
        # when no other (role, shift, contribution) entitlement keeps the person's union alive.
        if not row.permissions:
            from .staff_grant_notice import queue_revocation
            queue_revocation(actor, row, target)
        return row


def revoke_invite(invite, *, actor):
    from .services_write_boundary import write_boundary
    _preflight(_target(invite), actor, (), "revoke_invite", invite)
    with write_boundary(_target(invite), lock_only_tenants=(),
        pii_tenants=(invite.makerspace_id,), write_tenants=(invite.makerspace_id,),
        actor=actor, command="services_staff_grants.revoke_invite",
        revalidate=lambda fresh: _preflight(fresh, actor, (), "revoke_invite", invite)):
        return lifecycle.revoke_invite(ADAPTER, invite, actor=actor)


def redeem_invite(token, *, actor, makerspace_id=None):
    from .services_write_boundary import write_boundary
    from rest_framework.exceptions import NotFound
    digest = lifecycle.credential_digest(token, namespace="events", purpose="invite")
    invite = EventStaffGrantInvite.objects.filter(token_digest=digest).first()
    if invite is None or (makerspace_id is not None and invite.makerspace_id != makerspace_id):
        raise NotFound()
    from django.utils import timezone
    from apps.accounts.models import User
    account = User.objects.filter(pk=actor.pk).first() if actor is not None else None
    if not event_authority._active(account):
        raise PermissionDenied()
    if invite.revoked_at or invite.redeemed_at or invite.expires_at <= timezone.now():
        raise NotFound()
    if invite.email_digest and (not account.email_verified_at or not account.email or
            not hmac.compare_digest(lifecycle.credential_digest(account.email,
                namespace="events", purpose="email"), invite.email_digest)):
        raise PermissionDenied()
    from .staff_grant_limits import limit_in_play
    with limit_in_play(invite.track_ids, invite.valid_from, invite.valid_until):
        _preflight(_target(invite), invite.created_by, invite.permissions, "redeem_invite", invite)
    from .programme.commands import ProgrammeConflict
    from .services_write_boundary import SCOPE_RETRIES, _held
    # A concurrent redeemer's new grant grows the event's account scope between
    # discovery and the lock; nothing is written yet, so re-discover and retry (the
    # loser then meets the consumed invite as NotFound) instead of failing with 409.
    attempts = 1 if _held.get() is not None else SCOPE_RETRIES
    for attempt in range(attempts):
        try:
            with write_boundary(_target(invite), lock_only_tenants=(),
                pii_tenants=(invite.makerspace_id,), write_tenants=(invite.makerspace_id,),
                actor=actor,
                account_ids=tuple(x for x in (invite.created_by_id,) if x), command="services_staff_grants.redeem_invite",
                revalidate=lambda fresh: _redeem_admission(fresh, invite, actor)):
                from .staff_grant_limits import limit_in_play
                with limit_in_play(invite.track_ids, invite.valid_from, invite.valid_until):
                    return lifecycle.redeem_invite(ADAPTER, token, actor=actor, makerspace_id=makerspace_id)
        except ProgrammeConflict as exc:
            if attempt + 1 == attempts or str(exc.detail.get("code")) != "scope_changed":
                raise


def _redeem_admission(event, invite, actor):
    from django.shortcuts import get_object_or_404
    from django.utils import timezone
    from rest_framework.exceptions import NotFound
    from .services_preflight import fresh_actor
    from .staff_grant_limits import limit_in_play
    account = fresh_actor(actor)
    row = get_object_or_404(EventStaffGrantInvite, pk=invite.pk, **_scope(event))
    if row.revoked_at or row.redeemed_at or row.expires_at <= timezone.now():
        raise NotFound()
    if row.email_digest and (not account.email_verified_at or not account.email or
            not hmac.compare_digest(lifecycle.credential_digest(account.email,
                namespace="events", purpose="email"), row.email_digest)):
        raise PermissionDenied()
    with limit_in_play(row.track_ids, row.valid_from, row.valid_until):
        _preflight(event, row.created_by, row.permissions, "redeem_invite", row)


def _send_invite(row, email, token):
    from urllib.parse import quote
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.makerspaces.platform import member_area_url

    try:
        base = member_area_url(row.makerspace).split("/m/", 1)[0].removesuffix("/member")
        # Fragment credentials do not enter HTTP referrers or server access logs.
        link = f"{base.rstrip('/')}/staff/event-invite#token={quote(token)}"
        dispatch_email(to_email=email, subject=gettext("Event staff invitation"),
                       text_body=gettext('Accept your event staff invitation: {link}').format(link=link),
                       makerspace=row.makerspace, persist_body=False, sync=True,
                       stream="events", event="event_staff_invitation", audience="staff")
        from apps.integrations.invite_chat import dispatch_invite_chat  # X37: chat beside email
        dispatch_invite_chat(row.makerspace, feature="events", invite=row, email=email,
                             label="You are invited to help run an event", link=link)
    except Exception:
        logger.error("event_staff_invitation_email_failed", extra={"invite_id": row.pk})
