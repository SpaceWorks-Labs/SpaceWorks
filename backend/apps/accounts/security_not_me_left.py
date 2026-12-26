"""What "this wasn't me" could not end at once: a space that is being moved, or anything else that refused the write
(decision 2386).

The refusal is written on the account side (``auth.not_me_used``, meta ``left``; the audit log takes no write lock of
the space). Every reader of a link or invitation asks ``is_dead`` first, so it is dead from the click on, and
``close`` marks the space's row once the space can be written again (daily, and right after the click). A space that
has moved away keeps the entry; its links and invitations never travel to the new place.

A staff role that an invitation of that time already gave is taken back by the ordinary revoke of a staff row,
after the click is committed. It cannot be made dead by a check: until it is revoked the answer says so.
"""

import hashlib
import logging

from django.apps import apps
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)
ACTION = "auth.not_me_used"
INVITATION = "accounts.StaffInvitation"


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
    """Keys of everything that should have ended and has not, read inside the click's transaction."""
    from apps.accounts import security_not_me_links as links

    live = [*links._calendars(user, since), *links._browsers(user), (links._invitations(user, since), {})]
    return [key(row) for rows, _also in live for row in rows] + [key(row) for row, _held in given(user, since)]


def _open_row(item):
    label, pk, _version = item.split(":")
    try:
        model = apps.get_model(label)
    except LookupError:
        return None
    row = model._base_manager.filter(pk=pk).first()
    return row if row is not None and key(row) == item else None


def is_open(item):
    """Whether the space still lists it (or, for an accepted invitation, the role is still held)."""
    row = _open_row(item)
    if row is None:
        return False
    if item.startswith(INVITATION) and row.accepted_at:
        return _membership(row) is not None
    return row.revoked_at is None


def _take_back(invitation, marked_at):
    from apps.accounts import staff_account_lifecycle
    from apps.audit.models import AuditLog

    membership = _membership(invitation)
    if membership is None or AuditLog.objects.filter(  # a role somebody restored or changed since is theirs
            action__in=("staff_role.restored", "staff_role.changed"), meta__membership_id=membership.pk,
            created_at__gt=marked_at).exists():
        return
    staff_account_lifecycle.revoke(invitation.created_by, invitation.makerspace_id, membership.pk,
                                   reason="account_secured")


def _close_row(row):
    from apps.tenant_migration.gate_runtime import tenant_write

    space_id = getattr(row, "makerspace_id", None) or row.membership.makerspace_id
    also = {"active": False} if hasattr(row, "active") else {}
    with tenant_write(space_id):
        type(row)._base_manager.filter(pk=row.pk, revoked_at__isnull=True).update(revoked_at=timezone.now(), **also)


def close(items, marked_at):
    """Try each one on its own; what is refused stays for the next run."""
    for item in items:
        try:
            if not is_open(item):
                continue
            row = _open_row(item)
            with transaction.atomic():
                if item.startswith(INVITATION) and row.accepted_at:
                    _take_back(row, marked_at)
                else:
                    _close_row(row)
        except Exception:  # a space that still refuses writes, or a role that may not be removed
            logger.exception("not_me_left_not_closed", extra={"item": item.rsplit(":", 1)[0]})


def close_all():
    for entry in _entries().filter(meta__has_key="left").order_by("pk").iterator():
        close(entry.meta["left"], entry.created_at)
