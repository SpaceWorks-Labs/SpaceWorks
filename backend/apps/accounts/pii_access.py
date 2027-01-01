"""Open and close a superadmin's audited PII window (owner decision #111 Q12).

A window is 30 minutes, needs a reason (10-300 characters) and recent re-authentication
(the caller checks that: ``require_recent_reauth`` on the API, the /control/ step-up on
admin pages; a password is enough, MFA is not demanded). Opening, closing and expiry each
write a makerspace-scoped audit row the space's managers can read in their audit log. A
per-person window is audited in EVERY space that person belongs to.

Expiry is closed lazily: any read of a superadmin's windows (masking, the status
endpoint) first closes that superadmin's lapsed windows and records the expiry with the
real expiry time as ``closed_at``. The ``expire_pii_access_windows_task`` beat sweep
closes the rest the same way, so a window nobody reads again still gets its expiry row
in the space's audit log. No mail is sent.
"""

from contextlib import nullcontext

from django.utils.translation import gettext
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.core.lock_order import lock_makerspace, lock_makerspace_rows, lock_makerspaces
from apps.accounts.models_pii_access import WINDOW, PlatformPiiAccessGrant
from apps.accounts.platform_authority import is_platform_superadmin
from apps.accounts.staff_identity import is_platform
from apps.audit import services as audit

SPACE, PERSON = "space", "person"


class PiiAccessAlreadyOpen(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "pii_access_already_open"
    default_detail = "Personal data access is already open here. Close it before you open it again."


def clean_reason(reason):
    reason = " ".join(str(reason or "").split())
    if not 10 <= len(reason) <= 300:
        raise ValidationError(gettext("Give a reason of 10 to 300 characters."), code="invalid_pii_reason")
    return reason


def _open_q(now):
    return {"closed_at__isnull": True, "expires_at__gt": now}


def active_grants(viewer, now=None):
    now = now or timezone.now()
    if not is_platform_superadmin(viewer):
        return PlatformPiiAccessGrant.objects.none()
    sweep_expired(actor=viewer, now=now)
    return PlatformPiiAccessGrant.objects.filter(actor=viewer, opened_at__lte=now, **_open_q(now))


def open_windows(viewer):
    """``(space ids, person ids)`` a platform superadmin may identify people in now; ``None`` for anyone else.

    Search, sort and filters use it, so they never confirm a name the row itself shows masked.
    """
    if viewer is None or not is_platform_superadmin(viewer):
        return None
    spaces, people = set(), set()
    for space_id, subject_id in active_grants(viewer).values_list("makerspace_id", "subject_id"):
        if subject_id is not None:
            people.add(subject_id)
        else:
            spaces.add(space_id)
    return spaces, people


def _audit_spaces(grant):
    """The spaces an audit row is written to: the window's space, or the person's spaces."""
    if grant.makerspace_id is not None:
        return [grant.makerspace]
    return _person_audit_spaces(grant.subject)


def _person_audit_spaces(person):
    from apps.accounts.pii_presentation import person_space_ids
    from apps.makerspaces.models import Makerspace

    return list(Makerspace.objects.filter(pk__in=person_space_ids(person)).order_by("pk")) or [None]


def _scope(grant):
    scope = SPACE if grant.makerspace_id is not None else PERSON
    return scope, grant.makerspace if scope == SPACE else grant.subject


def _record_opened(actor, grant, spaces):
    scope, target = _scope(grant)
    for space in spaces:
        audit.record(actor, "platform.pii_access_opened", makerspace=space, target=target, meta={
            "scope": scope, "reason": grant.reason, "expires_at": grant.expires_at.isoformat()})


def _record_closed(actor, grant, spaces):
    scope, target = _scope(grant)
    for space in spaces:
        audit.record(actor, "platform.pii_access_closed", makerspace=space, target=target, meta={
            "scope": scope, "close_reason": grant.close_reason, "closed_at": grant.closed_at.isoformat()})


def _require_superadmin(actor):
    if not is_platform_superadmin(actor):
        raise PermissionDenied(gettext("Only a platform superadmin can open personal data access."))


def _expiring_scopes(actor, now):
    # Use the same tenant snapshot for the prelock and the expiry audit.
    grants = PlatformPiiAccessGrant.objects.filter(actor=actor, closed_at__isnull=True, expires_at__lte=now)
    return {grant.pk: _audit_spaces(grant) for grant in grants.select_related("subject", "makerspace")}


def _space_ids(*scopes):
    return {space.pk for spaces in scopes for space in spaces if space is not None}


@transaction.atomic
def open_grant(actor, space, reason):
    """Open a 30-minute window on one makerspace's PII."""
    _require_superadmin(actor)
    reason = clean_reason(reason)
    from apps.makerspaces.servability import is_servable
    now = timezone.now()
    expiring = _expiring_scopes(actor, now)
    list(lock_makerspace_rows(_space_ids((space,), *expiring.values()), role="pii_write"))
    space = lock_makerspace(space.pk, role="pii_write")
    if not is_servable(space):
        raise PermissionDenied(gettext("This makerspace is not available."))
    return _open(actor, reason, now, (space,), expiring, makerspace=space)


@transaction.atomic
def open_person_grant(actor, person, reason):
    """Open a 30-minute window on one person's PII in every space they belong to."""
    _require_superadmin(actor)
    reason = clean_reason(reason)
    from apps.accounts.models import User
    now = timezone.now()
    spaces, expiring = _person_audit_spaces(person), _expiring_scopes(actor, now)
    lock_makerspaces(_space_ids(spaces, *expiring.values()), role="pii_write")
    person = User.objects.select_for_update().get(pk=person.pk)
    if is_platform(person):
        raise ValidationError(gettext("Platform accounts are not masked."), code="invalid_pii_subject")
    return _open(actor, reason, now, spaces, expiring, subject=person)


def _open(actor, reason, now, spaces, expiring, **scope):
    sweep_expired(actor=actor, now=now, _prelocked_scopes=expiring)
    if PlatformPiiAccessGrant.objects.filter(actor=actor, **scope, **_open_q(now)).exists():
        raise PiiAccessAlreadyOpen()
    grant = PlatformPiiAccessGrant.objects.create(
        actor=actor, reason=reason, opened_at=now, expires_at=now + WINDOW, **scope)
    _record_opened(actor, grant, spaces)
    from apps.accounts.pii_presentation import forget
    forget(actor)
    return grant


def _close(grant, actor, close_reason, closed_at, spaces):
    grant.closed_at, grant.close_reason = closed_at, close_reason
    grant.save(update_fields=["closed_at", "close_reason"])
    _record_closed(actor, grant, spaces)


@transaction.atomic
def close_grant(actor, grant):
    """Close a window early. Only the superadmin who opened it closes it."""
    _require_superadmin(actor)
    spaces = _audit_spaces(grant)
    lock_makerspaces(_space_ids(spaces), role="pii_write")
    grant = PlatformPiiAccessGrant.objects.select_for_update().get(pk=grant.pk)
    if grant.actor_id != actor.pk:
        raise PermissionDenied(gettext("Only the superadmin who opened this window can close it."))
    now = timezone.now()
    if grant.closed_at is not None:
        return grant
    if grant.expires_at <= now:
        _close(grant, grant.actor, PlatformPiiAccessGrant.CloseReason.EXPIRED, grant.expires_at, spaces)
    else:
        _close(grant, actor, PlatformPiiAccessGrant.CloseReason.CLOSED, now, spaces)
    from apps.accounts.pii_presentation import forget
    forget(actor)
    return grant


def sweep_expired(*, actor=None, makerspace_id=None, now=None, limit=None, _prelocked_scopes=None):
    """Close and audit lapsed windows (oldest expiry first); returns how many were closed.

    With a ``limit`` it is the periodic job: a window that cannot be closed is counted and the others still close.
    """
    from apps.operations.sweep_isolation import keep_going
    now = now or timezone.now()
    rows = PlatformPiiAccessGrant.objects.filter(closed_at__isnull=True, expires_at__lte=now)
    if actor is not None:
        rows = rows.filter(actor=actor)
    if makerspace_id is not None:
        rows = rows.filter(makerspace_id=makerspace_id)
    if _prelocked_scopes is not None:
        rows = rows.filter(pk__in=_prelocked_scopes)
    seeds = rows.order_by("expires_at", "pk").select_related("subject", "makerspace")
    closed = 0
    for seed in (seeds[:limit] if limit is not None else seeds):
        alone = keep_going("accounts.pii_window_expiry", grant_id=seed.pk) if limit is not None else nullcontext()
        with alone, transaction.atomic():
            spaces = _audit_spaces(seed) if _prelocked_scopes is None else _prelocked_scopes[seed.pk]
            lock_makerspaces(_space_ids(spaces), role="pii_write")
            grant = (PlatformPiiAccessGrant.objects.select_for_update().select_related("actor")
                     .filter(pk=seed.pk, closed_at__isnull=True).first())
            if grant is None:
                continue
            _close(grant, grant.actor, PlatformPiiAccessGrant.CloseReason.EXPIRED, grant.expires_at, spaces)
            closed += 1
    return closed
