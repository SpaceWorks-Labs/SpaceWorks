from django.utils.translation import gettext
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.core.lock_order import lock_makerspace, lock_makerspace_rows
from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.archive_request_notifications import (
    schedule_created,
    schedule_resolved,
)
from apps.makerspaces.models import MakerspaceArchiveRequest
from apps.makerspaces.servability import is_servable
from .lifecycle_authority import require_platform_superadmin

COOLDOWN = timedelta(hours=1)
DIRECT_ARCHIVE_NOTE = "Approved automatically because a superadmin archived the makerspace directly."
PENDING_CONSTRAINT = "uniq_pending_makerspace_archive_request"


class ArchiveRequestConflict(APIException):
    status_code = 409

    def __init__(self, detail, code):
        self.detail = {"detail": detail, "code": code}


class PendingArchiveRequestExists(ArchiveRequestConflict):
    def __init__(self):
        super().__init__(
            "A pending archive request already exists for this makerspace.",
            "pending_archive_request_exists",
        )


def create(makerspace, actor, reason):
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": gettext("Explain why this makerspace should be archived.")})
    if len(reason) > 2000:
        raise ValidationError({"reason": gettext("Ensure this field has no more than 2000 characters.")})

    _require_archive_authority(actor, makerspace)
    try:
        with transaction.atomic():
            # Preserve the archive conflict below if archival won the row lock.
            locked = lock_makerspace_rows(
                (makerspace.pk,), role="write", archived_cleanup=(makerspace.pk,),
            ).get()
            _require_archive_authority(actor, locked)
            if not is_servable(locked):
                raise ArchiveRequestConflict(
                    gettext("An unavailable makerspace cannot request archival."),
                    "makerspace_already_archived",
                )
            # All archive-request writers acquire this makerspace row before touching a request.
            requests = MakerspaceArchiveRequest.objects.filter(makerspace=locked)
            if requests.filter(status=MakerspaceArchiveRequest.Status.PENDING).exists():
                raise PendingArchiveRequestExists()
            if requests.filter(requested_at__gt=timezone.now() - COOLDOWN).exists():
                # Without a per-space cooldown, managers can withdraw and immediately
                # recreate requests to fan governance mail out to every superadmin.
                raise ArchiveRequestConflict(
                    gettext("Wait one hour after the previous archive request before creating another."),
                    "archive_request_cooldown",
                )

            archive_request = MakerspaceArchiveRequest.objects.create(
                makerspace=locked,
                requested_by=actor,
                reason=reason,
            )
            audit.record(
                actor,
                "makerspace.archive_requested",
                makerspace=locked,
                target=archive_request,
                meta={"archive_request_id": archive_request.pk},
            )
            schedule_created(archive_request.pk)
            return archive_request
    except IntegrityError as exc:
        if _constraint_name(exc) == PENDING_CONSTRAINT or PENDING_CONSTRAINT in str(exc):
            raise PendingArchiveRequestExists() from exc
        raise


def withdraw(archive_request, actor):
    _require_archive_authority(actor, archive_request.makerspace)
    with transaction.atomic():
        locked_space = lock_makerspace(archive_request.makerspace_id, role="write")
        _require_archive_authority(actor, locked_space)
        locked_request = _lock_request(archive_request.pk, locked_space.pk)
        _require_pending(locked_request)
        _resolve(
            locked_request,
            status=MakerspaceArchiveRequest.Status.WITHDRAWN,
            actor=actor,
            note="",
            resolved_at=timezone.now(),
        )
        audit.record(
            actor,
            "makerspace.archive_request_withdrawn",
            makerspace=locked_space,
            target=locked_request,
            meta={"archive_request_id": locked_request.pk},
        )
        # Authority here is the MANAGE_MAKERSPACE action, so a COLLEAGUE can withdraw a
        # request someone else filed. That person otherwise learns nothing: their request
        # simply disappears. Withdrawing your own request needs no mail -- you just did it.
        if locked_request.requested_by_id and locked_request.requested_by_id != getattr(
            actor, "pk", None
        ):
            schedule_resolved(locked_request.pk)
        return locked_request


def approve(archive_request, actor, resolution_note=""):
    require_platform_superadmin(actor)
    note = _optional_note(resolution_note)
    with transaction.atomic():
        from apps.makerspaces import lifecycle

        locked_space = lifecycle.lock_space_and_card_home(archive_request.makerspace_id, in_use=False)
        locked_request = _lock_request(archive_request.pk, locked_space.pk)
        _require_pending(locked_request)
        resolved_at = timezone.now()
        lifecycle._archive_locked(locked_space, actor, archived_at=resolved_at)
        _resolve(
            locked_request,
            status=MakerspaceArchiveRequest.Status.APPROVED,
            actor=actor,
            note=note,
            resolved_at=resolved_at,
        )
        audit.record(
            actor,
            "makerspace.archive_request_approved",
            makerspace=locked_space,
            target=locked_request,
            meta={"archive_request_id": locked_request.pk},
        )
        schedule_resolved(locked_request.pk)
        return locked_request


def decline(archive_request, actor, resolution_note):
    require_platform_superadmin(actor)
    note = (resolution_note or "").strip()
    if not note:
        raise ValidationError({"resolution_note": gettext("Explain why the request was declined.")})
    if len(note) > 2000:
        raise ValidationError(
            {"resolution_note": gettext("Ensure this field has no more than 2000 characters.")}
        )
    with transaction.atomic():
        locked_space = lock_makerspace(archive_request.makerspace_id, role="lock_only")
        locked_request = _lock_request(archive_request.pk, locked_space.pk)
        _require_pending(locked_request)
        _resolve(
            locked_request,
            status=MakerspaceArchiveRequest.Status.DECLINED,
            actor=actor,
            note=note,
            resolved_at=timezone.now(),
        )
        audit.record(
            actor,
            "makerspace.archive_request_declined",
            makerspace=locked_space,
            target=locked_request,
            meta={"archive_request_id": locked_request.pk},
        )
        schedule_resolved(locked_request.pk)
        return locked_request


def direct_archive(makerspace, actor):
    require_platform_superadmin(actor)
    with transaction.atomic():
        from apps.makerspaces import lifecycle

        locked_space = lifecycle.lock_space_and_card_home(makerspace.pk, in_use=False)
        pending = (
            MakerspaceArchiveRequest.objects.select_for_update()
            .filter(
                makerspace=locked_space,
                status=MakerspaceArchiveRequest.Status.PENDING,
            )
            .first()
        )
        resolved_at = timezone.now()
        lifecycle._archive_locked(locked_space, actor, archived_at=resolved_at)
        if pending is not None:
            _resolve(
                pending,
                status=MakerspaceArchiveRequest.Status.APPROVED,
                actor=actor,
                note=DIRECT_ARCHIVE_NOTE,
                resolved_at=resolved_at,
            )
            audit.record(
                actor,
                "makerspace.archive_request_approved",
                makerspace=locked_space,
                target=pending,
                meta={"archive_request_id": pending.pk, "automatic": True},
            )
            schedule_resolved(pending.pk)
        return locked_space


def _lock_request(request_id, makerspace_id):
    try:
        return MakerspaceArchiveRequest.objects.select_for_update().get(
            pk=request_id,
            makerspace_id=makerspace_id,
        )
    except MakerspaceArchiveRequest.DoesNotExist as exc:
        raise ArchiveRequestConflict(
            gettext("Archive request does not belong to this makerspace."),
            "archive_request_not_found",
        ) from exc


def _require_pending(archive_request):
    if archive_request.status != MakerspaceArchiveRequest.Status.PENDING:
        raise ArchiveRequestConflict(
            gettext("Only a pending archive request can make this transition."),
            "archive_request_not_pending",
        )


def _require_archive_authority(actor, makerspace):
    """Apply the same action check as the view to callers of the service."""
    if not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk):
        raise PermissionDenied(gettext("Managing archive requests requires MANAGE_MAKERSPACE."))


def _resolve(archive_request, *, status, actor, note, resolved_at):
    archive_request.status = status
    archive_request.resolved_by = actor
    archive_request.resolved_at = resolved_at
    archive_request.resolution_note = (note or "").strip()
    archive_request.save(
        update_fields=["status", "resolved_by", "resolved_at", "resolution_note"]
    )


def _constraint_name(exc):
    cause = getattr(exc, "__cause__", None)
    diag = getattr(cause, "diag", None)
    return getattr(diag, "constraint_name", None)


def _optional_note(value):
    note = (value or "").strip()
    if len(note) > 2000:
        raise ValidationError(
            {"resolution_note": gettext("Ensure this field has no more than 2000 characters.")}
        )
    return note
