"""Locked, audited waiver publishing and acceptance."""

import logging
from datetime import timedelta

from django.utils.translation import gettext
from apps.core.lock_order import lock_makerspace, lock_related_makerspaces
from apps.accounts.account_kind_guards import require_member_account

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver
from apps.makerspaces.staff_authority import lock_and_validate_staff_authority

logger = logging.getLogger(__name__)
WITNESS_ACTIONS = (rbac.Action.MANAGE_MEMBERS, rbac.Action.MANAGE_MAKERSPACE, rbac.Action.ISSUE_DIRECT_LOAN)


def publish_waiver(actor, makerspace, body, version):
    body, version = (body or "").strip(), (version or "").strip()
    if not body or not version:
        raise ValidationError({"detail": gettext("Waiver body and version are required.")})
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)  # the strength a space pack holds
        if MakerspaceWaiver.objects.filter(makerspace=makerspace, version=version).exists():
            raise ValidationError({"version": gettext("This version already exists.")})
        now = timezone.now()
        MakerspaceWaiver.objects.select_for_update().filter(makerspace=makerspace, is_active=True).update(
            is_active=False, superseded_at=now
        )
        waiver = MakerspaceWaiver.objects.create(makerspace=makerspace, body=body, version=version,
                                                 is_active=True, created_by=actor)
        audit.record(actor, "makerspace.waiver_published", makerspace=makerspace, target=waiver,
                     meta={"version": version})
        transaction.on_commit(lambda: _announce(makerspace.pk))
        return waiver


class ReminderTooSoon(APIException):
    """429: one reminder per space in 24 hours."""

    status_code = 429

    def __init__(self):
        self.detail = {"detail": gettext("Members were already reminded in the last 24 hours."),
                       "code": "waiver_reminded_recently"}


class ReminderNotQueued(APIException):
    """503: the queue took nothing, so this press does not count for the 24 hours."""

    status_code = 503

    def __init__(self):
        self.detail = {"detail": gettext("The reminder could not be sent. Try again in a few minutes."),
                       "code": "waiver_reminder_not_queued"}


def unsigned_members(makerspace_id, waiver_id):
    """The active members a waiver notice goes to: neither their own nor a witnessed acceptance of this version."""
    return MakerspaceMembership.objects.filter(
        makerspace_id=makerspace_id, status="active", user__is_active=True,
    ).exclude(accepted_waiver_id=waiver_id).exclude(witnessed_waiver_id=waiver_id)


def remind_unsigned(actor, makerspace):
    """Send the current waiver's notice again to those who have not accepted it. Returns the waiver and how many."""
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")  # serialises two presses
        waiver = MakerspaceWaiver.objects.filter(makerspace=makerspace, is_active=True).first()
        if waiver is None:
            raise NotFound({"detail": gettext("This space has no waiver to accept."), "code": "no_waiver_published"})
        if AuditLog.objects.filter(makerspace=makerspace, action="makerspace.waiver_reminded",
                                   created_at__gt=timezone.now() - timedelta(hours=24)).exists():
            raise ReminderTooSoon()
        count = unsigned_members(makerspace.pk, waiver.pk).count()
        if not count:
            raise ValidationError({"detail": gettext("Everyone has accepted this version."),
                                   "code": "waiver_everyone_accepted"})
        entry = audit.record(actor, "makerspace.waiver_reminded", makerspace=makerspace, target=waiver,
                             meta={"version": waiver.version})
        from apps.operations.durable_dispatch import resident_delivery
        if resident_delivery():
            # Queued before the commit: a refusal here takes the audit entry back with it. The task writes
            # nothing that needs the entry, and its own tenant lock makes it wait for this commit.
            try:
                _task().apply_async((makerspace.pk, entry.pk), retry=False)
            except Exception as exc:
                logger.exception("waiver_reminder_enqueue_failed", extra={"makerspace_id": makerspace.pk})
                raise ReminderNotQueued() from exc
        else:
            transaction.on_commit(lambda: _announce(makerspace.pk, entry.pk))
        return waiver, count


def _task():
    from apps.makerspaces.tasks_membership import notify_waiver_published_task
    return notify_waiver_published_task


def _announce(makerspace_id, reminder_id=None):
    """Queue the member notices; a broker that is down never undoes a published waiver."""
    from apps.operations.durable_dispatch import resident_delivery
    task = _task()
    try:
        args = (makerspace_id,) if reminder_id is None else (makerspace_id, reminder_id)
        task.apply_async(args, retry=False) if resident_delivery() else task(*args)
    except Exception:
        logger.exception("waiver_notice_enqueue_failed", extra={"makerspace_id": makerspace_id})


def deactivate_waiver(actor, makerspace):
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")
        waiver = MakerspaceWaiver.objects.select_for_update().filter(makerspace=makerspace, is_active=True).first()
        if waiver:
            waiver.is_active, waiver.superseded_at = False, timezone.now()
            waiver.save(update_fields=["is_active", "superseded_at"])
            audit.record(actor, "makerspace.waiver_deactivated", makerspace=makerspace, target=waiver)
        return waiver


class WaiverChanged(APIException):
    """409: the member read an older version than the one that is now current."""

    status_code = 409

    def __init__(self):
        self.detail = {"detail": gettext("The waiver changed. Read the new version before accepting it."),
                       "code": "waiver_changed"}


def accept_waiver(actor_membership, version=None):
    require_member_account(actor_membership.user)
    with transaction.atomic():
        membership = lock_related_makerspaces(
            MakerspaceMembership.objects.select_related('makerspace', 'user')
            .filter(pk=actor_membership.pk), role="write",
        ).select_for_update(of=('self', 'user')).get()
        if membership.status != "active":
            raise ValidationError({"detail": gettext("An active membership is required.")})
        waiver = MakerspaceWaiver.objects.select_for_update().filter(makerspace=membership.makerspace, is_active=True).first()
        if waiver is None:
            return membership, None
        if version is not None and version != waiver.version:
            raise WaiverChanged()
        membership.waiver_accepted_at = timezone.now()
        membership.waiver_version_accepted = waiver.version
        membership.accepted_waiver = waiver
        membership.save(update_fields=["waiver_accepted_at", "waiver_version_accepted", "accepted_waiver"])
        audit.record(membership.user, "membership.waiver_accepted", makerspace=membership.makerspace,
                     target=membership, meta={"waiver_id": waiver.id, "version": waiver.version})
        return membership, waiver


def _require_witness_scope(actor, membership):
    """A unit- or group-limited staff member witnesses only for the people they lead; else the missing-row 404."""
    from apps.makerspaces.member_unit_scope import member_in_scope

    if not any(rbac.can(actor, action, membership.makerspace_id) and member_in_scope(actor, membership, action)
               for action in WITNESS_ACTIONS):
        raise NotFound()


def witness_waiver_acceptance(actor, membership_id):
    """Record server-derived legal evidence with authority rechecked under row locks."""
    with transaction.atomic():
        makerspace_id = MakerspaceMembership.objects.filter(pk=membership_id).values_list(
            "makerspace_id", flat=True
        ).first()
        if makerspace_id is None:
            raise NotFound()
        # The SAME helper claim-code issuance uses. Two copies of an authority
        # revalidation rule is how one of them drifts, and the drifting copy is an
        # auth rule -- both worktrees wrote one independently, and this is the merge.
        authority = lock_and_validate_staff_authority(
            actor=actor,
            makerspace_id=makerspace_id,
            allowed_actions=frozenset(WITNESS_ACTIONS),
        )
        makerspace, locked_actor = authority.makerspace, authority.actor
        membership = MakerspaceMembership.objects.select_for_update().get(
            pk=membership_id
        )
        _require_witness_scope(locked_actor, membership)
        require_member_account(membership.user)
        if membership.makerspace_id != makerspace.id:
            raise PermissionDenied()
        if membership.status != "active":
            raise ValidationError({"detail": gettext("An active membership is required.")})

        waiver = (
            MakerspaceWaiver.objects.select_for_update()
            .filter(makerspace=makerspace, is_active=True)
            .first()
        )
        if waiver is None:
            raise ValidationError({"detail": gettext("This makerspace has no active waiver.")})

        membership.witnessed_waiver = waiver
        membership.witnessed_waiver_version = waiver.version
        membership.witnessed_by = locked_actor
        membership.witnessed_actor_snapshot = None
        membership.witnessed_at = timezone.now()
        membership.save(
            update_fields=[
                "witnessed_waiver",
                "witnessed_waiver_version",
                "witnessed_by",
                "witnessed_actor_snapshot",
                "witnessed_at",
            ]
        )
        audit.record(
            locked_actor,
            "membership.waiver_witnessed",
            makerspace=makerspace,
            target=membership,
            meta={
                "membership_id": membership.id,
                "waiver_id": waiver.id,
                "version": waiver.version,
            },
        )
        return membership, waiver
