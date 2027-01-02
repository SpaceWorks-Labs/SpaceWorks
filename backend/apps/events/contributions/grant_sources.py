"""Separate manual authority from role/shift sources and their display union."""
from contextlib import contextmanager
from contextvars import ContextVar

from django.utils import timezone
from apps.audit.services import record
from apps.events.models_staff_grants import EventStaffGrant
from apps.events.programme_locks import assert_lock_context
from .models_roles import EventGrantEntitlement
from django.utils.translation import gettext


def write_union(grant):
    union = sorted({permission for permissions in EventGrantEntitlement.objects.filter(
        grant=grant, revoked_at__isnull=True).values_list("permissions", flat=True) for permission in permissions})
    grant.permissions = union
    grant.save(update_fields=["permissions"])


# Decision 2254: set by the Team-tab edit. True gives check-in by hand, False takes the hand grant
# away, None leaves it as it was. Only meaningful while the speaker role also gives it.
_separate_check_in = ContextVar("separate_check_in", default=None)


@contextmanager
def separate_check_in(value):
    token = _separate_check_in.set(value)
    try:
        yield
    finally:
        _separate_check_in.reset(token)


def speaker_check_in(grant):
    return EventGrantEntitlement.objects.filter(
        grant=grant, source_kind="speaker", revoked_at__isnull=True).exists()


def held_by_hand(grant):
    """What an edit may keep without adding access: the hand grant, plus the box a speaker role ticks for it."""
    held = set(EventGrantEntitlement.objects.filter(
        grant=grant, source_kind="manual", revoked_at__isnull=True).values_list("permissions", flat=True).first() or ())
    if not _separate_check_in.get() and speaker_check_in(grant):
        held.add("check_in")
    return held


def _without_speaker_check_in(grant, desired, existing):
    """An edit saves every ticked box; the box the speaker role ticked is not a hand grant."""
    wanted = _separate_check_in.get()
    held_by_hand = bool(existing and "check_in" in existing.permissions)
    if wanted is None:
        wanted = held_by_hand
    if "check_in" not in desired or wanted or not speaker_check_in(grant):
        return desired
    return [permission for permission in desired if permission != "check_in"]


def manual_changed(*, grant, permissions, actor, operation):
    from apps.events.programme_locks import current_locks
    assert_lock_context(current_locks(grant.event_id or 0))
    existing = EventGrantEntitlement.objects.select_for_update().filter(
        grant=grant, source_kind="manual", revoked_at__isnull=True).first()
    desired = [] if operation == "revoke_grant" else sorted(permissions)
    if operation == "update_permissions":
        desired = _without_speaker_check_in(grant, desired, existing)
    from apps.events import staff_grant_limits as limits
    limit = limits.current_limit() if operation == "redeem_invite" else None
    tracks, starts, ends = (limit if limit and limits.is_limited(limit) else ([], None, None))
    carried = (existing.track_ids, existing.valid_from, existing.valid_until) if existing else ([], None, None)
    if operation == "redeem_invite" and existing:
        if carried != (tracks, starts, ends):
            # One source cannot safely carry permissions from invitations with different scopes.
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"detail": gettext("This person already holds a differently limited grant here.")})
        desired = sorted(set(desired) | set(existing.permissions))
    elif operation != "redeem_invite" and existing:
        tracks, starts, ends = carried  # an edit never silently widens a limited source
    if existing and (existing.permissions != desired or not desired):
        existing.revoked_at, existing.revoked_by = timezone.now(), actor
        existing.save(update_fields=["revoked_at", "revoked_by"])
        record(actor, "event.entitlement.revoked", makerspace=grant.makerspace, target=existing,
            meta={"source_kind": "manual"})
        existing = None
    if desired and existing is None:
        source = EventGrantEntitlement.objects.create(grant=grant, event_id=grant.event_id,
            series_id=grant.series_id, makerspace_id=grant.makerspace_id, source_kind="manual",
            permissions=desired, track_ids=tracks, valid_from=starts, valid_until=ends, created_by=actor)
        record(actor, "event.entitlement.created", makerspace=grant.makerspace, target=source,
            meta={"source_kind": "manual", "permissions": desired})
    write_union(grant)


def speaker_granted(*, grant, speaker, actor):
    """The speaker credit is the source of its own door access; nothing else is widened.

    Callers hold the event lock. A live source is left alone, so a replay writes nothing.
    """
    if not EventGrantEntitlement.objects.select_for_update().filter(
            speaker=speaker, source_kind="speaker", revoked_at__isnull=True).exists():
        source = EventGrantEntitlement.objects.create(grant=grant, event_id=grant.event_id,
            makerspace_id=grant.makerspace_id, source_kind="speaker", speaker=speaker,
            permissions=["check_in"], created_by=actor)
        record(actor, "event.entitlement.created", makerspace=grant.makerspace, target=source,
            meta={"source_kind": "speaker", "permissions": ["check_in"]})
    write_union(grant)


def revoke_speaker_sources(*, actor, **where):
    """Withdraw speaker-sourced access (by ``speaker`` or ``grant``). Returns the grants touched."""
    grants = {}
    for source in EventGrantEntitlement.objects.select_for_update().filter(
            source_kind="speaker", revoked_at__isnull=True, **where).order_by("pk"):
        source.revoked_at, source.revoked_by = timezone.now(), actor
        source.save(update_fields=["revoked_at", "revoked_by"])
        record(actor, "event.entitlement.revoked", makerspace=source.makerspace, target=source,
            meta={"source_kind": "speaker"})
        grants[source.grant_id] = source.grant
    for grant in grants.values():
        write_union(grant)
    return list(grants.values())


class GrantSources:
    def ensure_container_locked(self, *, event_id, member_id, actor_id, locks):
        assert_lock_context(locks)
        from apps.events.models import Event
        event = Event.objects.get(pk=event_id)
        if member_id not in locks.account_ids or actor_id not in locks.account_ids:
            raise RuntimeError("Declare contributor and issuer before event locks.")
        row = EventStaffGrant.objects.select_for_update().filter(event_id=event_id,
            makerspace_id=event.makerspace_id, user_id=member_id, revoked_at__isnull=True).first()
        if row is None:
            row = EventStaffGrant.objects.create(event_id=event_id, makerspace_id=event.makerspace_id,
                user_id=member_id, permissions=[], granted_by_id=actor_id)
            record(None, "event.staff_grant_container_created", makerspace=event.makerspace, target=row)
        return row.pk

    def write_display_union_locked(self, *, grant_id, permissions, actor_id, locks):
        assert_lock_context(locks)
        row = EventStaffGrant.objects.select_for_update().get(pk=grant_id)
        write_union(row)
