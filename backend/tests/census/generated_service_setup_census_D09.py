"""Minimal domain rows for service-effect mounts, written through the real models of the member world."""
from uuid import uuid4


def enable_features(world, *keys):
    """Add the member-facing switches the mount's gates need (idempotent); prove_gates still toggles them off."""
    from apps.makerspaces.models import Makerspace

    space = Makerspace.objects.get(pk=world.space.pk)
    wanted = sorted({*space.enabled_features, *keys})
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=wanted)
    world.space.refresh_from_db()


def inbox_row(world):
    from apps.notifications.models_inbox import NotificationInboxRow

    enable_features(world, "notifications.member_inbox", "notifications.inbox_snooze")
    row = NotificationInboxRow.objects.create(
        makerspace=world.space, user=world.actor, feature="requests", event="census.row", event_key=uuid4(),
        audience="member", title="Census notice", summary="")
    return {"pk": row.pk}


def volunteer_ready(world):
    enable_features(world, "membership.volunteer_credit")
    return {}


def _inbox(world, user, **extra):
    from apps.notifications.models_inbox import NotificationInboxRow

    return NotificationInboxRow.objects.create(
        makerspace=world.space, user=user, feature="requests", event="census.row", event_key=uuid4(),
        audience="member", title="Census notice", summary="", **extra)


def inbox_archivable(world):
    enable_features(world, "notifications.member_inbox", "notifications.inbox_snooze")
    return {"pk": _inbox(world, world.actor).pk}


def inbox_restorable(world):
    """A row that is both archived AND snoozed, so restore must clear both columns."""
    from datetime import timedelta
    from django.utils import timezone

    enable_features(world, "notifications.member_inbox", "notifications.inbox_snooze")
    now = timezone.now()
    return {"pk": _inbox(world, world.actor, archived_on=now, snoozed_until=now + timedelta(days=3)).pk}


def inbox_foreign(world):
    """A row in the SAME space that belongs to another account (the space's staff member)."""
    return {"pk": _inbox(world, world.staff).pk}


def active_waiver(world):
    from apps.makerspaces.models import MakerspaceWaiver

    return MakerspaceWaiver.objects.get_or_create(
        makerspace=world.space, version="census-v1", defaults={"body": "Census waiver", "is_active": True})[0]


def waiver_ready(world):
    active_waiver(world)
    return {}


def _guest_pass(world, holder):
    from datetime import timedelta
    from django.utils import timezone

    from apps.makerspaces.models import GuestPass

    now = timezone.now()
    return GuestPass.objects.create(
        makerspace=world.space, holder=holder, kind="day", status="issued", valid_from=now,
        valid_until=now + timedelta(hours=8), pass_date=now.date(), entitlements={"presence": True})


def guest_pass_ready(world):
    enable_features(world, "membership.guest_passes")
    active_waiver(world)
    return {"pass_id": _guest_pass(world, world.actor).pk}


def guest_pass_foreign(world):
    return {"pass_id": _guest_pass(world, world.staff).pk}


def inbox_readable(world):
    enable_features(world, "notifications.member_inbox")
    return {"pk": _inbox(world, world.actor).pk}


def inbox_unread(world):
    enable_features(world, "notifications.member_inbox")
    _inbox(world, world.actor)
    return {}


def member_card_ready(world):
    """The actor's membership holds one LIVE card, issued through the real service by the space's staff."""
    from apps.makerspaces.member_card_services import issue_card
    from apps.makerspaces.models import MakerspaceMembership

    issue_card(world.staff, MakerspaceMembership.objects.get(user=world.actor, makerspace=world.space))
    return {}


def units_ready(world):
    enable_features(world, "membership.units")
    return {}
