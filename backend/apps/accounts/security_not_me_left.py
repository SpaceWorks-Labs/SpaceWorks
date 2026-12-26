"""What "this wasn't me" could not end at once: a space that is being moved, or anything else that refused the write
(decision 2386).

The refusal is written on the account side (``auth.not_me_used``, meta ``left``; the audit log takes no write lock of
the space). Every reader of a link or invitation asks ``is_dead`` first, so it is dead from the click on, and
``close`` marks the space's row once the space can be written again (daily, and right after the click). A space that
has moved away keeps the entry; its links and invitations never travel to the new place.

A click in a mail never takes back an accepted staff role. ``invited_staff`` lists those to the signed-in owner of
the account, who removes each one through the ordinary staff revoke.
"""

import hashlib
import logging
from datetime import timedelta

from django.apps import apps
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)
ACTION = "auth.not_me_used"
REVIEW_TIME = timedelta(days=30)


def key(row):
    """Names one issue of a link: a link made again, or a browser switched on again, is not the one that ended."""
    for name in ("token_digest", "auth_secret", "confirmed_at"):
        if hasattr(row, name):
            value = getattr(row, name)
            break
    if isinstance(value, memoryview):
        value = bytes(value)
    return f"{row._meta.label}:{row.pk}:{hashlib.sha256(str(value).encode()).hexdigest()[:16]}"


def _entries():
    from apps.audit.models import AuditLog

    return AuditLog.objects.filter(action=ACTION)


def is_dead(row):
    return _entries().filter(meta__left__contains=[key(row)]).exists()


def given(user, since):
    """Accepted invitations of that time whose staff role is still held, with that membership."""
    from apps.accounts.models import StaffInvitation

    rows = StaffInvitation.objects.filter(created_by=user, created_at__gte=since, accepted_at__isnull=False,
                                          accepted_by__isnull=False).exclude(accepted_by=user).order_by("pk")
    return [(row, membership) for row in rows if (membership := _membership(row)) is not None]


def _membership(invitation):
    from apps.makerspaces.models import MakerspaceMembership

    return MakerspaceMembership.staff_tracks.filter(
        makerspace_id=invitation.makerspace_id, user_id=invitation.accepted_by_id, status="active",
        created_at__lte=invitation.accepted_at).first()


def remaining(user, since):
    """Keys of the links and open invitations that should have ended and have not, read in the click's transaction."""
    from apps.accounts import security_not_me_links as links

    live = [*links._calendars(user, since), *links._browsers(user), (links._invitations(user, since), {})]
    return [key(row) for rows, _also in live for row in rows]


def invited_staff(user):
    """For the signed-in owner: who holds a staff role through an invitation sent while the account was not safe."""
    dates = [parse_datetime(entry.meta["staff_since"]) for entry in _entries().filter(
        actor_id=user.pk, meta__has_key="staff_since", created_at__gte=timezone.now() - REVIEW_TIME)]
    if not dates:
        return []
    return [{"membership_id": held.pk, "makerspace_id": row.makerspace_id, "space": row.makerspace.name,
             "person": held.user.display_name or held.user.username, "role": row.role.name,
             "invited_at": row.created_at, "accepted_at": row.accepted_at} for row, held in given(user, min(dates))]


def _open_row(item):
    label, pk, _version = item.split(":")
    try:
        model = apps.get_model(label)
    except LookupError:
        return None
    row = model._base_manager.filter(pk=pk).first()
    return row if row is not None and key(row) == item else None


def is_open(item):
    """Whether the space still lists it. When that cannot be read it counts as listed."""
    try:
        row = _open_row(item)
        return row is not None and row.revoked_at is None and getattr(row, "accepted_at", None) is None
    except Exception:
        logger.exception("not_me_left_not_read", extra={"item": item.rsplit(":", 1)[0]})
        return True


def _close_row(row):
    from apps.tenant_migration.gate_runtime import tenant_write
    from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate

    space_id = getattr(row, "makerspace_id", None) or row.membership.makerspace_id
    if Gate.objects.filter(makerspace_id=space_id, state=Gate.State.MIGRATED_OUT).exists():
        return  # moved away for good: it stays dead, and nothing is left to try
    also = {"active": False} if hasattr(row, "active") else {}
    with tenant_write(space_id):
        type(row)._base_manager.filter(pk=row.pk, revoked_at__isnull=True).update(revoked_at=timezone.now(), **also)


def close(items):
    """Try each one on its own; what is refused stays for the next run."""
    for item in items:
        try:
            if is_open(item):
                with transaction.atomic():
                    _close_row(_open_row(item))
        except Exception:  # a space that still refuses writes
            logger.exception("not_me_left_not_closed", extra={"item": item.rsplit(":", 1)[0]})


def close_all():
    for entry in _entries().filter(meta__has_key="left").order_by("pk").iterator():
        close(entry.meta["left"])
